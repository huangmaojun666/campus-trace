@echo off
setlocal
cd /d "%~dp0"
where node >nul 2>nul
if not errorlevel 1 set "CAMPUS_NODE=node"
if not defined CAMPUS_NODE (
  for /d %%D in ("%ProgramFiles%\WindowsApps\OpenAI.CodexPrimaryRuntime*") do if exist "%%~fD\dependencies\node\bin\node.exe" set "CAMPUS_NODE=%%~fD\dependencies\node\bin\node.exe"
)
if not defined CAMPUS_NODE (
  echo Node.js 24 is required. Install Node.js and reopen this file.
  pause
  exit /b 1
)
if not exist "node_modules\vite\bin\vite.js" (
  echo Dependencies are missing. Run npm ci in the project folder first.
  pause
  exit /b 1
)
echo Mock preview: http://127.0.0.1:5173/#/login
echo This mode uses sample data and does not connect to the real backend.
"%CAMPUS_NODE%" node_modules\vite\bin\vite.js frontend --mode mock --host 127.0.0.1 --port 5173
pause
