@echo off
cd /d "%~dp0"
if not exist "tools\LunaTranslator-Windows\LunaTranslator_x64\LunaTranslator.exe" (
  echo Optional translator is not installed. Run setup.ps1 -WithTranslator.
  pause
  exit /b 1
)
cd /d "%~dp0tools\LunaTranslator-Windows\LunaTranslator_x64"
start "" "LunaTranslator.exe"
