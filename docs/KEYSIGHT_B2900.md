<!-- SPDX-FileCopyrightText: 2026 littleBlack2003 -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# Keysight / Agilent B2900 源表：单通道直流 I–V

`driver/keysight_b2900.py` 使用 VISA、原生 B2900 SCPI，**选定一个通道，主机逐点设直流电压、测电流**。不是仪器内部扫描，不支持脉冲、列表、并联、双通道联动或 2400 仿真命令集。已核对文档并进行离线单元测试，**没有连接实机**；下面的限制不是对样品、夹具或人员的安全保证。

## 选型与软件边界

以起、止电压绝对值的较大值 `Vmax` 判定整次扫描，正负极性相同。各列均含端点。

| 单通道（只能 CH1） | 双通道（CH1 或 CH2） | 电压上限 | 最小限流 | Vmax ≤ 20 V | 20 V < Vmax ≤ 200 V |
|---|---|---:|---:|---:|---:|
| B2901A、B2911A | B2902A、B2912A | ±200 V | 1 nA | 1 A | 100 mA |
| B2901B、B2911B | B2902B、B2912B | ±200 V | 1 nA | 1 A | 100 mA |
| B2901C、B2911C | B2902C、B2912C | ±200 V | 1 nA | 1 A | 100 mA |
| B2910BL、B2910CL | — | ±200 V | 1 nA | 1 A | 100 mA |
| B2901BL、B2901CL | — | ±20 V | 10 nA | 1 A | 不允许 |

- **没有把 `B2902BL` 当作 `B2902B` 或 `B2910BL`。** B/BL 官方型号表只列 B2901BL、B2910BL 两款 BL，均一路。C/CL 另有独立的手册。依据：A 用户指南第 2 章表 2-1～2-4（2-3、2-12～14）；B、C 用户指南第 2 章 p.42、51–57；B 数据表 p.3、8、20–22，C 数据表 p.3、9、19–21。
- 驱动再限制 `Vmax × complianceI ≤ 20 W`，不用 105% 超量程、脉冲额定值或整机标称 31.8 W 推算任意 V/I 组合。常规型号直流 21 V 档可达 1.515 A，但超过 21 V 仅 105 mA；软件在 **20 V** 即划档。双通道还有合计电流限制，本实现要求另一路由操作者预先安全停用，**不去关另一路**。例如 ±100 V、150 mA 即使只有 15 W 也拒绝。
- 电压固定在覆盖整段的最小标称档 0.2/2/20/200 V，电压源侧测量沿用输出档。电流测量自动选档，最小限流按量程的 1%，10 nA 档例外为 1 nA；B2901BL/CL 最小电流档 1 µA，故为 10 nA。低限流可能需要较长稳定时间；设定分辨率不是限流下界或准确度。当前按请求值严格核对，仪器按档位取整导致不符也不打开输出。参见 A 数据表 p.13–15，A 用户指南 6-3～4，B、C 用户指南 p.200–201 及上表数据表。
- 先按 DUT 耐压、功率及光生电流另定更小的范围和限流。**禁止带电改线**，外部供电或被照亮的器件在 SMU OFF 后仍可能有电。高压必须使用合格封闭夹具、防护接地和有效安全联锁，切勿旁路。A/B 联锁开路上限 42 V；C/CL 读取 `:SYST:INT:VOLT?`（0–42 V），不写阈值。超过阈值须 `:SYST:INT:TRIP?` 返回 `0`（闭合）。软件查询不代替硬件保护。见 A 用户指南 6-33；B、C 用户指南 p.231；A SCPI 4-161，B SCPI p.302–303，C SCPI p.302。

## 连接、接线与关断

