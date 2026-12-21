@echo off
setlocal
set "BASE=%LOCALAPPDATA%\FORM"
set "NAME=blender-5.2.6-windows-x64"
if exist "%BASE%\%NAME%\blender.exe" exit /b 0
if exist "%BASE%\%NAME%" exit /b 1
set "WORK=%BASE%\setup-%RANDOM%-%RANDOM%"
mkdir "%WORK%" || exit /b 1
set "ARCHIVE=%WORK%\blender.zip"
curl.exe -fL --proto "=https" --proto-redir "=https" --retry 2 --max-time 1200 -o "%ARCHIVE%" "https://download.blender.org/release/Blender5.2/%NAME%.zip" || exit /b 1
powershell.exe -NoProfile -NonInteractive -Command "$ErrorActionPreference='Stop'; $stream=[System.IO.File]::OpenRead($env:ARCHIVE); try { $hash=[System.BitConverter]::ToString([System.Security.Cryptography.SHA256]::Create().ComputeHash($stream)).Replace('-','') } finally { $stream.Dispose() }; if ($hash -ne '005457c5228eb777adadc3587a8d8eef864cac730b92001f6cffd1918c1f033e') {throw 'Blender checksum mismatch'}" || exit /b 1
tar.exe -xf "%ARCHIVE%" -C "%WORK%" || exit /b 1
if not exist "%WORK%\%NAME%\blender.exe" exit /b 1
if exist "%BASE%\%NAME%" exit /b 1
move "%WORK%\%NAME%" "%BASE%\" >nul || exit /b 1
del "%ARCHIVE%"
rmdir "%WORK%"
exit /b 0
