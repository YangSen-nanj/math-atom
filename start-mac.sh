#!/usr/bin/env bash
# Run from the extracted folder, or type "bash " and drag this file into Terminal.
set -euo pipefail
cd "$(dirname "$0")"

if [[ ! -f dist/index.html ]]; then
  printf '%s\n' '找不到网页文件。请使用带 dist 的发布包，或先运行 npm ci 和 npm run build。' >&2
  exit 1
fi

has_python() {
  "$1" -c 'import sys; sys.exit(sys.version_info < (3, 11))' >/dev/null 2>&1
}

has_backend() {
  has_python "$1" && "$1" -c 'import fastapi, uvicorn, httpx' >/dev/null 2>&1
}

# Read the activated environment if already compatible. Never install into it.
if has_backend .venv/bin/python; then
  runtime=.venv/bin/python
elif [[ -n "${VIRTUAL_ENV:-}" ]] && has_backend "$VIRTUAL_ENV/bin/python"; then
  runtime="$VIRTUAL_ENV/bin/python"
else
  runtime=.venv/bin/python
  if [[ ! -e .venv ]]; then
    interpreter=""
    for candidate in python3 python3.13 python3.12 python3.11 python3.14; do
      if has_python "$candidate"; then
        interpreter=$candidate
        break
      fi
    done
    if [[ -z "$interpreter" ]]; then
      printf '%s\n' '需要 Python 3.11 或更高版本。也可先激活旧版 Math Atom 的虚拟环境，再运行这个脚本。' >&2
      exit 1
    fi
    "$interpreter" -m venv .venv
  fi
  if ! has_python "$runtime"; then
    printf '%s\n' '这个文件夹里的 .venv 不可用。请在一个新文件夹解压发布包后再运行。' >&2
    exit 1
  fi
  "$runtime" -m pip install -r requirements.txt
fi
if ! command -v pdftotext >/dev/null 2>&1; then
  printf '%s\n' '提示：解析 PDF 需要 pdftotext，请确认终端能运行 pdftotext -v。TeX 和内置示例仍可使用。'
fi
port="${MATH_ATOM_PORT:-3000}"
printf '%s\n' "Math Atom 0.9.0 · 启动成功后打开 http://127.0.0.1:$port" '按 Ctrl+C 停止服务。'
exec "$runtime" -m server.run --port "$port"
