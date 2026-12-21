# Run from the repository root with the verified release ZIP.
$ErrorActionPreference = 'Stop'
$zip = 'FORM-Windows-x64.zip'
if ((Get-FileHash $zip -Algorithm SHA256).Hash -ne (Get-Content .github/windows.sha256).Trim()) {
    throw 'Unexpected Studio archive'
}
$compiler = "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
& $compiler /nologo /target:winexe /platform:x64 /optimize+ /codepage:65001 /out:FORM-Setup.exe '/resource:FORM-Windows-x64.zip,FORM.zip' /r:System.IO.Compression.dll /r:System.IO.Compression.FileSystem.dll /r:System.Windows.Forms.dll /r:System.Drawing.dll "$PSScriptRoot\Setup.cs"
if ($LASTEXITCODE) { throw 'Windows executable build failed' }
Get-FileHash FORM-Setup.exe
