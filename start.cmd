@echo off
cd /d "%~dp0"
docker info >nul 2>&1
if errorlevel 1 (
  echo Please start Docker Desktop in Linux containers mode and retry.
  pause
  exit /b 1
)
docker compose up -d --build --wait
if errorlevel 1 (
  docker compose logs --tail 30 app
  pause
  exit /b 1
)
for /f "tokens=2 delims=:" %%P in ('docker compose port app 8000') do (
  echo http://127.0.0.1:%%P
  echo API docs: http://127.0.0.1:%%P/docs
)
echo Run stop.cmd to stop. Data is kept in Docker.
pause
