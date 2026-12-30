<!--
SPDX-FileCopyrightText: 2026 littleBlack2003
SPDX-License-Identifier: Apache-2.0
-->

# 开发与打包

## 架构

WPF 通过标准输入 / 输出的 JSON Lines 协议启动 `driver/keithley-driver.exe`。每条命令有唯一 `id`，数据和结束事件包含 `runId`，界面按任务过滤消息。

Python 的一个工作线程持有仪器会话，输入线程只接收命令和取消信号。2400 使用 PySerial / SCPI，其他型号使用 PyVISA 的 64 位 IVI 后端。2450 和 [2600 系列](KEITHLEY_2600.md) 使用各自的 TSP 指令，[B2900 系列](KEYSIGHT_B2900.md) 使用原生 SCPI。光伏计算独立于界面与仪器，源码位于 `KeithleyMaster/PhotovoltaicAnalysis.cs`。

- `driver/driver.py` 将型号注册表合并为 `CHANNELS`，通过 `ready.channels` 向“连接设置”提供型号和通道数量；`--diagnostics` 也输出该信息。加载驱动不打开仪器。`discover` 接收 `model`，默认保留 2450 USB 过滤；其他 VISA 机型只列出候选资源。
- `connect` 的 `channel` 是整数，缺省 `1`。在匹配厂商、准确型号及通道后创建独立会话；通道由连接决定，不接受扫描指令改写。`validate` 在不发送仪器命令的前提下检查扫描参数；`start` 和采集线程重复校验，防止绕过界面。界面要求 `ready.hardwareOnly` 为 `true`，旧版驱动不能混用。正式驱动仅接受真机连接，旧的模拟请求不会转为真机操作。
- 新增型号必须对照手册验证连续源出与吸收工作区、复位和关断状态、通道隔离、感测和限流回读、过量程与故障标志。不可仅凭 `*IDN?` 名称相似加入注册表。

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
python tests/verify-pv-exports.py verification-ci
```

CSV / 历史测试使用 `tests/fixtures`，无需本机实测文件。合成模型为 `Idevice = (Vdevice − 0.6) / 60`，可以用 `python tests/generate-fixtures.py` 重新生成。截图和示例均须标明数据来源。

驱动的设备替身只存在于 `tests/`，用于离线测试协议解析、限流、停止及输出关断，不随正式驱动打包。集成验证通过隔离的 PATH 和无效的系统 DOTNET_ROOT 检查内置运行时。`--verify-workspace <目录>` 只加载驱动型号表，检查第二通道选择和未连接时禁止扫描，再用内置 CSV 样例核对曲线、重算、来源标记、导入和导出，不搜索、连接或操作仪器。

### 只读数据查看

```powershell
./publish/KeithleyMaster.exe --review-csv tests/fixtures/pv-normal.csv tests/fixtures/pv-reversed.csv
```

`--pv-config examples/pv-2400.json` 仅将配置填入界面，不会自动连接或扫描。双通道示例见 `examples/pv-2602B.json` 和 `examples/pv-B2902B.json`，`channel` 位于配置顶层。示例里的端口、范围和限流均需按实际设备修改。

`tests/measure-photovoltaic.py --config <配置> --output <目录>` 会操作真实仪器并开启输出。只可在操作者确认接线、量程与样品条件后手动运行，不加入 CI。源码内的其他 `--real-*`、`--pv-measure-test` 和连接诊断入口同样是操作真实硬件的维护工具，切勿用于离线验证。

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

主安装包运行时打开 NI 原厂安装器，由使用者完成许可确认；脚本不会替换 NI 许可。`verify-installer.ps1` 只在工作区解压测试包并执行离线验证，不安装 NI 或修改系统注册表。主软件卸载不会移除共享 NI-VISA 组件。

## 发布

提交前执行测试，检查 `git diff --cached` 和待发布文件清单。不得提交 `verification*`、本地配置、真实 CSV / 通信日志或厂商介质。更新版本时同步 `KeithleyMaster.csproj`、`installer/setup.nsi`、README 和 CHANGELOG。公开二进制应由干净源码构建，并保留 `LICENSE`、`NOTICE`、`THIRD_PARTY_NOTICES.md` 和 `licenses`。许可历史及署名保留规则见 [LICENSING.md](LICENSING.md)。

使用 `.github/workflows/release.yml` 手动发布：先创建带发布说明的草稿，目标设为通过 Windows CI 的完整提交 SHA，再输入标签、目标提交和成功 CI 的运行 ID。工作流从该 CI 直接取得原始绿色包，核验产物摘要、版本、运行库和署名文件，上传 ZIP 与 `SHA256SUMS.txt`，检查上传摘要后发布。不会重新编译二进制或加入第三方系统驱动介质。

- 正式版使用 `vX.Y.Z`，草稿不勾选 **Pre-release**，发布后设为 **Latest**。
- 预览版使用 `vX.Y.Z-preview`，草稿必须勾选 **Pre-release**，发布时显式指定 `--latest=false`，保留现有稳定版。两类标签的数字部分均须与项目版本一致。
