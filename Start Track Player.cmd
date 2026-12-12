@echo off
setlocal
set "TP_ZH=0"
if /i "%TRACKPLAYER_LANG%"=="zh-CN" set "TP_ZH=1"
if not defined TRACKPLAYER_LANG for /f %%L in ('powershell.exe -NoProfile -Command "(Get-UICulture).TwoLetterISOLanguageName"') do if /i "%%L"=="zh" set "TP_ZH=1"
if "%TP_ZH%"=="1" chcp 65001 >nul
pushd "%~dp0" || exit /b 1
set "TP_PYTHON=.venv\Scripts\python.exe"
if not exist "%TP_PYTHON%" (
    if "%TP_ZH%"=="1" (echo 请先运行 Setup Track Player.cmd，详见 README.zh-CN.md。) else echo Run Setup Track Player.cmd first. See README.md or README.zh-CN.md.
    goto failure
)
"%TP_PYTHON%" -c "import pymobiledevice3, trackplayer_web"
if errorlevel 1 (
    if "%TP_ZH%"=="1" (echo 依赖检查失败，请运行 .venv\Scripts\python.exe -m pip install -e .) else echo Check dependencies. Run .venv\Scripts\python.exe -m pip install -e .
    goto failure
)
"%TP_PYTHON%" -m trackplayer_web --reuse --port 8799
if errorlevel 1 goto failure
popd
exit /b 0
:failure
pause
popd
exit /b 1
