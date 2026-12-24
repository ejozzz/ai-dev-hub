@echo off
REM Loads the VS 2022 MSVC build environment, then runs whatever command you pass.
REM Needed because this machine also has a VS Insiders install that lacks the desktop
REM C++ libs (msvcrt.lib); Rust must use the 2022 toolchain to link.
REM
REM Usage:
REM   scripts\with-msvc.bat cargo test
REM   scripts\with-msvc.bat cargo build
REM   scripts\with-msvc.bat npm run tauri:dev
REM
REM If your VS 2022 is installed elsewhere, edit VCVARS below (or use the
REM Developer PowerShell for VS 2022 instead).

set "VCVARS=C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars64.bat"
if not exist "%VCVARS%" set "VCVARS=C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat"

call "%VCVARS%" >nul
%*
