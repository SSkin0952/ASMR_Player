@echo off
cd /d "%~dp0"
if exist "%~dp0.venv\Scripts\pythonw.exe" (
  start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0scripts\vtt_luna_helper.pyw"
) else (
  start "" pythonw "%~dp0scripts\vtt_luna_helper.pyw"
)
