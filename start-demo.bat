@echo off
chcp 65001 >nul
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (set PY=py -3) else (set PY=python)

if not exist .venv (
  echo 首次启动，创建运行环境（约 1-3 分钟）…
  %PY% -m venv .venv || (pause & exit /b 1)
  .venv\Scripts\pip install -q -r server\requirements.txt || (pause & exit /b 1)
)

set BILLHUB_DEMO=1
set BILLHUB_DB=%cd%\data\demo.db
echo 演示模式启动：http://127.0.0.1:8300 （合成数据）
start "" http://127.0.0.1:8300
.venv\Scripts\uvicorn server.main:app --port 8300
pause
