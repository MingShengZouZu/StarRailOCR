@echo off
chcp 65001 >nul
setlocal
set PYTHONUTF8=1

net session >nul 2>&1
if %ERRORLEVEL% neq 0 (
    echo Requesting Administrator privileges for game window scroll/click...
    set "SR_BAT=%~f0"
    set "SR_ARGS=%*"
    powershell -NoProfile -ExecutionPolicy Bypass -Command "if ($env:SR_ARGS) { Start-Process -FilePath $env:SR_BAT -ArgumentList $env:SR_ARGS -Verb RunAs } else { Start-Process -FilePath $env:SR_BAT -Verb RunAs }"
    exit /b 0
)

cd /d "%~dp0"
echo ==================================================
echo   StarRailOCR - Click Bag Scanner (--mode click)
echo   Press F8 or F12 anytime to abort safely.
echo ==================================================
echo.

python -m starrail_ocr scan --mode click %*
set EXIT_CODE=%ERRORLEVEL%

echo.
if %EXIT_CODE% neq 0 echo [ERROR] Exit code: %EXIT_CODE%
if /i "%SR_NO_PAUSE%" NEQ "1" pause
exit /b %EXIT_CODE%
