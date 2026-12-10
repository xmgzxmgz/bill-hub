#!/bin/bash
# bill-hub 一键启动（macOS / Linux）：双击即可，自动装依赖并打开浏览器
cd "$(dirname "$0")" || exit 1

PY=""
for c in python3.12 python3.11 python3.10 python3; do
  command -v "$c" >/dev/null 2>&1 && PY="$c" && break
done
if [ -z "$PY" ]; then
  echo "✗ 未找到 Python 3。请先安装：https://www.python.org/downloads/"
  echo "按任意键退出…"; read -n 1 -s; exit 1
fi

if [ ! -d .venv ]; then
  echo "首次启动，正在创建运行环境（约 1-3 分钟）…"
  "$PY" -m venv .venv || { echo "✗ 虚拟环境创建失败"; read -n 1 -s; exit 1; }
  .venv/bin/pip install -q --upgrade pip
  .venv/bin/pip install -q -r server/requirements.txt || {
    echo "✗ 依赖安装失败，请检查网络后重试"; read -n 1 -s; exit 1; }
  echo "环境就绪。"
fi

echo "bill-hub 启动中：http://127.0.0.1:8300  （关闭此窗口即停止服务）"
( sleep 2; open "http://127.0.0.1:8300" 2>/dev/null || xdg-open "http://127.0.0.1:8300" 2>/dev/null ) &
exec .venv/bin/uvicorn server.main:app --port 8300
