# SPDX-FileCopyrightText: 2026 littleBlack2003
# SPDX-License-Identifier: Apache-2.0

param([switch]$NoRestore)
$ErrorActionPreference = 'Stop'
$env:MSBuildEnableWorkloadResolver = 'false'
$env:DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE = 'true'
$taskBuildStage = Join-Path $PSScriptRoot ('.packaging-build/' + [Guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $taskBuildStage -Force | Out-Null
$env:PYINSTALLER_CONFIG_DIR = Join-Path $taskBuildStage 'cache'
$env:PIP_CACHE_DIR = Join-Path $PSScriptRoot '.pip-cache'
$env:PIP_DISABLE_PIP_VERSION_CHECK = '1'
$env:DOTNET_CLI_HOME = Join-Path $PSScriptRoot '.dotnet-home'
$env:DOTNET_CLI_TELEMETRY_OPTOUT = '1'
$env:DOTNET_GENERATE_ASPNET_CERTIFICATE = 'false'
$env:TMPDIR = Join-Path $taskBuildStage 'temp'
New-Item -ItemType Directory -Path $env:TMPDIR -Force | Out-Null
$taskPython = Join-Path $PSScriptRoot '.build-venv/Scripts/python.exe'
if (!(Test-Path -LiteralPath $taskPython)) {
    python -m venv (Join-Path $PSScriptRoot '.build-venv')
    if ($LASTEXITCODE -ne 0) { throw 'Cannot create packaging environment' }
}
& $taskPython -m pip install -r (Join-Path $PSScriptRoot 'driver/build-requirements.txt')
if ($LASTEXITCODE -ne 0) { throw 'Cannot install packaging dependencies' }
& $taskPython -m PyInstaller --noconfirm --clean --onedir --console --name keithley-driver --collect-all pyvisa --hidden-import serial.tools.list_ports --copy-metadata pyvisa --copy-metadata pyserial --copy-metadata typing_extensions --distpath (Join-Path $taskBuildStage 'dist') --workpath (Join-Path $taskBuildStage 'work') --specpath $taskBuildStage (Join-Path $PSScriptRoot 'driver/driver.py')
if ($LASTEXITCODE -ne 0) { throw 'Driver packaging failed' }
$taskDriverDestination = Join-Path $PSScriptRoot '.packaged-driver/keithley-driver'
New-Item -ItemType Directory -Path $taskDriverDestination -Force | Out-Null
Copy-Item -Path (Join-Path $taskBuildStage 'dist/keithley-driver/*') -Destination $taskDriverDestination -Recurse -Force
$taskRestoreArguments = @()
if ($NoRestore) { $taskRestoreArguments = @('--no-restore') }
dotnet publish (Join-Path $PSScriptRoot 'KeithleyMaster/KeithleyMaster.csproj') -c Release -r win-x64 --self-contained true -o (Join-Path $PSScriptRoot 'publish') @taskRestoreArguments
if ($LASTEXITCODE -ne 0) { throw 'Build failed' }
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'README.md') -Destination (Join-Path $PSScriptRoot 'publish/README.md') -Force
foreach ($taskDocument in @('LICENSE', 'NOTICE', 'THIRD_PARTY_NOTICES.md', 'CONTRIBUTING.md', 'CHANGELOG.md')) {
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot $taskDocument) -Destination (Join-Path $PSScriptRoot ('publish/' + $taskDocument)) -Force
}
foreach ($taskDocumentDirectory in @('docs', 'examples', 'tests/fixtures')) {
    $taskDocumentTarget = Join-Path $PSScriptRoot ('publish/' + $taskDocumentDirectory)
    New-Item -ItemType Directory -Path $taskDocumentTarget -Force | Out-Null
    Copy-Item -Path (Join-Path $PSScriptRoot ($taskDocumentDirectory + '/*')) -Destination $taskDocumentTarget -Recurse -Force
}
$taskLicenses = Join-Path $PSScriptRoot 'publish/licenses'
New-Item -ItemType Directory -Path $taskLicenses -Force | Out-Null
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'licenses/MIT-1.4.1.txt') -Destination $taskLicenses -Force
& $taskPython (Join-Path $PSScriptRoot 'driver/collect-licenses.py') $taskLicenses
if ($LASTEXITCODE -ne 0) { throw 'Cannot collect bundled dependency licenses' }
$taskPythonLicense = & $taskPython -c "import sys,pathlib; print(pathlib.Path(sys.base_prefix)/'LICENSE.txt')"
Copy-Item -LiteralPath $taskPythonLicense -Destination (Join-Path $taskLicenses 'Python-LICENSE.txt') -Force
$taskDotnetDirectory = Split-Path (Get-Command dotnet).Source -Parent
foreach ($taskNotice in @('LICENSE.txt', 'ThirdPartyNotices.txt')) {
    $taskNoticePath = Join-Path $taskDotnetDirectory $taskNotice
    if (Test-Path -LiteralPath $taskNoticePath) { Copy-Item -LiteralPath $taskNoticePath -Destination (Join-Path $taskLicenses ('dotnet-' + $taskNotice)) -Force }
}
$taskLegacyScript = Join-Path $PSScriptRoot 'publish/driver/driver.py'
if (Test-Path -LiteralPath $taskLegacyScript) { Remove-Item -LiteralPath $taskLegacyScript }
