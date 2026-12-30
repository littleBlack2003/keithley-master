# SPDX-FileCopyrightText: 2026 littleBlack2003
# SPDX-License-Identifier: Apache-2.0

param([string]$PublishPath, [string]$VerificationFolder)
$ErrorActionPreference = 'Stop'
$isPS7 = $PSVersionTable.PSVersion.Major -ge 7
if (!$isPS7) { Add-Type -AssemblyName System.IO.Compression.FileSystem }
$taskRoot = Split-Path $PSScriptRoot -Parent
$taskPublish = if ($PublishPath) { (Resolve-Path -LiteralPath $PublishPath).Path } else { Join-Path $taskRoot 'publish' }
$taskVerification = if ($VerificationFolder) { [IO.Path]::GetFullPath($VerificationFolder) } else { Join-Path $taskRoot 'verification-bundled' }
New-Item -ItemType Directory -Path $taskVerification -Force | Out-Null

# Neither process should find system runtimes, source-tree fixtures or user history.
function New-VerificationProcessInfo([string]$taskExecutable) {
    $taskInfo = [Diagnostics.ProcessStartInfo]::new((Join-Path $taskPublish $taskExecutable))
    $taskInfo.UseShellExecute = $false
    $taskInfo.CreateNoWindow = $true
    $taskInfo.WorkingDirectory = $taskVerification
    $taskInfo.EnvironmentVariables['PATH'] = Join-Path $env:SystemRoot 'System32'
    $taskInfo.EnvironmentVariables['DOTNET_ROOT'] = Join-Path $taskVerification 'no-system-dotnet'
    $taskInfo.EnvironmentVariables['DOTNET_MULTILEVEL_LOOKUP'] = '0'
    $taskInfo.EnvironmentVariables['KEITHLEY_MASTER_DATA_DIR'] = Join-Path $taskVerification 'session-history'
    $taskInfo.EnvironmentVariables['KEITHLEY_MASTER_LOG_DIR'] = Join-Path $taskVerification 'device-logs'
    $taskInfo.EnvironmentVariables.Remove('PYTHONHOME')
    $taskInfo.EnvironmentVariables.Remove('PYTHONPATH')
    return $taskInfo
}

# Check the packaged catalog without enumerating ports or VISA resources.
$taskDriverInfo = New-VerificationProcessInfo 'driver/keithley-driver.exe'
$taskDriverInfo.RedirectStandardOutput = $true
$taskDriverInfo.Arguments = '--diagnostics'
$taskDriverProcess = [Diagnostics.Process]::Start($taskDriverInfo)
$taskOutput = $taskDriverProcess.StandardOutput.ReadToEndAsync()
if (!$taskDriverProcess.WaitForExit(10000)) {
    $taskDriverProcess.Kill()
    throw 'Driver diagnostics timed out'
}
if ($taskDriverProcess.ExitCode -ne 0) { throw 'Bundled driver diagnostics failed' }
$taskDiagnostics = $taskOutput.GetAwaiter().GetResult()
$taskDetails = $taskDiagnostics | ConvertFrom-Json
if (![object]::Equals($taskDetails.hardwareOnly, $true)) { throw 'Bundled driver must report hardwareOnly: true' }
if (!$taskDetails.frozen -or $taskDetails.pythonVersion -notlike '3.12.*' -or
    $taskDetails.pyvisaVersion -ne '1.16.2' -or $taskDetails.pyserialVersion -ne '3.5') {
    throw 'Bundled driver dependencies verification failed'
}
$taskExpectedChannels = @{
    '2400' = 1; '2450' = 1
    '2601' = 1; '2602' = 2; '2611' = 1; '2612' = 2; '2635' = 1; '2636' = 2
    '2601A' = 1; '2602A' = 2; '2611A' = 1; '2612A' = 2; '2635A' = 1; '2636A' = 2
    '2601B' = 1; '2602B' = 2; '2611B' = 1; '2612B' = 2; '2635B' = 1; '2636B' = 2
    '2604B' = 2; '2614B' = 2; '2634B' = 2
    'B2901A' = 1; 'B2902A' = 2; 'B2911A' = 1; 'B2912A' = 2
    'B2901B' = 1; 'B2902B' = 2; 'B2911B' = 1; 'B2912B' = 2; 'B2901BL' = 1; 'B2910BL' = 1
    'B2901C' = 1; 'B2902C' = 2; 'B2911C' = 1; 'B2912C' = 2; 'B2901CL' = 1; 'B2910CL' = 1
}
if (@($taskDetails.channels.PSObject.Properties).Count -ne $taskExpectedChannels.Count) { throw 'Expected 39 bundled driver models' }
foreach ($taskModel in $taskExpectedChannels.Keys) {
    if ($taskDetails.channels.$taskModel -ne $taskExpectedChannels[$taskModel]) {
        throw "Missing model or incorrect channel count: $taskModel"
    }
}
[IO.File]::WriteAllText((Join-Path $taskVerification 'dependencies.json'), $taskDiagnostics, [Text.UTF8Encoding]::new($false))
Write-Output ('Bundled dependencies: ' + $taskDiagnostics.Trim())

# WPF imports the synthetic CSVs from the bundle's tests/fixtures directory.
$taskApplication = New-VerificationProcessInfo 'KeithleyMaster.exe'
$taskApplication.Arguments = '--verify-workspace "' + $taskVerification.TrimEnd('\') + '"'
$taskStarted = Get-Date
$taskProcess = [Diagnostics.Process]::Start($taskApplication)
if (!$taskProcess.WaitForExit(40000)) {
    if ($isPS7) { $taskProcess.Kill($true) } else { $taskProcess.Kill() }
    throw 'Offline workspace verification timed out'
}
$taskResultPath = Join-Path $taskVerification 'result.txt'
if ((Get-Item -LiteralPath $taskResultPath).LastWriteTime -lt $taskStarted) { throw 'Stale workspace result' }
$taskResult = Get-Content -LiteralPath $taskResultPath -Raw -Encoding UTF8
if ($taskProcess.ExitCode -ne 0 -or $taskResult -cnotlike 'PASS:*') { throw "Offline workspace verification failed: $taskResult" }
$taskSessionPath = Join-Path $taskVerification 'session.zip'
if ((Get-Item -LiteralPath $taskSessionPath).LastWriteTime -lt $taskStarted) { throw 'Stale workspace export' }
$taskSession = [IO.Compression.ZipFile]::OpenRead($taskSessionPath)
try {
    foreach ($taskEntry in @('Results.csv', '001_PV.csv', '002_PV.csv')) {
        if ($taskSession.GetEntry($taskEntry).Length -le 0) { throw "Missing or empty session entry: $taskEntry" }
    }
} finally { $taskSession.Dispose() }
if (Get-ChildItem -LiteralPath (Join-Path $taskVerification 'device-logs') -File -ErrorAction SilentlyContinue | Where-Object LastWriteTime -ge $taskStarted) {
    throw 'Unexpected device communication log during offline verification'
}
Write-Output $taskResult

$taskPrefixLength = $taskPublish.TrimEnd('\').Length + 1
Get-ChildItem -LiteralPath $taskPublish -File -Recurse | ForEach-Object {
    [pscustomobject]@{ File = $_.FullName.Substring($taskPrefixLength); SHA256 = (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash }
} | Export-Csv -LiteralPath (Join-Path $taskVerification 'manifest.csv') -NoTypeInformation -Encoding utf8
