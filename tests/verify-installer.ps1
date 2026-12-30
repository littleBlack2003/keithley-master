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
    $taskTarget = Join-Path $taskDirectory ($taskFile.FullName.Substring($taskPublish.Length + 1))
    if (!(Test-Path -LiteralPath $taskTarget) -or (Get-FileHash -LiteralPath $taskFile.FullName).Hash -ne (Get-FileHash -LiteralPath $taskTarget).Hash) { throw ('Extracted file mismatch: ' + $taskFile.Name) }
}

# Run the same isolated diagnostics and --verify-workspace checks on the extracted files.
$taskWorkspace = Join-Path $taskRoot 'verification-installer/workspace'
& (Join-Path $PSScriptRoot 'verify-bundle.ps1') -PublishPath $taskDirectory -VerificationFolder $taskWorkspace
$taskResult = Get-Content -LiteralPath (Join-Path $taskWorkspace 'result.txt') -Raw
Set-Content -LiteralPath (Join-Path $taskRoot 'verification-installer/result.txt') -Value ('PASS: installer file extraction and checksums; ' + $taskResult)
Write-Output ('PASS: installer file extraction and checksums; ' + $taskResult)
