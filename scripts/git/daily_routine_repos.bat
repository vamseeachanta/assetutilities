@echo off
setlocal
rem Pass the directories to process as quoted arguments.
set "routine=%~dp0daily_routine.bat"
if not exist "%routine%" exit /b 1
:next
if "%~1"=="" exit /b 0
pushd "%~1" || exit /b 1
call "%routine%"
set "result=%errorlevel%"
popd
if not "%result%"=="0" exit /b %result%
shift
goto next
