@echo off
setlocal
cd /d "%~dp0"

echo Starting AI Dev Hub (dev mode)...
echo.

if not exist "node_modules" (
  echo Installing npm dependencies...
  call npm install
  if errorlevel 1 goto :fail
)

set "VCVARS=C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars64.bat"
if not exist "%VCVARS%" set "VCVARS=C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat"

if not exist "%VCVARS%" (
  echo ERROR: VS 2022 vcvars64.bat not found.
  echo Install Visual Studio 2022 "Desktop development with C++".
  goto :fail
)

call "%VCVARS%" >nul
if errorlevel 1 goto :fail

call npm run tauri:dev
if errorlevel 1 goto :fail

exit /b 0

:fail
echo.
echo Failed to launch AI Dev Hub (exit code %errorlevel%).
pause
exit /b 1
