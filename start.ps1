$ErrorActionPreference = 'Stop'
$taskExe = Join-Path $PSScriptRoot 'publish/KeithleyMaster.exe'
if (!(Test-Path -LiteralPath $taskExe)) { & (Join-Path $PSScriptRoot 'build.ps1') }
Start-Process -FilePath $taskExe -WorkingDirectory $PSScriptRoot -WindowStyle Hidden
