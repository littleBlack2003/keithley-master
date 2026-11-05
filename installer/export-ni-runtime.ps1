# SPDX-FileCopyrightText: 2026 littleBlack2003
# SPDX-License-Identifier: Apache-2.0

$ErrorActionPreference = 'Stop'
$taskNi = 'C:\Program Files\National Instruments\NI Package Manager'
$env:PATH = $taskNi + ';' + $env:PATH
[Reflection.Assembly]::LoadFrom((Join-Path $taskNi 'NationalInstruments.PackageManagement.Core.dll')) | Out-Null
[Reflection.Assembly]::LoadFrom((Join-Path $taskNi 'NationalInstruments.PackageManagement.Deployment.dll')) | Out-Null
$taskManager = [NationalInstruments.PackageManagement.Core.PackageManager]::new([Globalization.CultureInfo]::GetCultureInfo('zh-CN'))
$taskManager.InitializeSession('KeithleyMasterInstallerBuilder', '1.0', $null)
$taskOptions = [NationalInstruments.PackageManagement.Deployment.PackageDeploymentOptions]::new($false, $null, $null)
$taskOptions.PackageManagerPackagesOutputType = [NationalInstruments.PackageManagement.Deployment.SourceOutputType]::SelfContained
$taskOptions.DownloadCacheDirectory = Join-Path $PSScriptRoot 'runtime-packages'
$taskRootPackage = Get-ChildItem (Join-Path $PSScriptRoot 'runtime-packages') -Filter 'ni-visa-runtime_*.nipkg' | Select-Object -First 1
$taskSource = [NationalInstruments.PackageManagement.Deployment.InlinePackageSource]::new($taskRootPackage.FullName, $taskManager)
$taskProduct = [NationalInstruments.PackageManagement.Deployment.SelfContainedProduct]::new('NI-VISA Runtime (USB 2450)', 'NI-VISA 2026 Q3 runtime and USB support', '2026 Q3', $taskSource)
$taskProduct.Preselect = $true
$taskProduct.CheckBoxDisabled = $true
foreach ($taskPackage in Get-ChildItem (Join-Path $PSScriptRoot 'runtime-packages') -Filter '*.nipkg') {
    if ($taskPackage.FullName -eq $taskRootPackage.FullName) { continue }
    $taskProduct.AddSource([NationalInstruments.PackageManagement.Deployment.InlinePackageSource]::new($taskPackage.FullName, $taskManager))
}
$taskDeployment = [NationalInstruments.PackageManagement.Deployment.PackageDeployment]::new('Keithley Master USB support', 'Offline NI-VISA Runtime and USB support', $taskProduct, $taskManager, $taskOptions)
try {
    $taskExport = $taskDeployment.Export((Join-Path $PSScriptRoot 'ni-runtime-offline'), $null, [Threading.CancellationToken]::None)
    $taskExport.GetAwaiter().GetResult()
    Write-Output 'PASS: self-contained NI runtime installer exported.'
}
finally { $taskDeployment.Dispose() }
