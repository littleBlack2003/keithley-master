# SPDX-FileCopyrightText: 2026 littleBlack2003
# SPDX-License-Identifier: Apache-2.0

$ErrorActionPreference = 'Stop'
$taskRoot = Split-Path $PSScriptRoot -Parent
$taskDirectory = Join-Path $taskRoot 'verification-installer/app'
$taskInstaller = Join-Path $taskRoot 'installer/output/KeithleyMaster-ExtractionTest.exe'
$taskInfo = [Diagnostics.ProcessStartInfo]::new($taskInstaller)
$taskInfo.UseShellExecute = $false
$taskInfo.CreateNoWindow = $true
# NSIS requires /D as the final argument, with no surrounding quotes.
$taskInfo.Arguments = '/S /D=' + $taskDirectory
$taskProcess = [Diagnostics.Process]::Start($taskInfo)
if (!$taskProcess.WaitForExit(60000) -or $taskProcess.ExitCode -ne 0) { throw 'Installer extraction test failed' }
$taskPublish = Join-Path $taskRoot 'publish'
foreach ($taskFile in Get-ChildItem -LiteralPath $taskPublish -Recurse -File) {
    $taskTarget = Join-Path $taskDirectory ([IO.Path]::GetRelativePath($taskPublish, $taskFile.FullName))
    if (!(Test-Path -LiteralPath $taskTarget) -or (Get-FileHash -LiteralPath $taskFile.FullName).Hash -ne (Get-FileHash -LiteralPath $taskTarget).Hash) { throw ('Extracted file mismatch: ' + $taskFile.Name) }
}
$taskApplication = [Diagnostics.ProcessStartInfo]::new((Join-Path $taskDirectory 'KeithleyMaster.exe'))
$taskApplication.UseShellExecute = $false
$taskApplication.CreateNoWindow = $true
$taskApplication.ArgumentList.Add('--workbench-test')
$taskApplication.ArgumentList.Add((Join-Path $taskRoot 'verification-installer/smoke'))
$taskApplication.Environment['PATH'] = Join-Path $env:SystemRoot 'System32'
$taskApplication.Environment['DOTNET_ROOT'] = Join-Path $taskRoot 'verification-installer/no-system-dotnet'
$taskApplication.Environment['DOTNET_MULTILEVEL_LOOKUP'] = '0'
$taskApplication.Environment.Remove('PYTHONHOME') | Out-Null
$taskApplication.Environment.Remove('PYTHONPATH') | Out-Null
$taskSmokeStarted = Get-Date
$taskSmoke = [Diagnostics.Process]::Start($taskApplication)
if (!$taskSmoke.WaitForExit(30000) -or $taskSmoke.ExitCode -ne 0) { throw 'Installed application smoke test failed or timed out' }
if ((Get-Item -LiteralPath (Join-Path $taskRoot 'verification-installer/smoke/result.txt')).LastWriteTime -lt $taskSmokeStarted) { throw 'Stale installed-app result file' }
$taskResult = Get-Content -LiteralPath (Join-Path $taskRoot 'verification-installer/smoke/result.txt') -Raw
if (!$taskResult.StartsWith('PASS:')) { throw $taskResult }
Set-Content -LiteralPath (Join-Path $taskRoot 'verification-installer/result.txt') -Value ('PASS: installer file extraction and checksums; ' + $taskResult)
Write-Output ('PASS: installer file extraction and checksums; ' + $taskResult)
