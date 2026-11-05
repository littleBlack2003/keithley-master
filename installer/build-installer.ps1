# SPDX-FileCopyrightText: 2026 littleBlack2003
# SPDX-License-Identifier: Apache-2.0

param([string]$CompilerPath)
$ErrorActionPreference = 'Stop'
$taskCompiler = $CompilerPath
if (!$taskCompiler) { $taskCompiler = (Get-Command makensis.exe -ErrorAction SilentlyContinue).Source }
if (!$taskCompiler -and ${env:ProgramFiles(x86)}) {
    $taskStandardCompiler = Join-Path ${env:ProgramFiles(x86)} 'NSIS/makensis.exe'
    if (Test-Path -LiteralPath $taskStandardCompiler) { $taskCompiler = $taskStandardCompiler }
}
if (!$taskCompiler) { $taskCompiler = Join-Path $env:LOCALAPPDATA 'electron-builder/Cache/nsis/nsis-3.0.4.1/makensis.exe' }
if (!(Test-Path -LiteralPath $taskCompiler)) {
    $taskCompiler = Join-Path ([Environment]::GetFolderPath('UserProfile')) 'AppData/Local/electron-builder/Cache/nsis/nsis-3.0.4.1/makensis.exe'
}
if (!(Test-Path -LiteralPath $taskCompiler)) { throw 'NSIS compiler was not found. Install NSIS and update the compiler path.' }
$taskPublish = Join-Path (Split-Path $PSScriptRoot -Parent) 'publish'
$taskFiles = Get-ChildItem -LiteralPath $taskPublish -Recurse -File
$taskLines = @('; Delete only files supplied by this installer; preserve user-created files.')
foreach ($taskFile in $taskFiles) {
    $taskRelative = [IO.Path]::GetRelativePath($taskPublish, $taskFile.FullName)
    $taskLines += 'Delete "$INSTDIR\' + $taskRelative + '"'
}
foreach ($taskDirectory in (Get-ChildItem -LiteralPath $taskPublish -Recurse -Directory | Sort-Object { $_.FullName.Length } -Descending)) {
    $taskLines += 'RMDir "$INSTDIR\' + [IO.Path]::GetRelativePath($taskPublish, $taskDirectory.FullName) + '"'
}
Set-Content -LiteralPath (Join-Path $PSScriptRoot 'uninstall-files.nsh') -Value $taskLines -Encoding utf8
New-Item -ItemType Directory -Path (Join-Path $PSScriptRoot 'output') -Force | Out-Null
Push-Location $PSScriptRoot
try {
    & $taskCompiler /INPUTCHARSET UTF8 setup.nsi
    if ($LASTEXITCODE -ne 0) { throw 'Installer compilation failed' }
    & $taskCompiler /INPUTCHARSET UTF8 /DVERIFY_BUILD setup.nsi
    if ($LASTEXITCODE -ne 0) { throw 'Extraction-test installer compilation failed' }
}
finally { Pop-Location }
