@echo off
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0full.ps1" stop
if errorlevel 1 pause
