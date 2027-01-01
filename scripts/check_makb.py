"""Validate, try and install a reviewed MAKB data file. Python 3.11+, no network."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
import tempfile
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from server import knowledge

PACKS = ROOT / "knowledge"
PROMPT = "docs/MAKB-expansion-prompt.txt"
TEXT = ("title", "locator", "conditions", "cue", "result", "boundary", "tip")


def require(valid, info):
    if not valid:
        raise ValueError(info)


def distinct(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, f"重复的 JSON 字段 {key}")
        result[key] = value
    return result


def check_text(value, where):
    require(isinstance(value, str) and value.strip(), where + " 需要非空字符串")
    require(not re.search(r"[\x00-\x09\x0b-\x1f]", value), where + " 存在控制字符，请检查 TeX 反斜线")
    require(value.count("$") % 2 == 0, where + " 数学定界符不成对")


def strings(items, where, empty=False):
    require(isinstance(items, list) and (empty or items), where + " 需要字符串数组")
    for s in items:
        check_text(s, where)
    require(len(items) == len(set(items)), where + " 数组有重复值")


def validate(files: dict[str, bytes]):
    ids, titles, links = {}, set(), []
    for name, raw in files.items():
        pack = json.loads(raw.decode("utf-8"), object_pairs_hook=distinct)
        require(isinstance(pack, dict), name + " 顶层需要对象")
        require(not set(pack) - {"source", "citation", "cards", "titleKey", "anchors"}, name + " 有多余的顶层字段")
        for key in ("source", "citation"):
            check_text(pack.get(key), f"{name} {key}")
        cards = pack.get("cards")
        require(isinstance(cards, list) and cards, name + " cards 需要非空数组")
        local = set()
        for index, c in enumerate(cards, 1):
            require(isinstance(c, dict), f"{name} 第 {index} 张需要对象")
            uid = c.get("id")
            require(isinstance(uid, str) and re.fullmatch(r"[A-Z][A-Z0-9]*-[0-9]{2,}", uid),
                    f"{name} 第 {index} 张的编号无效")
            where = f"{name} {uid} "
            require(uid not in ids, where + f"编号重复，已见 {ids.get(uid)}")
            ids[uid] = name
            local.add(uid)
            require(not set(c) - {*TEXT, "id", "steps", "tags", "next", "details"}, where + "有多余的字段")
            for key in TEXT:
                check_text(c.get(key), where + key)
            if "details" in c:
                check_text(c["details"], where + "details")
            for key in ("steps", "tags", "next"):
                strings(c.get(key), where + key, empty=key == "next")
            require(2 <= len(c["steps"]) <= 5, where + "推导需要 2 至 5 步")
            require(50 <= len(c["tip"]) <= 220, where + "tip 需 50 至 220 字符")
            require(all(knowledge.tag_key(t) for t in c["tags"]), where + "有无法检索的标签")
            require(uid not in c["next"], where + "不能链接自身")
            for key in ("title", "tip"):
                require(not re.search(r"[\r\n]|<\s*/?\s*(?:system|script|assistant|user)\b", c[key], re.I),
                        where + key + " 仅接受单行方法说明")
            links.append((where, c["next"]))
        if "titleKey" in pack or "anchors" in pack:
            digest = pack.get("titleKey")
            require(isinstance(digest, str) and re.fullmatch("[a-f0-9]{64}", digest), name + " 需要有效 titleKey")
            require(digest not in titles, name + " 该标题已有原文定位表，请避免覆盖")
            titles.add(digest)
            table = pack.get("anchors")
            require(isinstance(table, dict) and table, name + " 需要配套的 anchors")
            for label, values in table.items():
                check_text(label, name + " 节点标签")
                strings(values, name + " " + label)
                require(set(values) <= local, name + " 原文定位只能指向本文件的卡片")
    for where, targets in links:
        require(set(targets) <= ids.keys(), where + "引用了不存在的卡片 " + str(set(targets) - ids.keys()))
    return len(ids)


def snapshot(extra: Path | None):
    files = {p.name: p.read_bytes() for p in PACKS.glob("*.json")}
    if extra is not None:
        require(bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*\.json", extra.name)),
                "新文件请使用英文或数字命名，可带连字符或下划线，以 .json 结尾")
        require(extra.name.casefold() not in {name.casefold() for name in files},
                "文件名与现有库相同。检查已安装的库时请省去文件参数。")
        files[extra.name] = extra.read_bytes()
    count = validate(files)
    return files, count


def export_kit(path, files):
    require(path.suffix.lower() == ".zip", "扩库包文件名应以 .zip 结尾")
    with ZipFile(path, "x", compression=ZIP_DEFLATED) as z:
        for name, raw in sorted(files.items()):
            z.writestr("MAKB/knowledge/" + name, raw)
        for name in ("LICENSE", "knowledge/README.md", PROMPT, "scripts/check_makb.py",
                     "server/__init__.py", "server/knowledge.py"):
            z.write(ROOT / name, "MAKB/" + name)
    print("已导出扩库包", path)


def main():
    parser = argparse.ArgumentParser(description="离线检查本地库和可选的一份新 JSON。默认只检查。")
    parser.add_argument("extra", nargs="?", type=Path, help="尚未放进 knowledge 的单个 JSON 文件")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--install", action="store_true", help="检查后将已由你校读的候选文件写入 knowledge，拒绝覆盖")
    action.add_argument("--kit", type=Path, help="打包当前知识库、扩库提示词和检索工具")
    parser.add_argument("--query", action="append", default=[], help="测试真实文章外的检索，可多次指定")
    parser.add_argument("--title", default="", help="精确标题，用于计算 titleKey 和测试原文定位")
    parser.add_argument("--label", default="", help="配合 --title 使用的实际节点标签")
    args = parser.parse_args()
    require(not args.install or args.extra is not None, "--install 需要一个待安装 JSON")
    require(not args.kit or args.extra is None, "--kit 只打包已安装的库")
    files, count = snapshot(args.extra)
    # Use exactly the same scorer as the running app, without altering its files.
    with tempfile.TemporaryDirectory() as directory:
        old = knowledge.DIRECTORY
        try:
            knowledge.DIRECTORY = Path(directory)
            for name, raw in files.items():
                (knowledge.DIRECTORY / name).write_bytes(raw)
            knowledge.catalogue.cache_clear()
            knowledge.index.cache_clear()
            data = knowledge.catalogue()
            print(f"结构检查通过，{len(files)} 组、{count} 张卡，MAKB {data['version']}。数学内容仍需人工校读。")
            if args.title:
                print("titleKey", knowledge.title_key(args.title))
            for q in args.query or ([""] if args.label else []):
                hits = knowledge.match(True, title=args.title, label=args.label, question=q)["hits"]
                print(q or args.label, "→", "、".join(f"{h['id']} ({h['reason']})" for h in hits) or "无命中")
        finally:
            knowledge.DIRECTORY = old
            knowledge.catalogue.cache_clear()
            knowledge.index.cache_clear()
    if args.install:
        target = PACKS / args.extra.name
        with target.open("xb") as stream:
            stream.write(files[args.extra.name])
        print("已新增", target, "。请重启 Math Atom。")
    if args.kit:
        export_kit(args.kit, files)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, RecursionError) as exc:
        sys.exit(f"未通过检查或未完成操作。{exc}")