1. 由用户确认型号、序列号、通道、端子与实际接线。独占整台仪器，先停止旧程序、外触发及另一路作业，确认输出已安全关断。`*IDN?` 四字段为 `Keysight Technologies,<型号>,<序列号>,<固件>`；例如第二字段是 `B2912B`，没有 `MODEL ` 前缀。旧厂名 `Agilent Technologies` 也是 `:SYST:PERS:MAN` 可选值；厂名与型号都可自定义，不能仅凭字符串确认硬件，勿为通过检测而改身份。A SCPI 第 3 章 3-8、4-165～166；B/C SCPI p.129、306–308。
2. 连接和扫描前须先 `preflight()`。`:SYST:LANG?` 为 `DEF`（允许带双引号），不是 `2400`；仅双通道查询 `:SYST:GRO:DEF?`，只接受 `(@1),(@2)`。`(@1,2)` 表示分组，可能协调两路输出；请在安全状态下从面板 **Config → Common → Group → OFF** 手动解除。分组掉电保留，语言切换会重启；驱动不改语言、不解组，未知响应/超时拒绝继续。三代依据：A SCPI 4-160～162，B/C SCPI p.301–303；A 用户指南 6-26，B/C 用户指南 p.223。
3. 二线只接 High/Low Force；四线另将 High/Low Sense 分别接到 DUT 对应端，**不要悬空、交叉或接到错误通道**。软件读回 `:SENSn:REM?` 只能核对模式，不能证明线缆完好。四线有助于消除引线压降，见 A 用户指南 3-15～16、B/C 用户指南 p.82–83 及下列太阳电池应用笔记图 1。
4. 停止、异常及断开时分别尝试 `:ABOR (@n)`、`:OUTPn OFF`，最后由引擎查询 `:OUTPn?`，须确认数值 `0`。不能用 ABOR 或发送成功代替 OFF 回读。超时或状态不明须按仍带电处理。输出开启前写入并核对 `:OUTPn:OFF:MODE?`：光伏用 `HIZ`，其余用 `NORM`，两者均断开输出继电器；`NORM` 还设置 0 V、100 µA，`HIZ` 在电压源 ≤40 V 时保持源设置，不能推断更高电压时亦保持。`ZERO` 不保证继电器断开。首次接管的 OFF 仍受仪器原先设置影响；紧急保护动作另有处理。`OUTP?` 是逻辑状态，不是物理触点或端电压检测。见 A SCPI 4-76～80、4-175，B/C SCPI p.217–221、317，A 用户指南 6-13，B/C 用户指南 p.210–211。

## 命令与数据核对

`n` 是通道数字，`(@n)` 是通道列表，两者不可混用或省略。以下以 CH2、四线、光伏、±0.5 V、100 µA 为例，查询与写入各自独立。输出使能由引擎在检查后执行，不能把示例无条件整段发送。

```text
:OUTP2:ON:AUTO OFF
:OUTP2:OFF:AUTO OFF
:OUTP2:OFF:MODE HIZ
:SENS2:FUNC:OFF "RES"
:SENS2:RES:OCOM OFF
:SOUR2:FUNC:MODE VOLT
:SOUR2:FUNC:SHAP DC
:SOUR2:VOLT:MODE FIX
:SOUR2:VOLT:LEV 0
:SOUR2:VOLT:RANG:AUTO OFF
:SOUR2:VOLT:RANG 2
:SENS2:FUNC:ON "VOLT","CURR"
:SENS2:CURR:RANG:AUTO:LLIM MIN
:SENS2:CURR:RANG:AUTO ON
:SENS2:CURR:RANG:AUTO:MODE NORM
:SENS2:CURR:NPLC:AUTO OFF
:SENS2:CURR:NPLC 1
:SENS2:REM ON
:SENS2:CURR:PROT 0.0001
:FORM:DATA ASC
:FORM:ELEM:SENS VOLT,CURR,STAT
```

| 核对项 | A SCPI（章-页） | B、C SCPI（页） |
|---|---|---|
| 通道后缀、列表；DC、FIX、立即电平、量程 | 1-8；4-114～118、126～127 | 26；255–259、266–267 |
| NPLC（同通道各测量项共用）、双极性限流、自动量程 | 4-94～101 | 235–242 |
| 函数、远端感测、电阻补偿 | 4-105～110 | 246–250 |
| ASCII、测量字段与单点查询 | 4-32～35、4-64 | 172–175、205–206 |
| 数据、状态字（表 1-2）、错误队列 | 1-12～14、4-159 | 31–33、B 301 / C 300 |

