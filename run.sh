#!/bin/zsh
# bill-hub 启动脚本：首次运行自动建虚拟环境装依赖
cd "$(dirname "$0")"

if [ ! -d .venv ]; then
  echo "[*] 首次运行，创建虚拟环境…"
  python3 -m venv .venv
  .venv/bin/pip install -q -r server/requirements.txt
fi

echo "[*] 启动 bill-hub：http://127.0.0.1:8300"
.venv/bin/uvicorn server.main:app --port 8300 --reload
