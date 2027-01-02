@echo off
rem Downloads Surya, the optional high-accuracy reader for scanned books. Needed only once.
setlocal
cd /d "%~dp0"
title pdf2kindle - high accuracy

if not exist ".venv\Scripts\pdf2kindle.exe" (
    echo Run run.bat first to set up pdf2kindle, then run this again.
    goto :end
)
echo This adds Surya, which makes fewer mistakes in worn scanned books but is much slower.
echo It works best on a PC with a separate graphics card. The download is about 1.4 GB.
echo.
echo Surya is not open source. It is free for research, personal use and small companies.
echo Its terms: https://github.com/datalab-to/surya/blob/master/MODEL_LICENSE
echo.
choice /c YN /m "Accept those terms and download it now"
if errorlevel 2 goto :end
".venv\Scripts\pdf2kindle.exe" get-high-accuracy
if errorlevel 1 (
    echo Setup failed. Check your internet connection and run this again.
    goto :end
)
echo Start the app with run.bat and tick "High accuracy for scanned books". If it was already
echo open, reload the page.
:end
pause
