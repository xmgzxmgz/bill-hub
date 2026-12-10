#!/bin/bash
# bill-hub 演示模式（双击体验）：使用独立演示库 + 自动导入合成数据，不影响你的正式数据
cd "$(dirname "$0")" || exit 1

PY=""
for c in python3.12 python3.11 python3.10 python3; do
  command -v "$c" >/dev/null 2>&1 && PY="$c" && break
done
if [ -z "$PY" ]; then
  echo "✗ 未找到 Python 3。请先安装：https://www.python.org/downloads/"
  read -n 1 -s; exit 1
fi

if [ ! -d .venv ]; then
  echo "首次启动，正在创建运行环境（约 1-3 分钟）…"
  "$PY" -m venv .venv || { read -n 1 -s; exit 1; }
  .venv/bin/pip install -q -r server/requirements.txt || { read -n 1 -s; exit 1; }
fi

mkdir -p data
export BILLHUB_DEMO=1
export BILLHUB_DB="$PWD/data/demo.db"
echo "演示模式启动：http://127.0.0.1:8300 （合成数据，随便点）"
( sleep 3; open "http://127.0.0.1:8300" 2>/dev/null || xdg-open "http://127.0.0.1:8300" 2>/dev/null ) &
exec .venv/bin/uvicorn server.main:app --port 8300
