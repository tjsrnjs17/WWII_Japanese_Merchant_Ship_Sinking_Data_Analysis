@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "NAVAL_NAME=%~n0"
set "NAVAL_SCRIPT=%~dpn0.py"
call "%~dp0..\..\run_collector.bat" %*
exit /b %ERRORLEVEL%
