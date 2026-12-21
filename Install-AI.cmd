@echo off
setlocal
echo FORM Studio - Windows x64 - Blender + Python + SDXL + Canny
echo Allow 25 GiB free. About 7.3 GB of model weights plus runtime downloads.
echo Review the model licenses before accepting:
echo https://huggingface.co/stabilityai/stable-diffusion-xl-base-1.0
echo https://huggingface.co/diffusers/controlnet-canny-sdxl-1.0-small
if "%~1"=="--accept" goto install
choice /C YN /M "Install and test on this PC"
if errorlevel 2 exit /b 1
:install
if defined FORM_BLENDER goto run
set "FORM_BLENDER=%ProgramFiles%\Blender Foundation\Blender 5.2\blender.exe"
if exist "%FORM_BLENDER%" goto run
set "FORM_BLENDER=%LOCALAPPDATA%\FORM\blender-5.2.6-windows-x64\blender.exe"
if exist "%FORM_BLENDER%" goto run
call "%~dp0get-blender.cmd"
if errorlevel 1 goto fail
:run
for %%F in ("%FORM_BLENDER%") do set "PY=%%~dpF5.2\python\bin\python.exe"
if not exist "%FORM_BLENDER%" goto fail
if not exist "%PY%" goto fail
"%PY%" -EsB -u "%~dp0setup_ai.py" --accept
if errorlevel 1 goto fail
echo READY. Use FORM Studio in SketchUp or open form.cmd.
if not "%~1"=="--accept" pause
exit /b 0
:fail
echo Installation incomplete. Check the message above, then run Install-AI.cmd again.
if not "%~1"=="--accept" pause
exit /b 1
