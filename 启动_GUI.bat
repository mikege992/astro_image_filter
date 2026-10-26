@echo off
setlocal
cd /d "%~dp0"
chcp 936 >nul 2>nul
title AstroImageFilter v3.1.122

echo ==================================================
echo    AstroImageFilter v3.1.122   ������Ƭ��֡ɸѡ / �����ջ
echo    ��Qt �°���棺PySide6 + qfluentwidgets��
echo ==================================================
echo.

rem ---- 1) ��λ��ʵ Python ������������ Microsoft Store �� 0 �ֽڱ�����----
set "PY="
for /f "delims=" %%I in ('where python.exe 2^>nul') do (
    if not defined PY (
        echo "%%~I" | find /i "WindowsApps" >nul
        if errorlevel 1 set "PY=%%~I"
    )
)
set "PYARGS="
if not defined PY (
    for /f "delims=" %%I in ('where py.exe 2^>nul') do (
        if not defined PY (
            echo "%%~I" | find /i "WindowsApps" >nul
            if errorlevel 1 set "PY=%%~I"
        )
    )
    if defined PY set "PYARGS=-3"
)
if not defined PY (
    echo [����] δ��⵽���õ� Python ��������
    echo.
    echo ���Ȱ�װ Python 3.9 ����߰汾�� https://www.python.org/downloads/
    echo ��װʱ��ع�ѡ "Add python.exe to PATH"��װ�������˫�����ļ���
    echo.
    pause
    exit /b 1
)

rem ---- pythonw���޿���̨���ڣ��ص������ڲ�Ӱ����棩----
set "PYDIR=%~dp0"
for %%I in ("%PY%") do set "PYDIR=%%~dpI"
set "PYW=%PY%"
if exist "%PYDIR%pythonw.exe" set "PYW=%PYDIR%pythonw.exe"
for %%I in ("%PYW%") do set "IMG=%%~nxI"

echo [1/4] ������: %PY% %PYARGS%
echo.

rem ---- 2) �����������飬ȱʧ�Զ���װ ----
"%PY%" %PYARGS% -c "import numpy, cv2, astropy, rawpy, PIL" >nul 2>nul
if not errorlevel 1 goto :core_ok
echo [2/4] ���������ⲻ�����������Զ���װ����������Լ 1-3 ���ӣ�...
"%PY%" %PYARGS% -m pip install -r requirements.txt
if errorlevel 1 goto :core_fail
:core_ok
echo [2/4] ������������ͨ��
echo.

rem ---- 3) Qt �°����������飨PySide6 / qfluentwidgets / send2trash����ȱʧ�Զ���װ ----
"%PY%" %PYARGS% -c "import PySide6, qfluentwidgets, send2trash" >nul 2>nul
if not errorlevel 1 goto :qt_ok
echo [3/4] Qt ���������������������Զ���װ���״�Լ 100-300 MB����������...
"%PY%" %PYARGS% -m pip install -r requirements.txt
"%PY%" %PYARGS% -c "import PySide6, qfluentwidgets, send2trash" >nul 2>nul
if not errorlevel 1 goto :qt_ok
echo.
echo [����] Qt �°���棨v3.0.57��������װʧ�ܣ��޷����� Qt ���档
echo         ����ԭ�����粻ͨ / pip Դ������ / Python �汾���ɣ����� 3.9 �����ϣ���
echo         ���������ڱ������ֶ����ԣ�
echo             "%PY%" %PYARGS% -m pip install -r requirements.txt
echo.
goto :fallback
:qt_ok
echo [3/4] Qt �����������ͨ��
echo.

rem ---- 4) ���� Qt �°���棨v3.0.57��----
set "BEFORE=0"
for /f %%C in ('tasklist /fi "imagename eq %IMG%" /nh 2^>nul ^| find /c /i "%IMG%"') do set "BEFORE=%%C"
echo [4/4] �������� v3.0.57��Qt������ ...
start "" "%PYW%" %PYARGS% astro_filter_gui_qt.py
rem ��ѯ�Ƚ�����̳��֣�ͨ�� 2 ���ھ��������У����Լ 12 �����ʧ�ܡ�
rem �ɰ�д�� ping -n 11���ɵ� 10 �룩����Ϊ�˵Ƚ��棬ֻ��Ϊ�˵� tasklist
rem �ܲ鵽���̣��ĳɡ��ȶ̵ȡ��鲻�������ȡ��󣬾��������� 2 �����ʾ��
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
echo [����] v3.0.57��Qt������û�������ɹ���δ��⵽�µĽ�����̣���
echo         ����ԭ��PySide6 �뵱ǰ Python �汾��ƥ�䡢�Կ� / Զ�����滷�����Ƶȡ�
echo         ��ѱ����ڽ�ͼ�����������þɰ����Ӧ����
echo.
goto :fallback
:launched
echo.
echo AstroImageFilter v3.0.88��Qt �°棩�������������ڿɹرա�
exit /b 0

:core_fail
echo.
echo [����] ������װʧ�ܡ����������ڱ������ֶ�ִ�У�
echo     "%PY%" %PYARGS% -m pip install -r requirements.txt
echo.
pause
exit /b 1

:fallback
echo ��ѡ�����������
echo     [1] �˳����Ƽ�������������˫�����ļ���
echo     [2] ���þɰ� Tkinter ���棨v2.10.x�����ܽ��٣�
echo.
set "CH="
set /p "CH=���� 1 �� 2 �󰴻س���Ĭ�� 1��: "
if "%CH%"=="2" goto :launch_old
echo ���˳������������ɣ���ѱ����ڽ�ͼ������
pause
exit /b 1

:launch_old
echo.
echo ���������ɰ� Tkinter ���� v2.10.x ...
start "" "%PYW%" %PYARGS% astro_filter_gui.py
ping -n 4 127.0.0.1 >nul 2>nul
exit /b 0
