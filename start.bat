@echo off
rem Double-click this file to open the app. It needs Python 3.8 or newer and installs nothing.
setlocal
cd /d "%~dp0"
title Internship CRM
set "PY="

call :try py -3
if not defined PY call :try python

rem Anaconda and Miniconda do not put Python on the path by themselves.
if not defined PY call :conda "%USERPROFILE%\anaconda3"
if not defined PY call :conda "%USERPROFILE%\miniconda3"
if not defined PY call :conda "%USERPROFILE%\miniforge3"
if not defined PY call :conda "%LOCALAPPDATA%\anaconda3"
if not defined PY call :conda "%LOCALAPPDATA%\miniconda3"
if not defined PY call :conda "%ProgramData%\anaconda3"
if not defined PY call :conda "%ProgramData%\miniconda3"

if not defined PY goto missing
%PY% -m app %*
if errorlevel 1 pause
exit /b

:missing
echo Python was not found on this computer.
echo Install it from https://www.python.org/downloads/ and tick "Add python.exe to PATH".
echo Then double-click start.bat again.
pause
exit /b 1

:try
where %1 >nul 2>nul
if errorlevel 1 goto :eof
%* -c "import sys; sys.exit(sys.version_info < (3, 8))" >nul 2>nul
if errorlevel 1 goto :eof
set "PY=%*"
goto :eof

:conda
if not exist "%~1\python.exe" goto :eof
set "PATH=%~1;%~1\Library\mingw-w64\bin;%~1\Library\usr\bin;%~1\Library\bin;%~1\Scripts;%PATH%"
set PY="%~1\python.exe"
goto :eof
