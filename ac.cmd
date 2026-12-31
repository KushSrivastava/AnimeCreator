@echo off
setlocal
set "PATH=%~dp0tools\ffmpeg\bin;%PATH%"
set "PYTHONUTF8=1"
if not exist "%~dp0.venv\Scripts\python.exe" (
  echo AnimeCreator is not set up yet. Run: powershell -ExecutionPolicy Bypass -File "%~dp0setup.ps1" -Models
  exit /b 1
)
"%~dp0.venv\Scripts\python.exe" -m animecreator %*
