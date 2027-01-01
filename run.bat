@echo off
rem One-click launcher for Windows: double-click to set up (first run only) and start pdf2kindle.
setlocal
cd /d "%~dp0"
title pdf2kindle

if not exist "pyproject.toml" (
    echo Some files are missing. If you opened this from inside the ZIP file, close this window,
    echo right-click the ZIP, choose "Extract All", and run run.bat from the extracted folder.
    goto :fail
)
if exist ".venv\Scripts\pdf2kindle.exe" goto :ocr

echo === First run: installing pdf2kindle. This can take a few minutes. ===
rem uv installs the app, and downloads Python 3.12 (the tested version) if this PC lacks it.
set "UV=uv"
where uv >nul 2>nul
if not errorlevel 1 goto :install
set "UV=%CD%\.uv\uv.exe"
if exist "%UV%" goto :install
set "UV_UNMANAGED_INSTALL=%CD%\.uv"
powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://astral.sh/uv/install.ps1 | iex"
if not exist "%UV%" goto :fail
:install
"%UV%" sync --no-dev --python 3.12
if errorlevel 1 goto :fail
if not exist ".venv\Scripts\pdf2kindle.exe" goto :fail

:ocr
set "TESS=%ProgramFiles%\Tesseract-OCR\tesseract.exe"
where tesseract >nul 2>nul
if not errorlevel 1 goto :models
if exist "%TESS%" goto :models
echo.
echo Tesseract OCR is not installed. Without it, scanned pages are kept as page images.
choice /c YN /m "Install Tesseract now (recommended)"
if errorlevel 2 goto :start
where winget >nul 2>nul
if errorlevel 1 (
    echo This PC cannot install it automatically. Install it from
    echo https://github.com/UB-Mannheim/tesseract/wiki and run this again.
    goto :start
)
winget install --id UB-Mannheim.TesseractOCR -e --silent --accept-source-agreements --accept-package-agreements

:models
set "TESSDATA=%USERPROFILE%\.pdf2kindle\tessdata"
if not exist "%TESSDATA%" mkdir "%TESSDATA%"
rem Each model is renamed into place once complete, so a broken download is retried next time.
for %%L in (ben eng osd) do if not exist "%TESSDATA%\%%L.traineddata" (
    echo Downloading the %%L text recognition model, first run only...
    curl -fsSL -o "%TESSDATA%\%%L.part" "https://github.com/tesseract-ocr/tessdata_best/raw/main/%%L.traineddata" && move /y "%TESSDATA%\%%L.part" "%TESSDATA%\%%L.traineddata" >nul || echo Download failed. Scanned books may not convert well until you run this again online.
)

:start
echo.
echo Starting pdf2kindle. Keep this window open while you use it; close it to stop.
".venv\Scripts\pdf2kindle.exe" serve --open %*
goto :end

:fail
echo.
echo Setup failed. See the messages above, check your internet connection and try again.
:end
pause
