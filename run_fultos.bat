@echo off
setlocal EnableExtensions DisableDelayedExpansion

set "FULTOS_PROJECT=%USERPROFILE%\OneDrive\Desktop\FultosAgent"
if defined OneDrive if exist "%OneDrive%\Desktop\FultosAgent\main.py" (
    set "FULTOS_PROJECT=%OneDrive%\Desktop\FultosAgent"
)
set "FULTOS_PYTHON=%FULTOS_PROJECT%\.venv\Scripts\pythonw.exe"

if not exist "%FULTOS_PROJECT%\main.py" (
    >&2 echo FultosAgent was not found at "%FULTOS_PROJECT%".
    pause
    exit /b 1
)
if not exist "%FULTOS_PYTHON%" (
    >&2 echo The FultosAgent virtual environment was not found at "%FULTOS_PYTHON%".
    pause
    exit /b 1
)

start "" /d "%FULTOS_PROJECT%" "%FULTOS_PYTHON%" "%FULTOS_PROJECT%\main.py"
if errorlevel 1 (
    >&2 echo Windows could not start FultosAgent.
    pause
    exit /b 1
)
exit /b 0
