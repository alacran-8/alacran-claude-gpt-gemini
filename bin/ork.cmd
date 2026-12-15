@echo off
setlocal DisableDelayedExpansion
set "PYTHONSAFEPATH=1"
if defined PYTHONPATH (set "PYTHONPATH=%~dp0..;%PYTHONPATH%") else (set "PYTHONPATH=%~dp0..")
python -m ork %*
exit /b %errorlevel%
