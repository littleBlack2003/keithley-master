# SPDX-FileCopyrightText: 2026 littleBlack2003
# SPDX-License-Identifier: Apache-2.0

param([string]$PublishPath, [string]$VerificationFolder)
$ErrorActionPreference = 'Stop'
$taskRoot = Split-Path $PSScriptRoot -Parent
$taskPublish = if ($PublishPath) { (Resolve-Path -LiteralPath $PublishPath).Path } else { Join-Path $taskRoot 'publish' }
$taskVerification = if ($VerificationFolder) { [IO.Path]::GetFullPath($VerificationFolder) } else { Join-Path $taskRoot 'verification-bundled' }
New-Item -ItemType Directory -Path $taskVerification -Force | Out-Null

# Child process environment only: neither system Python nor installed .NET is used.
$taskInfo = [Diagnostics.ProcessStartInfo]::new((Join-Path $taskPublish 'KeithleyMaster.exe'))
$taskInfo.UseShellExecute = $false
$taskInfo.CreateNoWindow = $true
$taskInfo.WorkingDirectory = $taskRoot
$taskInfo.ArgumentList.Add('--smoke-test')
$taskInfo.ArgumentList.Add($taskVerification)
$taskInfo.Environment['PATH'] = Join-Path $env:SystemRoot 'System32'
$taskInfo.Environment['DOTNET_ROOT'] = Join-Path $taskVerification 'no-system-dotnet'
$taskInfo.Environment['DOTNET_MULTILEVEL_LOOKUP'] = '0'
$taskInfo.Environment.Remove('PYTHONHOME') | Out-Null
$taskInfo.Environment.Remove('PYTHONPATH') | Out-Null
$taskStarted = Get-Date
$taskProcess = [Diagnostics.Process]::Start($taskInfo)
if (!$taskProcess.WaitForExit(30000) -or $taskProcess.ExitCode -ne 0) { throw 'Bundled application test failed or timed out' }
if ((Get-Item -LiteralPath (Join-Path $taskVerification 'result.txt')).LastWriteTime -lt $taskStarted) { throw 'Stale application result file' }
$taskResult = Get-Content -LiteralPath (Join-Path $taskVerification 'result.txt') -Raw
if (!$taskResult.StartsWith('PASS:')) { throw $taskResult }
Write-Output $taskResult

# Exercise both photovoltaic profiles with the same isolated environment.
foreach ($taskCase in @('2400', '2450', '2400-reversed', '2450-reversed')) {
    $taskModel = $taskCase.Substring(0, 4)
    $taskPvFolder = Join-Path $taskVerification ('pv-' + $taskCase)
    $taskPvInfo = [Diagnostics.ProcessStartInfo]::new((Join-Path $taskPublish 'KeithleyMaster.exe'))
    $taskPvInfo.UseShellExecute = $false
    $taskPvInfo.CreateNoWindow = $true
    $taskPvInfo.ArgumentList.Add('--smoke-pv-' + $taskModel)
    $taskPvInfo.ArgumentList.Add($taskPvFolder)
    if ($taskCase.EndsWith('-reversed')) { $taskPvInfo.ArgumentList.Add('--reversed') }
    $taskPvInfo.Environment['PATH'] = Join-Path $env:SystemRoot 'System32'
    $taskPvInfo.Environment['DOTNET_ROOT'] = Join-Path $taskVerification 'no-system-dotnet'
    $taskPvInfo.Environment['DOTNET_MULTILEVEL_LOOKUP'] = '0'
    $taskPvInfo.Environment.Remove('PYTHONHOME') | Out-Null
    $taskPvInfo.Environment.Remove('PYTHONPATH') | Out-Null
    $taskPvStarted = Get-Date
    $taskPvProcess = [Diagnostics.Process]::Start($taskPvInfo)
    if (!$taskPvProcess.WaitForExit(30000) -or $taskPvProcess.ExitCode -ne 0) { throw ('Bundled PV test failed: ' + $taskModel) }
    $taskPvResultPath = Join-Path $taskPvFolder 'result.txt'
    if ((Get-Item -LiteralPath $taskPvResultPath).LastWriteTime -lt $taskPvStarted) { throw 'Stale PV result file' }
    $taskPvResult = Get-Content -LiteralPath $taskPvResultPath -Raw
    if (!$taskPvResult.StartsWith('PASS:')) { throw $taskPvResult }
    Write-Output $taskPvResult
}

