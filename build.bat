@echo off
chcp 65001 >nul
cd /d "%~dp0"

rem 使用已安装 Scrapling / Camoufox 的虚拟环境
set "PY=C:\Users\yuan\.venvs\scrapling\Scripts\python.exe"
if not exist "%PY%" set "PY=python"

echo [1/2] 清理旧构建...
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist

echo [2/2] PyInstaller 打包...
"%PY%" -m PyInstaller --noconfirm --clean --onefile --windowed ^
  --name AmazonSpider ^
  --distpath dist --workpath build ^
  --collect-all curl_cffi ^
  --collect-all scrapling ^
  --collect-all camoufox ^
  --collect-all patchright ^
  --collect-submodules playwright ^
  --hidden-import bs4 ^
  --hidden-import lxml ^
  --hidden-import openpyxl ^
  --exclude-module tests ^
  main.py

if errorlevel 1 (
    echo 打包失败
    exit /b 1
)
echo 完成：dist\AmazonSpider.exe
