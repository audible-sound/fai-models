@echo off
if not exist "%~dp0.venv\Scripts\pythonw.exe" (
    echo Could not find the project Python environment.
    pause
    exit /b 1
)
start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0review-fire-smoke-labels.py"