$taskHistory = Join-Path $taskVerification 'workbench/session-history'
New-Item -ItemType Directory -Path $taskHistory -Force | Out-Null
Copy-Item -LiteralPath (Join-Path $taskRoot 'tests/fixtures/pv-normal.csv') -Destination (Join-Path $taskHistory 'prior-session.csv') -Force
$taskWorkbenchInfo = [Diagnostics.ProcessStartInfo]::new((Join-Path $taskPublish 'KeithleyMaster.exe'))
$taskWorkbenchInfo.UseShellExecute = $false
$taskWorkbenchInfo.CreateNoWindow = $true
$taskWorkbenchInfo.ArgumentList.Add('--workbench-test')
$taskWorkbenchInfo.ArgumentList.Add((Join-Path $taskVerification 'workbench'))
$taskWorkbenchInfo.Environment['PATH'] = Join-Path $env:SystemRoot 'System32'
$taskWorkbenchInfo.Environment['DOTNET_ROOT'] = Join-Path $taskVerification 'no-system-dotnet'
$taskWorkbenchInfo.Environment['DOTNET_MULTILEVEL_LOOKUP'] = '0'
$taskWorkbenchInfo.Environment['KEITHLEY_MASTER_DATA_DIR'] = $taskHistory
$taskWorkbenchInfo.Environment.Remove('PYTHONHOME') | Out-Null
$taskWorkbenchInfo.Environment.Remove('PYTHONPATH') | Out-Null
$taskWorkbenchStarted = Get-Date
$taskWorkbenchProcess = [Diagnostics.Process]::Start($taskWorkbenchInfo)
if (!$taskWorkbenchProcess.WaitForExit(40000) -or $taskWorkbenchProcess.ExitCode -ne 0) { throw 'Workbench smoke test failed or timed out' }
$taskWorkbenchResultPath = Join-Path $taskVerification 'workbench/result.txt'
if ((Get-Item -LiteralPath $taskWorkbenchResultPath).LastWriteTime -lt $taskWorkbenchStarted) { throw 'Stale workbench result' }
$taskWorkbenchResult = Get-Content -LiteralPath $taskWorkbenchResultPath -Raw
if (!$taskWorkbenchResult.StartsWith('PASS:')) { throw $taskWorkbenchResult }
Write-Output $taskWorkbenchResult

$taskDriverInfo = [Diagnostics.ProcessStartInfo]::new((Join-Path $taskPublish 'driver/keithley-driver.exe'))
$taskDriverInfo.UseShellExecute = $false
$taskDriverInfo.CreateNoWindow = $true
$taskDriverInfo.RedirectStandardOutput = $true
$taskDriverInfo.ArgumentList.Add('--diagnostics')
$taskDriverInfo.Environment['PATH'] = Join-Path $env:SystemRoot 'System32'
$taskDriverInfo.Environment.Remove('PYTHONHOME') | Out-Null
$taskDriverInfo.Environment.Remove('PYTHONPATH') | Out-Null
$taskDriverProcess = [Diagnostics.Process]::Start($taskDriverInfo)
$taskDiagnostics = $taskDriverProcess.StandardOutput.ReadToEnd()
if (!$taskDriverProcess.WaitForExit(10000)) { throw 'Driver diagnostics timed out' }
$taskDetails = $taskDiagnostics | ConvertFrom-Json
if (!$taskDetails.frozen -or $taskDetails.pyvisaVersion -ne '1.16.2' -or $taskDetails.pyserialVersion -ne '3.5' -or $taskDetails.models -notcontains '2400' -or $taskDriverProcess.ExitCode -ne 0) { throw 'Bundled driver dependencies verification failed' }
Set-Content -LiteralPath (Join-Path $taskVerification 'dependencies.json') -Value $taskDiagnostics -Encoding utf8
Write-Output ('Bundled dependencies: ' + $taskDiagnostics.Trim())

Get-ChildItem -LiteralPath $taskPublish -File -Recurse | ForEach-Object {
    [pscustomobject]@{ File = [IO.Path]::GetRelativePath($taskPublish, $_.FullName); SHA256 = (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash }
} | Export-Csv -LiteralPath (Join-Path $taskVerification 'manifest.csv') -NoTypeInformation -Encoding utf8
