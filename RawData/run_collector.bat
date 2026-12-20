@echo off
setlocal EnableExtensions DisableDelayedExpansion
if not defined NAVAL_SCRIPT (
    echo Open the collect_*.bat file beside the data.
    exit /b 1
)
chcp 65001 >nul
set "PYTHONUTF8=1"
set "PYTHONDONTWRITEBYTECODE=1"
set "VENV=%~dp0.venv\Scripts\python.exe"
set "ACTION="
set "MENU="
if not "%~1"=="" goto interpreter
set "MENU=1"
echo %NAVAL_NAME%
echo 1. Verify existing data offline
echo 2. Download from the original source
if /i "%NAVAL_NAME%"=="collect_janac" goto janac
choice /c 12 /m "Select"
if errorlevel 3 goto failed
if errorlevel 2 set "ACTION=download"
if not defined ACTION set "ACTION=verify"
goto interpreter
:janac
echo 3. Restore the GitHub archive for v5
choice /c 123 /m "Select"
if errorlevel 4 goto failed
if errorlevel 3 set "ACTION=archive"
if not defined ACTION if errorlevel 2 set "ACTION=download"
if not defined ACTION set "ACTION=verify"

:interpreter
if defined NAVAL_PYTHON goto custom
if exist "%VENV%" goto usevenv
py -3 -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>&1
if not errorlevel 1 (
    set "PY=py -3"
    goto selected
)
python -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>&1
if errorlevel 1 (
    echo Install Python 3.10 or later, or set NAVAL_PYTHON to python.exe.
    goto failed
)
set "PY=python"
goto selected
:custom
set PY="%NAVAL_PYTHON%"
goto selected
:usevenv
set PY="%VENV%"

:selected
if /i "%NAVAL_NAME%"=="collect_sorg" goto run
if /i "%NAVAL_NAME%"=="collect_janac" goto run
if "%ACTION%"=="verify" goto run
for %%A in (verify --help -h --verify --status) do if /i "%~1"=="%%A" goto run
if exist "%VENV%" goto dependencies
%PY% -m venv "%~dp0.venv"
if errorlevel 1 goto failed
:dependencies
set PY="%VENV%"
%PY% -c "import numpy, pandas, lxml.html, netCDF4, pydap.client, requests, ecmwf.datastores" >nul 2>&1
if not errorlevel 1 goto run
%PY% -m pip install -r "%~dp0requirements.txt"
if errorlevel 1 goto failed
:run
%PY% "%NAVAL_SCRIPT%" %ACTION% %*
set "RC=%ERRORLEVEL%"
if defined MENU pause
exit /b %RC%

:failed
if defined MENU pause
exit /b 1
