@echo off
chcp 65001 >nul
setlocal
set PYTHONUTF8=1
cd /d "%~dp0"

echo ==================================================
echo   StarRailOCR - 4K / 16:9 ROI Calibration
echo ==================================================
echo.

python -m starrail_ocr calibrate %*
set EXIT_CODE=%ERRORLEVEL%

if %EXIT_CODE% equ 0 (
    if exist "output\calibration_preview.png" start "" "output\calibration_preview.png"
)
echo.
if /i "%SR_NO_PAUSE%" NEQ "1" pause
exit /b %EXIT_CODE%
