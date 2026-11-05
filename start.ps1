# SPDX-FileCopyrightText: 2026 littleBlack2003
# SPDX-License-Identifier: Apache-2.0

$ErrorActionPreference = 'Stop'
$taskExe = Join-Path $PSScriptRoot 'publish/KeithleyMaster.exe'
if (!(Test-Path -LiteralPath $taskExe)) { & (Join-Path $PSScriptRoot 'build.ps1') }
Start-Process -FilePath $taskExe -WorkingDirectory $PSScriptRoot -WindowStyle Hidden
