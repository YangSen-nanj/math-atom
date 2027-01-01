"""Accept just one RGB/RGBA 8-bit non-interlaced canvas PNG. No URL fetching."""
from __future__ import annotations

import base64
import binascii
import struct
import zlib

PREFIX = "data:image/png;base64,"
MAX_PNG = 4 * 1024 * 1024
MAX_ENCODED = 4 * ((MAX_PNG + 2) // 3)
MAGIC = b"\x89PNG\r\n\x1a\n"


def _checked(data: bytes) -> bytes:
    if not data.startswith(MAGIC) or len(data) > MAX_PNG:
        raise ValueError
    offset = 8
    h = stride = 0
    stream = bytearray()
    clean = bytearray(MAGIC)
    # Strip metadata. Limit compressed input, decoded bytes, dimensions and chunks.
    for _ in range(4096):
        size, kind = struct.unpack_from(">I4s", data, offset)
        end = offset + 12 + size
        if end > len(data):
            raise ValueError
        block = data[offset + 8:end - 4]
        crc, = struct.unpack_from(">I", data, end - 4)
        if zlib.crc32(kind + block) != crc:
            raise ValueError
        if offset == 8:
            if kind != b"IHDR":
                raise ValueError
            w, h, depth, color, comp, filt, interlace = struct.unpack(">IIBBBBB", block)
            if not (0 < w <= 3000 and 0 < h <= 3000 and w * h <= 5_000_000):
                raise ValueError
            if depth != 8 or color not in (2, 6) or comp or filt or interlace:
                raise ValueError
            stride = 1 + w * (4 if color == 6 else 3)
        elif kind == b"IDAT":
            stream.extend(block)
        elif kind == b"IEND":
            if size or end != len(data) or not stream:
                raise ValueError
            decoder = zlib.decompressobj()
            raw = decoder.decompress(stream, stride * h + 1)
            if len(raw) != stride * h or not decoder.eof or decoder.unused_data:
                raise ValueError
            if max(raw[::stride]) > 4:
                raise ValueError
            clean.extend(data[offset:end])
            return bytes(clean)
        elif not kind[0] & 32:
            raise ValueError
        if kind in (b"IHDR", b"IDAT"):
            clean.extend(data[offset:end])
        offset = end
    raise ValueError


def validate_image(image, payload: dict) -> str:
    if payload.get("pdf") is not True or type(payload.get("page")) is not int:
        raise ValueError("请从 PDF 原页框选并保留页码。")
    if (not isinstance(image, str) or not image.startswith(PREFIX)
            or len(image) > len(PREFIX) + MAX_ENCODED):
        raise ValueError("仅支持 4 MiB 以内的 PDF 框选截图，请缩小选区。")
    try:
        data = _checked(base64.b64decode(image[len(PREFIX):], validate=True))
    except (binascii.Error, zlib.error, struct.error, ValueError):
        raise ValueError("截图损坏或过大，请在 PDF 原页重新框选较小的区域。") from None
    if payload.get("selection", "") == "":
        payload["selection"] = "〔请直接阅读框选截图〕"
    return PREFIX + base64.b64encode(data).decode("ascii")

