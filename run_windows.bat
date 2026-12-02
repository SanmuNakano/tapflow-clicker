@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" goto check
where py >nul 2>&1
if errorlevel 1 goto usepython
py -3 -m venv .venv
if errorlevel 1 goto failed
goto check
:usepython
python -m venv .venv
if errorlevel 1 goto failed
:check
".venv\Scripts\python.exe" -c "from PySide6.QtWidgets import QApplication" >nul 2>&1
if not errorlevel 1 goto launch
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto failed
:launch
start "" ".venv\Scripts\pythonw.exe" "%~dp0main.py"
exit /b 0
:failed
echo TapFlow setup failed. Please check your Python 3.9+ installation.
pause
exit /b 1
