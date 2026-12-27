@echo off
title SUBANIMATIONS
cd /d "%~dp0"
echo Starting SUBANIMATIONS...
python run.py
if errorlevel 1 (
  echo.
  echo SUBANIMATIONS could not start. Install Python 3.10+ and run:
  echo   python -m pip install -r requirements.txt
  pause
)
