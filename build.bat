@echo off
REM Build VAT-Search Bot thành standalone Windows app (--onedir)
REM Output: dist\VAT Search Bot\VAT Search Bot.exe

REM Đóng app cũ (nếu đang chạy) để tránh PermissionError khi PyInstaller xóa folder
taskkill /F /IM "VAT Search Bot.exe" 2>nul
timeout /t 2 /nobreak >nul

REM Build ra build\stage rồi chép exe + _internal sang dist: giữ nguyên .env, config.json,
REM file .xlsx và .runtime của user trong dist.
".venv\Scripts\python.exe" -m PyInstaller ^
    --distpath build\stage ^
    --onedir --windowed ^
    --name "VAT Search Bot" ^
    --icon "icon.ico" ^
    --paths src ^
    --add-data "icon.ico;." ^
    --add-data "icon.jpg;." ^
    --add-data ".env.example;." ^
    --hidden-import openpyxl ^
    --hidden-import psutil ^
    --hidden-import selenium ^
    --collect-submodules selenium ^
    --hidden-import webdriver_manager ^
    --hidden-import imapclient ^
    --hidden-import dotenv ^
    --hidden-import googleapiclient ^
    --hidden-import googleapiclient.discovery ^
    --hidden-import google.oauth2.service_account ^
    --collect-submodules googleapiclient ^
    --collect-data googleapiclient ^
    --collect-submodules google.auth ^
    --exclude-module PySide6.QtNetwork ^
    --exclude-module PySide6.QtQml ^
    --exclude-module PySide6.QtQuick ^
    --exclude-module PySide6.QtWebEngineCore ^
    --exclude-module PySide6.QtWebEngineWidgets ^
    --exclude-module PySide6.QtMultimedia ^
    --exclude-module PySide6.QtMultimediaWidgets ^
    --exclude-module PySide6.QtCharts ^
    --exclude-module PySide6.QtPdf ^
    --exclude-module PySide6.QtPdfWidgets ^
    --exclude-module PySide6.Qt3DCore ^
    --exclude-module PySide6.QtDataVisualization ^
    --exclude-module PySide6.QtPositioning ^
    --exclude-module PySide6.QtBluetooth ^
    --exclude-module PySide6.QtSerialPort ^
    --exclude-module PySide6.QtSql ^
    --noconfirm --clean ^
    src\main_gui.py
if errorlevel 1 (echo BUILD FAIL & exit /b 1)

robocopy "build\stage\VAT Search Bot\_internal" "dist\VAT Search Bot\_internal" /MIR /NFL /NDL /NJH /NP
if errorlevel 8 (echo COPY FAIL & exit /b 1)
copy /Y "build\stage\VAT Search Bot\VAT Search Bot.exe" "dist\VAT Search Bot\" || exit /b 1
if not exist "dist\VAT Search Bot\.env" copy ".env.example" "dist\VAT Search Bot\.env"

echo.
echo ==========================================
echo Build done. Run: "dist\VAT Search Bot\VAT Search Bot.exe"
echo ==========================================
