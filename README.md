<!--
SPDX-FileCopyrightText: 2026 littleBlack2003
SPDX-License-Identifier: Apache-2.0
-->

# Keithley Master

**面向 Keithley 2400 / 2450、2600 系列和 Keysight B2900 系列的 I–V 扫描与光伏分析工作台。**

Windows 桌面应用，采用 C# WPF 界面和 Python 仪器驱动。支持串口、USB/VISA、实时曲线、正反接器件、停止测量和 CSV 数据管理。

An open-source Windows I–V and photovoltaic workbench for Keithley and Keysight SMUs, built with C# WPF and a Python instrument driver.

![工作台界面（导入合成数据）](docs/images/workbench.png)

源码版本：**1.5.1 预览版** · Windows x64 · .NET 10 · Python 3.12 · [Apache-2.0](LICENSE)

原作者：**[littleBlack2003](https://github.com/littleBlack2003)** · 署名及来源声明见 [NOTICE](NOTICE)。

截图和 [测试样例](tests/fixtures/README.md) 均使用合成数据，不包含实验记录或真实仪器标识。

## 功能

- **连接**：2400 使用 RS-232 / SCPI；2450、2600 系列使用 VISA / TSP，B2900 系列使用 VISA / SCPI。新增两系列为实验性驱动，尚未通过真机验证。
- **扫描**：设置起止电压、步长、限流与延时，逐点采集并实时绘图。
- **曲线**：多任务叠加，I–V / P–V、J–V、半对数和原始极性视图。
- **光伏分析**：Voc、Isc、采样 Pmax、Vmp、Imp、FF；面积已知时计算 Jsc，面积与光强均已知时计算效率。
- **正接 / 反接**：按器件方向填写电压，自动转换源表设压，原始电压和电流符号保留。
- **数据**：独立任务历史、自动备份、CSV 导入、原始数据及参数导出。
- **离线查看**：未连接仪器时仍可导入、分析、对比和导出已有 CSV；扫描只使用真实仪器。

## 快速开始

### 下载绿色版

| 下载 | 适用场景 |
| --- | --- |
| [稳定版 v1.4.5](https://github.com/littleBlack2003/keithley-master/releases/tag/v1.4.5) | 使用 Keithley 2400 / 2450，或需要保留模拟模式。参阅[稳定版说明](https://github.com/littleBlack2003/keithley-master/blob/v1.4.5/README.md)。 |
| [预览版 v1.5.1-preview](https://github.com/littleBlack2003/keithley-master/releases/tag/v1.5.1-preview) | 新增 2600 和 B2900 系列实验性驱动，**未通过真机验收**。已移除模拟模式，未连接仪器时可导入 CSV 分析。下文适用于预览版。 |

从对应发布页下载 Windows x64 ZIP 并用同页的 `SHA256SUMS.txt` 校验。请将两个版本分别完整解压到不同目录，运行各自的 `KeithleyMaster.exe`，不要混用内置驱动。应用运行库已内置，NI-VISA / USBTMC 和 USB 转串口等系统硬件驱动需按下文另行准备。

### 从源码构建

构建环境：Windows x64、PowerShell 7、[.NET 10 SDK](https://dotnet.microsoft.com/download/dotnet/10.0)、[Python 3.12 x64](https://www.python.org/downloads/)。首次构建需要联网下载依赖。

```powershell
git clone https://github.com/littleBlack2003/keithley-master.git
cd keithley-master
pwsh -File ./build.ps1
./publish/KeithleyMaster.exe
```

`build.ps1` 创建独立 Python 环境、打包驱动并发布自带 .NET 运行时的程序。运行生成的软件不需要另装 Python、pip 或 .NET；请保留完整的 `publish` 目录。

程序默认未连接。点击“连接”会操作真实仪器并尝试关闭所选通道输出；确认连接后才能扫描。扫描前请核对接线、通道及样品允许的电压、电流。

### 2400：RS-232

1. 将 2400 的 RS-232 接口连接电脑，确认 Windows 已识别 COM 端口。
2. 在仪器上选择 RS-232，并核对串口参数。
3. 软件“连接设置”选择 **2400 · RS-232**，刷新并选择实际端口。
4. 设置与仪器一致的参数。常见示例为 **9600、8N1、无流控、CR**，端口号因电脑而异。
5. 点击“连接”。软件核对型号并确认输出关闭后才允许扫描。

2400 串口连接不需要 NI-VISA。USB 转 RS-232 适配器的厂商驱动需单独安装。

### 2450：USB-B / VISA

1. 安装与 64 位驱动进程匹配的 VISA 运行库及 USBTMC 支持，例如 [NI-VISA](https://www.ni.com/en/support/downloads/drivers/download.ni-visa.html)。[PyVISA 本身不包含系统 VISA 驱动](https://pyvisa.readthedocs.io/en/latest/introduction/getting.html)。
2. 使用 USB 数据线连接电脑和 2450 后部的 USB-B 接口，将仪器命令语言设为 **TSP**。
3. 软件选择 **2450 · VISA / USB**，点击“搜索 USB”。
4. 选择设备后连接；单台 USB 2450 也可在“自动搜索 USB 2450”状态直接连接。

也可手动填写实际 VISA 地址。软件使用 64 位 IVI VISA 后端，不自动切换仪器命令语言。

### Keithley 2600 与 Keysight B2900（实验性）

| 系列 | 型号 | 双通道选择 |
| --- | --- | --- |
| [Keithley 2600 / A / B](docs/KEITHLEY_2600.md) | 2601、2602、2611、2612、2635、2636（无后缀、A 或 B），另有 2604B、2614B、2634B | 通道 1 = A，2 = B |
| [Keysight / Agilent B2900](docs/KEYSIGHT_B2900.md) | B2901、B2902、B2911、B2912（A、B 或 C），另有 B2901BL、B2910BL、B2901CL、B2910CL | 通道 1 = CH1，2 = CH2 |

1. 打开“连接设置”，内置驱动加载后选择准确的型号及后缀；双通道机型还需选择通道。连接后通道锁定，切换须先断开。
2. 真机需安装匹配的 64 位 VISA（NI-VISA 或 Keysight IO Libraries Suite）和接口驱动。2600 使用原生 TSP；B2900 使用原生 `DEF` 命令集，双通道须关闭分组（Group OFF）。不要开启其他型号的兼容模式。
3. 先断开样品并在面板确认输出关闭。退出其他控制程序，停用脚本、触发和联动。点击“列出 VISA 资源”或填写实际 VISA 地址，如 `GPIB0::24::INSTR`、`TCPIP0::192.0.2.10::inst0::INSTR` 或 USB 仪器的 `USB…::INSTR`。接口以具体机型为准。列表只列出资源，不自动探测型号；核对目标后再连接。连接会查询 `*IDN?`，匹配后才会尝试关闭所选通道。
4. 先用合适的假负载和独立仪表核对极性、限流、感测模式及停止后状态；请按仪器手册落实防护和联锁。软件另外按型号、峰值电压和连续直流工作区限制限流，详见上表链接。全局上限 ±200 V、1 A 并非任意组合均可使用。

**一次只操作一个通道**，不提供同步双通道、脉冲、高功率或联动扫描，也不负责关闭另一通道。请独占仪器，保持其他通道关闭；`outputOff` 仅指所选通道的输出开关回读，不能证明端子无电压或已物理隔离。错误队列及部分通信格式是全机共享的。特殊机型（例如 2651A、2657A）不在驱动名单内，不可借用近似型号连接。

## 测量与数据

在“扫描设置”填写**下一次**扫描条件，选择正接或反接，然后点击“扫描”。反接时，器件方向的电压范围会转换为相反符号的源表电压，左侧会显示实际源表范围。

勾选“光伏分析”后，扫描需覆盖 **0 V 和电流零点**。面积以 cm²、光强以 mW/cm² 输入；未知时留空，软件不会默认假定 1 SUN。扫描参数应由器件规格决定，测试样例不是通用的真机推荐值。

- 任务列表：勾选叠加曲线，点击查看数据。新扫描保留历史任务。
- 结果表：修改任务名、按数值排序，点击任务查看数据或导出其光伏参数。
- “导出勾选”按任务列表或结果表中的复选框导出，与高亮行无关。勾选一项保存为 CSV，多项打包为 ZIP，包含所勾选的原始 CSV 和汇总表。
- “导出全部”将工作区的所有任务打包为 ZIP。完成或停止扫描后即可导出，保存后可继续测量。
- “更新参数”：将填写的面积、光强显式应用于当前任务。
- `Ctrl+N` 新建，`Ctrl+O` 导入。导入支持本软件原始 CSV，不接受仅含参数的汇总文件。
- 每次正常启动都从空白工作区开始。退出时如有任务，可选择“导出全部并退出”“清除并退出”或“取消”。
- 全部导出的 ZIP 包含 `Results.csv` 汇总和每项任务的原始 CSV，包括未勾选、已导入和提前停止的测量。解压后可用 Ctrl+O 多选原始 CSV 重新导入。取消保存或导出失败时，工作区保持打开。
- “清除并退出”只清空工作区，保留 `%LOCALAPPDATA%\KeithleyMaster\measurements` 中的自动备份和已导出的文件。
- 通信日志位于 `%LOCALAPPDATA%\KeithleyMaster\logs`。分享前请检查设备地址、序列号和样品信息。

### 计算约定

| 参数 | 方法 |
| --- | --- |
| Voc / Isc | 仅在测量点包围零点时线性插值，不外推 |
| 输出功率 | `Pout = −Vsmu × Ismu`，吸收功率不当作发电功率 |
| Pmax / Vmp / Imp | 发电象限内的最大采样功率及对应点，不做拟合 |
| FF | `100 × Pmax / abs(Voc × Isc)` |
| Jsc | `1000 × abs(Isc) / 面积`，单位 mA/cm² |
| 效率 | `100 × Pmax / (面积 × 光强 / 1000)` |

参数卡显示 Voc、Isc、Vmp、Imp 的幅值。CSV 保留源表原始符号和扫描条件。光伏和四线模式读取实测 V/I，普通两线 I–V 的电压列使用源设定值。详见 [数据格式](docs/DATA_FORMAT.md)。

### 两线与四线测量

在“扫描设置 → 测量模式”选择两线法（默认）或四线法（Kelvin）。所有已列型号的普通 I–V 与光伏扫描均提供此选项。接线极性独立设置。

关闭输出后再接线。四线时将 FORCE HI 和 SENSE HI 分别引到器件同一端，FORCE LO 和 SENSE LO 分别引到另一端。感测线应在器件端接触，不能悬空。软件在输出前核对仪器的感测模式，无法借此判断引线是否已接好。参阅 [2400 手册](https://download.tek.com/manual/2400S-900-01_K-Sep2011_User.pdf#page=54) 和 [2450 手册](https://download.tek.com/manual/2450-901-01_D_May_2015_Ref.pdf#page=117)。

扫描未完成、缺少零点、接线极性不符、往返扫描、发电区限流或缺少状态时，FF / 效率可能不可用。Pmax 是采样峰值，精度受步长、噪声和光照稳定性影响。本项目不提供校准、光源控制、MPPT 或标准认证功能。

### 停止与输出状态

完成、停止和故障均尝试关闭输出并查询确认。停止会等待当前通信调用结束，单次读取可能超时至 15 秒，不能代替仪器硬件急停。断线或驱动异常时可能无法核实输出关闭；若显示“输出状态未知”，请直接检查仪器。软件限制不是仪器量程或器件耐受能力的保证。

## 开发与测试

```text
KeithleyMaster/       WPF 界面、绘图、驱动客户端、光伏计算与导出
driver/               JSON Lines 驱动、SCPI / TSP 型号配置、串口与 VISA 通信
tests/                Python、C# 数值 / CSV 测试和 WPF 集成验证
tests/fixtures/       可复现的合成测试数据
installer/            NSIS 安装包及可选 NI 离线介质准备脚本
docs/                 数据格式、构建说明与界面截图
examples/             只用于填充界面的示例配置
```

无需仪器的测试：

```powershell
python -m pip install -r driver/requirements.txt
python -m unittest discover -s tests -v
dotnet run --project tests/PhotovoltaicChecks
dotnet run --project tests/WorkbenchChecks
```

构建后离线验证内置运行时、型号及通道列表、正反接 CSV 导入、历史任务、曲线与导出：

```powershell
pwsh -File ./tests/verify-bundle.ps1 -VerificationFolder ./verification-ci
python tests/verify-pv-exports.py verification-ci
```

GitHub Actions 在 Windows 上执行构建与上述离线验证，产物可从成功的工作流运行页面下载。[开发说明](docs/DEVELOPMENT.md) 包含打包步骤和诊断入口。

## 许可证与第三方组件

项目自有源码和文档以 [Apache License 2.0](LICENSE) 发布。再分发时须按许可证保留适用的版权与 [NOTICE 署名声明](NOTICE)。源码版权头和“帮助 → 关于”均保留原作者 `littleBlack2003`。

1.4.1 已发布版本的 MIT 授权继续有效，本次变更不追溯撤回；Apache-2.0 也不要求衍生软件在主界面展示作者。详见 [许可与署名说明](docs/LICENSING.md)。Python、.NET、PyVISA、PySerial 及打包工具保留各自许可证，见 [第三方说明](THIRD_PARTY_NOTICES.md)。

**仓库与 CI 产物不包含 NI-VISA 安装介质、私有实测数据或通信日志。** 如需完整离线 USB 安装，按 [离线安装说明](docs/DEVELOPMENT.md#可选ni-visa-离线安装包) 准备原厂介质，并遵守相应许可。第三方安装介质不属于本项目开源许可的授权范围。

## 贡献与参考

欢迎提交 Issue 和 Pull Request。请先阅读 [贡献说明](CONTRIBUTING.md)，使用合成或脱敏后的可复现数据报告问题。

本项目独立开发，与 Keithley / Tektronix、Keysight / Agilent、NI 和 Enlitech 无隶属或官方授权关系。界面布局参考 [IVS-KA6000 产品页](https://enlitechsy.com/product/ivs-ka6000/)，保留本项目自己的名称和功能边界。

- [Keithley 2600 编程资料与驱动边界](docs/KEITHLEY_2600.md) · [特殊机型手册](docs/KEITHLEY_SPECIAL.md)
- [Keysight B2900 编程资料与驱动边界](docs/KEYSIGHT_B2900.md) · [厂商编程示例](docs/PROGRAMMING_EXAMPLES.md)
- [2400 用户手册](https://download.tek.com/manual/2400S-900-01_K-Sep2011_User.pdf)
- [2450 参考手册](https://download.tek.com/manual/2450-901-01E_Sept_2019_Ref.pdf)
- [Keithley 光伏 I–V 测试应用说明](https://www.tek.com/en/documents/application-note/measuring-photovoltaic-cell-i-v-characteristics-model-2420)
