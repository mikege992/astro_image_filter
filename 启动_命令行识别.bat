@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ============================================
echo  AstroImageFilter v2.1 - 目录批量识别（多进程）
echo ============================================
echo.
set "DIR=%~1"
if "%DIR%"=="" set /p DIR=请把要识别的文件夹拖到本窗口后回车: 
set "DIR=%DIR:"=%"
echo.
echo 开始识别: %DIR%
echo  提示: 默认自动选择进程数；机械盘/网络盘建议加 --workers 3
echo.
python astro_image_filter.py "%DIR%"
echo.
pause
