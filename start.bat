@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo bill-hub 启动中…

where py >nul 2>nul
if %errorlevel%==0 (set PY=py -3) else (set PY=python)

if not exist .venv (
  echo 首次启动，创建运行环境（约 1-3 分钟）…
  %PY% -m venv .venv || (echo 虚拟环境创建失败 & pause & exit /b 1)
  .venv\Scripts\pip install -q --upgrade pip
  .venv\Scripts\pip install -q -r server\requirements.txt || (echo 依赖安装失败，请检查网络 & pause & exit /b 1)
)

echo 浏览器将自动打开 http://127.0.0.1:8300
start "" http://127.0.0.1:8300
.venv\Scripts\uvicorn server.main:app --port 8300
pause
