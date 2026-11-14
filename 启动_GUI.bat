@echo off
setlocal
cd /d "%~dp0"
chcp 936 >nul 2>nul
title AstroImageFilter v3.1.171

echo ==================================================
echo    AstroImageFilter v3.1.171   天文照片废帧筛选 / 对齐堆栈
echo    （Qt 新版界面：PySide6 + qfluentwidgets）
echo ==================================================
echo.

rem ---- 1) 定位真实 Python 解释器（跳过 Microsoft Store 的 0 字节别名）----
set "PY="
for /f "delims=" %%I in ('where python.exe 2^>nul') do (
    if not defined PY (
        echo "%%~I" | find /i "WindowsApps" >nul
        if errorlevel 1 (
            rem 跳过开发工具自带的 python（如 WorkBuddy），它没装本程序的依赖
            echo "%%~I" | find /i "workbuddy" >nul
            if errorlevel 1 set "PY=%%~I"
        )
    )
)
set "PYARGS="
if not defined PY (
    for /f "delims=" %%I in ('where py.exe 2^>nul') do (
        if not defined PY (
            echo "%%~I" | find /i "WindowsApps" >nul
            if errorlevel 1 (
                rem 跳过开发工具自带的 python（如 WorkBuddy），它没装本程序的依赖
                echo "%%~I" | find /i "workbuddy" >nul
                if errorlevel 1 set "PY=%%~I"
            )
        )
    )
    if defined PY set "PYARGS=-3"
)
if not defined PY (
    echo [错误] 未检测到可用的 Python 解释器。
    echo.
    echo 请先安装 Python 3.9 或更高版本： https://www.python.org/downloads/
    echo 安装时务必勾选 "Add python.exe to PATH"，装完后重新双击本文件。
    echo.
    pause
    exit /b 1
)

rem ---- pythonw（无控制台窗口；关掉本窗口不影响界面）----
set "PYDIR=%~dp0"
for %%I in ("%PY%") do set "PYDIR=%%~dpI"
set "PYW=%PY%"
if exist "%PYDIR%pythonw.exe" set "PYW=%PYDIR%pythonw.exe"
for %%I in ("%PYW%") do set "IMG=%%~nxI"

echo [1/4] 解释器: %PY% %PYARGS%
echo.

rem ---- 2) 核心依赖库检查，缺失自动安装 ----
"%PY%" %PYARGS% -c "import numpy, cv2, astropy, rawpy, PIL" >nul 2>nul
if not errorlevel 1 goto :core_ok
echo [2/4] 核心依赖库不完整，正在自动安装（需联网，约 1-3 分钟）...
echo         缺少的模块：
for %%M in (numpy cv2 astropy rawpy PIL) do (
    "%PY%" %PYARGS% -c "import %%M" >nul 2>nul
    if errorlevel 1 echo           - %%M
)
"%PY%" %PYARGS% -m pip install -r requirements.txt
if errorlevel 1 goto :core_fail
:core_ok
echo [2/4] 核心依赖库检查通过
echo.

rem ---- 3) Qt 新版界面依赖检查（PySide6 / qfluentwidgets / send2trash），缺失自动安装 ----
"%PY%" %PYARGS% -c "import PySide6, qfluentwidgets, send2trash" >nul 2>nul
if not errorlevel 1 goto :qt_ok
echo [3/4] Qt 界面依赖不完整，正在自动安装（首次约 100-300 MB，需联网）...
"%PY%" %PYARGS% -m pip install -r requirements.txt
"%PY%" %PYARGS% -c "import PySide6, qfluentwidgets, send2trash" >nul 2>nul
if not errorlevel 1 goto :qt_ok
echo.
echo [警告] Qt 新版界面（v3.0.57）依赖安装失败，无法启动 Qt 界面。
echo         常见原因：网络不通 / pip 源不可用 / Python 版本过旧（建议 3.9 及以上）。
echo         可联网后在本窗口手动重试：
echo             "%PY%" %PYARGS% -m pip install -r requirements.txt
echo.
goto :fallback
:qt_ok
echo [3/4] Qt 界面依赖检查通过
echo.

rem ---- 4) 启动 Qt 新版界面（v3.0.57）----
set "BEFORE=0"
for /f %%C in ('tasklist /fi "imagename eq %IMG%" /nh 2^>nul ^| find /c /i "%IMG%"') do set "BEFORE=%%C"
echo [4/4] 正在启动 v3.0.57（Qt）界面 ...
start "" "%PYW%" %PYARGS% astro_filter_gui_qt.py
rem 轮询等界面进程出现：通常 2 秒内就绪即放行，最多约 12 秒才判失败。
rem 旧版写死 ping -n 11（干等 10 秒）不是为了等界面，只是为了等 tasklist
rem 能查到进程；改成「先短等、查不到再续等」后，绝大多数情况 2 秒就提示。
ping -n 3 127.0.0.1 >nul 2>nul
set "AFTER=0"
for /f %%C in ('tasklist /fi "imagename eq %IMG%" /nh 2^>nul ^| find /c /i "%IMG%"') do set "AFTER=%%C"
if %AFTER% GTR %BEFORE% goto :launched
ping -n 5 127.0.0.1 >nul 2>nul
set "AFTER=0"
for /f %%C in ('tasklist /fi "imagename eq %IMG%" /nh 2^>nul ^| find /c /i "%IMG%"') do set "AFTER=%%C"
if %AFTER% GTR %BEFORE% goto :launched
ping -n 5 127.0.0.1 >nul 2>nul
set "AFTER=0"
for /f %%C in ('tasklist /fi "imagename eq %IMG%" /nh 2^>nul ^| find /c /i "%IMG%"') do set "AFTER=%%C"
if %AFTER% GTR %BEFORE% goto :launched
echo.
echo [警告] v3.0.57（Qt）界面没有启动成功（未检测到新的界面进程）。
echo         可能原因：PySide6 与当前 Python 版本不匹配、显卡 / 远程桌面环境限制等。
echo         请把本窗口截图反馈，或先用旧版界面应急。
echo.
goto :fallback
:launched
echo.
echo AstroImageFilter v3.0.88（Qt 新版）已启动，本窗口可关闭。
exit /b 0

:core_fail
echo.
echo [错误] 依赖安装失败。请联网后在本窗口手动执行：
echo     "%PY%" %PYARGS% -m pip install -r requirements.txt
echo.
pause
exit /b 1

:fallback
echo 请选择后续操作：
echo     [1] 退出（推荐：联网后重新双击本文件）
echo     [2] 改用旧版 Tkinter 界面（v2.10.x，功能较少）
echo.
set "CH="
set /p "CH=输入 1 或 2 后按回车（默认 1）: "
if "%CH%"=="2" goto :launch_old
echo 已退出。若问题依旧，请把本窗口截图反馈。
pause
exit /b 1

:launch_old
echo.
echo 正在启动旧版 Tkinter 界面 v2.10.x ...
start "" "%PYW%" %PYARGS% astro_filter_gui.py
ping -n 4 127.0.0.1 >nul 2>nul
exit /b 0
