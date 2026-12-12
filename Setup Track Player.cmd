@echo off
setlocal
set "TP_ZH=0"
if /i "%TRACKPLAYER_LANG%"=="zh-CN" set "TP_ZH=1"
if not defined TRACKPLAYER_LANG for /f %%L in ('powershell.exe -NoProfile -Command "(Get-UICulture).TwoLetterISOLanguageName"') do if /i "%%L"=="zh" set "TP_ZH=1"
if "%TP_ZH%"=="1" chcp 65001 >nul
pushd "%~dp0" || exit /b 1
set "TP_PYTHON=.venv\Scripts\python.exe"
if exist ".venv" goto existing
py -3 -c "import sys; sys.exit(sys.version_info < (3,10))" >nul 2>&1
if not errorlevel 1 (
    py -3 -m venv .venv
) else (
    python -c "import sys; sys.exit(sys.version_info < (3,10))" >nul 2>&1
    if errorlevel 1 goto python_missing
    python -m venv .venv
)
if errorlevel 1 goto failure
if not exist "%TP_PYTHON%" goto failure
if "%TP_ZH%"=="1" (echo 正在向项目的 .venv 安装 Track Player 和依赖…) else echo Track Player - Installing packages in .venv ...
"%TP_PYTHON%" -m pip install -e .
if errorlevel 1 goto failure
:existing
if not exist "%TP_PYTHON%" goto failure
"%TP_PYTHON%" -c "import sys, pymobiledevice3, trackplayer_web; from importlib.metadata import version; sys.exit(sys.version_info < (3,10) or version('track-player') != '0.12.0')"
if errorlevel 1 goto failure
if "%TP_ZH%"=="1" (echo 安装已就绪，请打开 Start Track Player.cmd。) else echo Ready. Open Start Track Player.cmd
popd
exit /b 0

:python_missing
if "%TP_ZH%"=="1" (echo 请先安装 Python 3.10 或更高版本。https://www.python.org/downloads/windows/) else echo Install Python 3.10+ from https://www.python.org/downloads/windows/
goto help
:failure
if "%TP_ZH%"=="1" (echo 请检查 .venv 和网络连接，详见 README.zh-CN.md。) else echo Check .venv and the network. See README.md or README.zh-CN.md.
if "%TP_ZH%"=="1" (echo 如需修复本项目环境，请运行 .venv\Scripts\python.exe -m pip install -e .) else echo To repair this project's environment, run .venv\Scripts\python.exe -m pip install -e .
:help
pause
popd
exit /b 1
