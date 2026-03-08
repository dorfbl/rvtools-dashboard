@echo off
echo ============================================================
echo   RVTools VMware Assessment and Planning Tool
echo ============================================================
echo.

:: Check Python
python3 --version >nul 2>&1
if errorlevel 1 (
    python --version >nul 2>&1
    if errorlevel 1 (
        echo [ERROR] Python not found. Please install Python 3.10+
        pause
        exit /b 1
    )
    set PYTHON=python
) else (
    set PYTHON=python3
)

:: Install dependencies
echo Installing dependencies...
%PYTHON% -m pip install -r requirements.txt -q
if errorlevel 1 (
    echo [ERROR] pip install failed
    pause
    exit /b 1
)

echo.
echo Starting server on http://localhost:5000
echo Press Ctrl+C to stop.
echo.
start "" http://localhost:5000
%PYTHON% app.py

pause
