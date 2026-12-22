@echo off
setlocal
cd /d "%~dp0"
rem Only this process uses the C locale for the Realtek Windows prebuild tools.
set "LANG=C"
set "LC_ALL=C"
set "LC_CTYPE=C"
set "PRESHARE_CLI=%LOCALAPPDATA%\Programs\Arduino IDE\resources\app\lib\backend\resources\arduino-cli.exe"
if not exist "%PRESHARE_CLI%" set "PRESHARE_CLI=%ProgramFiles%\Arduino IDE\resources\app\lib\backend\resources\arduino-cli.exe"
if not exist "%PRESHARE_CLI%" set "PRESHARE_CLI=arduino-cli.exe"
"%PRESHARE_CLI%" compile --fqbn realtek:AmebaPro2:Ameba_AMB82-MINI --jobs 4 "%~dp0auto_light"
if errorlevel 1 goto failed
echo Compile OK. Nothing has been uploaded.
if not "%~1"=="--no-pause" pause
exit /b 0
:failed
echo Compile failed. See the messages above.
if not "%~1"=="--no-pause" pause
exit /b 1
