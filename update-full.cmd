@echo off
cd /d "%~dp0"
echo This will restart only the campus app. Finish experiments first.
echo Session model settings will be cleared. Completed experiment archives are kept.
choice /C YN /M "Apply the update"
if errorlevel 2 exit /b 0
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\update_full.ps1"
if errorlevel 1 (
  pause
  exit /b 1
)
echo Updated. Refresh the open tabs at http://127.0.0.1:18089/
pause
