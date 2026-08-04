@echo off
setlocal
cd /d "%~dp0"

where py >nul 2>nul
if %errorlevel%==0 (
  set "PYTHON_CMD=py -3"
) else (
  where python >nul 2>nul
  if not %errorlevel%==0 (
    echo Python 3 is required. Install Python 3, then run this file again.
    pause
    exit /b 1
  )
  set "PYTHON_CMD=python"
)

set "PYTHONDONTWRITEBYTECODE=1"
%PYTHON_CMD% -B server.py
if errorlevel 1 goto :error
goto :eof

:error
echo.
echo tutor Chatbot could not start. Review the error above.
pause
exit /b 1