- `configuration()` 与 `verify_sense()` 使用同一实例；`validate()` 不改变待核对的限流。开输出前再次核对预检、输出为 OFF、自动开关关闭、OFF 模式、`VOLT/DC/FIX`、量程、感测、格式和 `:SENS2:CURR:PROT?`。`PROT` 设置正负两侧的限流，区别于 `:OUTP2:PROT` 的达到限值即关断；驱动不取消已有的保护。配置逐条检查 `:SYST:ERR?`，非零、格式错误或读回不符即停止。该队列全机共享、读取即出队，每次至多读 10 项；`FORM` 也是整机返回格式，不恢复原值。无 `*RST`、`*CLS`、全局中止或对另一路的输出命令。
- 先 `:SOUR2:VOLT:LEV -0.5`，检查无误才 `:OUTP2 ON`；每次改变电平后按设置等待一次，执行 `:MEAS? (@2)`。该命令直接做一次 spot 测量，不用会启动触发序列的 `:READ?`。参见 A 编程指南 1-19、2-8 表 2-2；B/C 编程指南 p.27、49 表 2-3。未照搬示例的整机复位或仅取电流的查询。
- 同一点返回 **实测 VOLT、实测 CURR、STAT**。`SOUR` 才是源设定值，此处未请求。光伏或四线保留实测电压；普通二线按引擎约定返回设定电压，但仍检查完整读数并保存状态。保留仪器原始正负号，不在驱动里翻转。不要用已限流点的设定电压代替端电压做 PV 分析。
- 按 **bit 0 为最低位**：bit 0 为 1 表示错误地使用电流源；`status & 0x06` 非零（bit 1/2 任一）为该点限流，不另查延迟的 `TRIP?`。bit 3/4/5/13 分别为过压、过流、过温、测量溢出，拒收。bit 14 是失调补偿标志，bit 16–20 是复合极限测试结果，不当作限流。拒收缺列、多列、非整数或越界状态、非有限读数、`+9.910000E+37`（无数据/NaN）及 `±9.900000E+37`（无穷）。

## 官方原件与复核

以下链接直接指向厂商 PDF，链接文字是本地文件名。页码采用所列英文版的印刷页码。原件仅在本机 `verification-manuals/Keysight/`，不纳入仓库或安装包；该目录的 `SOURCES.md` 列出全部 63 份原件的实际下载链接、页数、字节数和 SHA-256（含中英文、快速参考、配置、附件和应用资料）。中文版本页码可能不同，个别字体提取不完整。

