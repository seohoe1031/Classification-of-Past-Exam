@echo off
rem Copies chosen med1-data outputs (question sheets, answers, study notes, transcripts) into Google Drive "01. KNU MED".
rem Needs Google Drive for Desktop (G:) and Python. Downloads the latest drive_upload.py each time.
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
set "PY=%TEMP%\med1_drive_upload.py"
curl -fsSL -o "%PY%" "https://raw.githubusercontent.com/seohoe1031/med1-data/main/_%%EC%%9E%%90%%EB%%8F%%99%%EA%%B4%%80%%EB%%A6%%AC/tools/drive_upload.py"
if errorlevel 1 (echo Could not download the script. Check the internet connection. & pause & exit /b 1)
set "PYEXE=py -3"
where python >nul 2>nul && set "PYEXE=python"
%PYEXE% -I "%PY%" %*
echo.
pause
