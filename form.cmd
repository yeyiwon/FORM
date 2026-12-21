@echo off
setlocal
if defined FORM_BLENDER goto ready
set "FORM_BLENDER=%ProgramFiles%\Blender Foundation\Blender 5.2\blender.exe"
if exist "%FORM_BLENDER%" goto ready
set "FORM_BLENDER=%LOCALAPPDATA%\FORM\blender-5.2.6-windows-x64\blender.exe"
if exist "%FORM_BLENDER%" goto ready
echo Blender 5.2 required. Portable download from download.blender.org, about 406 MB.
choice /C YN /M "Download and verify Blender for this user"
if errorlevel 2 exit /b 1
call "%~dp0get-blender.cmd"
if errorlevel 1 goto missing
:ready
for %%F in ("%FORM_BLENDER%") do set "PY=%%~dpF5.2\python\bin\python.exe"
if not exist "%FORM_BLENDER%" goto missing
if not exist "%PY%" goto missing
"%PY%" -EsB "%~dp0start.py" %*
exit /b %errorlevel%
:missing
echo Install Blender 5.2 for Windows x64 or set FORM_BLENDER to blender.exe.
pause
exit /b 1