| 系列 | 文档 / 手册号 / 版本 | 本地文件与官方链接 |
|---|---|---|
| A | SCPI B2910-90030 Ed.8 | [B2900A-SCPI-Command-Reference-9018-01705.pdf](https://www.keysight.com/content/dam/keysight/en/doc/gate/programming-guides/9018-01705.pdf) |
| A | 编程 B2910-90020 Ed.5 | [B2900A-Programming-Guide-9018-01707.pdf](https://www.keysight.com/content/dam/keysight/en/doc/gate/programming-guides/9018-01707.pdf) |
| A | 用户 B2910-90010 Ed.6 | [B2900A-Users-Guide-9018-01860.pdf](https://www.keysight.com/content/dam/keysight/en/doc/gate/user-manuals/9018-01860.pdf) |
| A | 数据表 | [B2900A-Data-Sheet-5990-7009.pdf](https://www.keysight.com/content/dam/keysight/en/doc/ungate/data-sheets/5990-7009.pdf) |
| B/BL | SCPI B2910-90130 Ed.2 | [B2900B-BL-Series-Precision-Source-Measure-Unit-SCPI-Command-Reference.pdf](https://www.keysight.com/content/dam/keysight/en/doc/gate/programming-guides/B2900B-BL-Series-Precision-Source-Measure-Unit-SCPI-Command-Reference.pdf) |
| B/BL | 编程 B2910-90120 Ed.1 | [B2900B-BL-Series-Precision-Source-Measure-Unit-Programming-Guide.pdf](https://www.keysight.com/content/dam/keysight/en/doc/gate/programming-guides/B2900B-BL-Series-Precision-Source-Measure-Unit-Programming-Guide.pdf) |
| B/BL | 用户 B2910-90110 Ed.2 | [B2900B-BL-Series-Precision-Source-Measure-Unit-Users-Guide.pdf](https://www.keysight.com/content/dam/keysight/en/doc/gate/user-manuals/B2900B-BL-Series-Precision-Source-Measure-Unit-Users-Guide.pdf) |
| B/BL | 数据表 | [B2900B-B2900BL-Series-Precision-Source-Measure-Unit.pdf](https://www.keysight.com/content/dam/keysight/en/doc/ungate/data-sheets/B2900B-B2900BL-Series-Precision-Source-Measure-Unit.pdf) |
| C/CL | SCPI B2910-90230 Ed.1 | [B2900C-CL-Series-Precision-Source-Measure-Unit-SCPI-Command-Reference.pdf](https://www.keysight.com/content/dam/keysight/en/doc/gate/programming-guides/B2900C-CL-Series-Precision-Source-Measure-Unit-SCPI-Command-Reference.pdf) |
| C/CL | 编程 B2910-90220 Ed.1 | [B2900C-CL-Series-Precision-Source-Measure-Unit-Programming-Guide.pdf](https://www.keysight.com/content/dam/keysight/en/doc/gate/programming-guides/B2900C-CL-Series-Precision-Source-Measure-Unit-Programming-Guide.pdf) |
| C/CL | 用户 B2910-90210 Ed.1 | [B2900C-CL-Series-Precision-Source-Measure-Unit-User-Guide.pdf](https://www.keysight.com/content/dam/keysight/en/doc/gate/user-manuals/B2900C-CL-Series-Precision-Source-Measure-Unit-User-Guide.pdf) |
| C/CL | 数据表 | [B2900C-B2900CL-Series-Precision-SourceMeasure-Unit.pdf](https://www.keysight.com/content/dam/keysight/en/doc/ungate/data-sheets/B2900C-B2900CL-Series-Precision-SourceMeasure-Unit.pdf) |

应用补充：

- [IV-Characterizations-of-Solar-Cells-Using-the-B2900B-BL-Series-of-SMUs.pdf](https://www.keysight.com/content/dam/keysight/en/doc/gate/application-notes/IV-Characterizations-of-Solar-Cells-Using-the-B2900B-BL-Series-of-SMUs.pdf)，p.3 图 1 二/四线，p.5 图 3 光伏曲线。
- [IV-Characterizations-of-Solar-Cells.pdf](https://www.keysight.com/content/dam/keysight/en/doc/gate/application-notes/IV-Characterizations-of-Solar-Cells.pdf)，C/CL，p.3–4 图 1、3；应用笔记里的列表扫描不是本驱动的工作方式。
- [zh-CN-B2900A-Users-Guide-9018-01860.pdf](https://www.keysight.com/content/dam/keysight/zh_cn/doc/gate/user-manuals/9018-01860.pdf)、[zh-CN-B2900B-BL-Series-Precision-Source-Measure-Unit-Users-Guide.pdf](https://www.keysight.com/content/dam/keysight/zh_cn/doc/gate/user-manuals/B2900B-BL-Series-Precision-Source-Measure-Unit-Users-Guide.pdf) 为中文用户指南。

已逐份检查 PDF 文件头并用 `pdftotext -layout -enc UTF-8` 提取正文。可在仓库根目录离线复查（`-` 表示输出到终端，不生成受跟踪文本）：

```sh
pdftotext -layout -enc UTF-8 -f 32 -l 32 verification-manuals/Keysight/B2900A-SCPI-Command-Reference-9018-01705.pdf -
pdftotext -layout -enc UTF-8 -f 175 -l 175 verification-manuals/Keysight/B2900B-BL-Series-Precision-Source-Measure-Unit-SCPI-Command-Reference.pdf -
python -m unittest discover -s tests -p 'test_keysight_b2900.py'
```
