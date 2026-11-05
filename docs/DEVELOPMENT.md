<!--
SPDX-FileCopyrightText: 2026 littleBlack2003
SPDX-License-Identifier: Apache-2.0
-->

# 开发与打包

## 架构

WPF 通过标准输入 / 输出的 JSON Lines 协议启动 `driver/keithley-driver.exe`。每条命令有唯一 `id`，数据和结束事件包含 `runId`，界面按任务过滤消息。

Python 的一个工作线程持有仪器会话，输入线程只接收命令和取消信号。2400 使用 PySerial / SCPI，2450 使用 PyVISA 的 64 位 IVI 后端 / TSP。光伏计算独立于界面与仪器，源码位于 `KeithleyMaster/PhotovoltaicAnalysis.cs`。

## 构建

需要 Windows x64、PowerShell 7、.NET 10 SDK、Python 3.12 x64。

```powershell
pwsh -File ./build.ps1
```

脚本在 `.build-venv` 安装 `driver/build-requirements.txt` 中的固定版本，使用 PyInstaller 生成驱动，再发布自带 .NET 的 WPF 程序。构建结果位于 `publish`，缓存和生成文件均被 Git 忽略。不要在运行中的发布目录上构建。

仅修改 C# / XAML 时，在已打包驱动的前提下可执行：

```powershell
dotnet publish KeithleyMaster/KeithleyMaster.csproj -c Release -r win-x64 --self-contained true -o publish
```

此命令不会重新打包 Python 或复制文档 / 许可证；最终分发请完整运行 `build.ps1`，并保留 LICENSE、NOTICE 和第三方许可。

## 无硬件测试

```powershell
python -m pip install -r driver/requirements.txt
python -m unittest discover -s tests -v
dotnet run --project tests/PhotovoltaicChecks
dotnet run --project tests/WorkbenchChecks
pwsh -File tests/verify-bundle.ps1 -VerificationFolder verification-ci
```

CSV / 历史测试使用 `tests/fixtures`，无需本机实测文件。合成模型为 `Idevice = (Vdevice − 0.6) / 60`，可以用 `python tests/generate-fixtures.py` 重新生成。截图和示例均须标明数据来源。

集成验证通过隔离的 PATH 和无效的系统 DOTNET_ROOT 检查内置运行时，覆盖两个型号、正反接、限流路径、停止、曲线、重算、导入和导出。`tests/verify-pv-exports.py` 对生成的 CSV 独立验证功率符号与单位。

### 只读数据查看

```powershell
./publish/KeithleyMaster.exe --review-csv tests/fixtures/pv-normal.csv tests/fixtures/pv-reversed.csv
```

`--pv-config examples/pv-2400.json` 仅将配置填入界面，不会自动连接或扫描。示例里的端口、范围和限流均需按实际设备修改。

`tests/measure-photovoltaic.py --config <配置> --output <目录>` 会操作真实仪器并开启输出。只可在操作者确认接线、量程与样品条件后手动运行，不加入 CI。源码内的其他 `--real-*`、`--pv-measure-test` 和连接诊断入口同样是维护工具，不是普通模拟测试入口。

### 本地目录

- `KEITHLEY_MASTER_DATA_DIR`：覆盖任务备份目录。
- `KEITHLEY_MASTER_LOG_DIR`：覆盖通信日志目录。
- 使用测试入口时，任务历史保存在相应验证目录下。

## 绿色包

```powershell
python tests/build-portable.py
```

生成 `KeithleyMaster-Windows-x64.zip` 并逐项核对 SHA256。此包包含应用运行依赖，不含系统 VISA 或 USB 转串口驱动。

## 可选：NI-VISA 离线安装包

第三方介质不提交至仓库，也不加入公开 CI 产物。先从原厂获取所需工具、核对组件和目标系统许可，再在本机执行：

1. 安装 NI Package Manager 及 Deployment Support。
2. `python installer/prepare-runtime.py`：从脚本指定的 NI 官方源获取 Runtime 2026 Q3 依赖与 EULA，核对源提供的 SHA256。
3. `pwsh -File installer/export-ni-runtime.ps1`：导出自包含介质至 `installer/ni-runtime-offline`。
4. 安装 [NSIS](https://nsis.sourceforge.io/)，完成应用构建，然后执行：

```powershell
pwsh -File installer/build-installer.ps1 -CompilerPath 'C:\Program Files (x86)\NSIS\makensis.exe'
pwsh -File tests/verify-installer.ps1
```

主安装包运行时打开 NI 原厂安装器，由使用者完成许可确认；脚本不会替换 NI 许可。`verify-installer.ps1` 只在工作区解压测试包并执行模拟测试，不安装 NI 或修改系统注册表。主软件卸载不会移除共享 NI-VISA 组件。

## 发布

提交前执行测试，检查 `git diff --cached` 和待发布文件清单。不得提交 `verification*`、本地配置、真实 CSV / 通信日志或厂商介质。更新版本时同步 `KeithleyMaster.csproj`、`installer/setup.nsi`、README 和 CHANGELOG。公开二进制应由干净源码构建，并保留 `LICENSE`、`NOTICE`、`THIRD_PARTY_NOTICES.md` 和 `licenses`。许可历史及署名保留规则见 [LICENSING.md](LICENSING.md)。

正式 Release 使用 `.github/workflows/release.yml` 手动发布：先创建带发布说明的草稿，目标设为通过 Windows CI 的完整提交 SHA，再输入标签、目标提交和成功 CI 的运行 ID。工作流从该 CI 直接取得原始绿色包，核验产物摘要、版本、运行库和署名文件，上传 ZIP 与 SHA256SUMS.txt，检查上传摘要后发布为 Latest。不会重新编译二进制或加入第三方系统驱动介质。
