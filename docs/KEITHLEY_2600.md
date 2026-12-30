<!-- SPDX-FileCopyrightText: 2026 littleBlack2003 -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# Keithley 2600 / 2600A / 2600B：单通道直流 I–V

`driver/keithley2600.py` 实现 VISA 上的原生 TSP：只对所选通道逐点设直流电压、测电流。光伏或四线模式同时读取实测电压和限流状态。**按手册核对并通过离线单元测试，不代表在任何真机或固件上验收过。** 不做脉冲、硬件扫描、并联、串联、双通道联动、TSP-Link 多节点或远程复位。

## 型号与使用边界

通道参数必须是整数，`1 → smua`，`2 → smub`。下表穷举型号，不能省略已有的 A/B 后缀。`U = max(abs(startV), abs(stopV))`，正负电压、升降扫、反接标记及普通/PV 模式使用相同边界。限流输入为**正数，单位 A**，双向生效；端点包含在内。

| 单通道 | 双通道 | 电压源固定量程（V） | 最低限流 | 本驱动允许的连续直流上限 |
|---|---|---|---:|---|
| 2601、2601A、2601B | 2602、2602A、2602B、2604B | 0.1、1、6、40 | 10 nA (`1e-8`) | U ≤ 6 V：1 A；6 < U ≤ 40 V：0.5 A |
| 2611、2611A、2611B | 2612、2612A、2612B、2614B | 0.2、2、20、200 | 10 nA (`1e-8`) | U ≤ 20 V：0.8 A；20 < U ≤ 200 V：0.1 A |
| 2635、2635A、2635B | 2636、2636A、2636B、2634B | 0.2、2、20、200 | 100 pA (`1e-10`) | 同 261x |

- 无后缀 **2635/2636 确有其型**，见下文 R 表 3-3（3-24）、附录 C（C-3）、附录规格 `SPEC-2635_2636`（PDF 487 页）。A 见 RA 2-23；B 见 UB 3-1、4-4 及 DS 第 34 页。`2600`、`2600A/B` 只是系列名；不接受 `2601B-PULSE`、四通道 2606B、265x 或未列出的衍生型。
- **上限不是铭牌最大功率，更不是人体或样品安全值。** 按环境 ≤30 °C、通风正常、单通道连续源/吸收两种方向取保守矩形，不借用过量程或脉冲区。R 8-6～8-9（图 8-3、8-4），RA 4-2～4-5，RB 5-2～5-8（图 61、62）。仅用 `V×I` 不够：例如 21 V、0.2 A 只有 4.2 W，但 261x/263x 已需 200 V 档，故拒绝。
- 按 RA 4-3、RB 5-3 的散热式，在连续吸收功率时按 `(V_OA + |V|) × |I|` 估算，30 °C 及以下每通道预算 56 W。260x 的低档/40 V 档 `V_OA` 为 18/55 V，上表最坏值为 24/47.5 W；261x、263x 的低档/200 V 档为 40/220 V，最坏值为 48/42 W。四段名义端口功率上限依次为 6、20、16、20 W。环境超过 30 °C 要按手册继续降额，软件不测温、不计算实际占空比。**不要仅凭本表在高温或外源可能使端电压高于扫描范围时运行。**
- 原系列 R 8-6 的第二组 `V_OA` 表出现与机型不符的 100 mV/1 V/6 V 档，不能按该表把 261x/263x 当成 260x。无后缀机型以 R 8-8～9 的连续区及各自规格页为依据；上述 A/B 散热核算仅作保守选限参考，不替代原机热设计确认。
- 最低值是可编程限流，不是测量分辨率或精度。依据 R 附录规格各第 1 页（PDF 474、481、487 页）、RA 7-220、RB 9-244～245、DS 第 7、15、23 页。2634B 没有 100 pA **测量档**，不等于不能设 100 pA **限流**；本实现所有 263x 都把电流自动量程下限设为 1 nA，其他为 100 nA（RB 9-227、9-245）。微弱信号还要考虑漏电、屏蔽、量程切换和稳定时间。

## 接线、连接和关断

1. **先断电、隔离能量、放电并核实无危险电压再接线。** 断开软件输出不等于物理隔离，另一通道也可能仍带电。照明中的光伏片、蓄电池、电容可主动向仪器送电，必须独立限制能量、核算开路电压/短路电流、反灌、过冲与实际散热，先确定合适的 OFF 状态。不得依赖软件限流保护人身或用软件代替联锁。高压型号使用合规封闭夹具、防护接地和实体联锁，禁止短接绕过；B 代 261x/263x 在 **200 V 档** 即要求有效联锁，即使首点为 0 V 也一样；核对 UB 4-12～14、4-23，RB 2-1、4-44～45、5-6、15-5。
2. 两线使用 Force HI/LO；四线另将 Sense HI/LO **分别接到 DUT 对应的 Force 端点**，不要悬空或交叉。回读 `sense` 只证明设置，不证明导线接通。断开的感测线可导致闭环把输出推到危险电压。这里不执行接触检查，2604B/2614B/2634B 也不具备该功能（R 3-7，RA 2-49，UB 4-12～14，RB 15-6）。
3. 使用独占 VISA 会话和匹配的接口：原系列可用 GPIB（R 11-3～4），A 有 GPIB/LAN（RA 2-86 起），B 还可用后面板 USB **Device**，不是前面板 U 盘口（UB 第 3 章）。VISA 地址示例 `GPIB0::26::INSTR`，须按实际地址选择；不要把 2400 的串口 SCPI 流程套用到本系列。使用 LF 结束、无额外提示符的 ASCII 响应，`format.asciiprecision` 至少 6 位；驱动不写全局格式。
4. 先发 `*IDN?`，按逗号分字段、去外围空格、忽略大小写、**精确匹配具体型号**。R C-3：`Keithley Instruments Inc., Model nnnn, xxxxxxx, yyyyy`；RA D-2 及 7-365 实例：`Keithley Instruments Inc., Model 2601A, 1200154, 2.2.0`；RB 11-3、9-402 给出系列模板 `Keithley Instruments, Model 2600B, xxxxxxx, yyyyy`，不是允许用 `2600B` 通配任意具体型号。末两字段为序列号、固件。
5. 要求正常 **TSP** 解释器、无后台脚本或其他控制者；不发 2450 的 `*LANG?`，不自动切换语言。R 第 2 章、RA 第 7 章、RB 7-3 和第 9 章。B 的 `Persona2400` 是接管远程接口的脚本，若运行应由操作者先退出并检查自启动（RB 14-1～2）。不发 `reset()`、`*RST`、全局 `abort()`、`errorqueue.clear()`，也避免 `smuX.reset()` 把 OFF 恢复成默认 0 V 钳位。不更改另一通道设置，不保存或恢复所选通道原配置。

### OFF 的实际判据

以下以 B 通道为例，单通道只能用 `smua`。连接、配置前、取消、异常、结束和断开均需走引擎的 OFF 路径；各写入应独立尝试，不能因首条失败跳过其余关断操作。

```lua
smub.abort()                                  -- 仅 A/B 代：终止该 SMU 的重叠操作，不等于关断
smub.source.output = smub.OUTPUT_HIGH_Z       -- 仅 A/B 代：可直接从 ON 转到高阻，回读为 0
smub.source.offmode = smub.OUTPUT_HIGH_Z      -- 三代：指定 OFF 打开输出继电器
smub.source.output = smub.OUTPUT_OFF
print(smub.source.output == smub.OUTPUT_OFF and smub.source.offmode == smub.OUTPUT_HIGH_Z and 0 or 1)
```

只接受最后一行返回数值 0，表示所选通道逻辑 OFF 且 OFF 模式为高阻，**不证明继电器触点状态或实际端电压**。原系列只支持上列后三行；预先确认仪器空闲且安全，不用软件接管未知带载测试。默认 NORMAL 可在 OFF 下仍输出 0 V、吸收电流；高阻也不适合频繁通断（RB 2-40～43）。通信超时、联锁或关断核对失败时按仍带电处理，在安全位置采取独立停机措施。

## 驱动实际配置及采样

`validate(settings)` 按上表拒绝越界值；`configuration` 再核对。使用同一 profile 实例，在 OFF 确认后配置、`verify_sense(instrument, four_wire)` 成功且错误队列为空后才允许 ON。下例展示 B 通道、四线、峰值 0.8 V、限流 1 mA 的 2636B 命令，非可直接执行的完整安全脚本。每次写入后的错误检查和等待由引擎负责。

```lua
smub.source.offmode = smub.OUTPUT_HIGH_Z
smub.source.highc = smub.DISABLE
smub.source.settling = smub.SETTLE_SMOOTH
smub.source.limitp = 0
smub.measure.delayfactor = 1
smub.measure.delay = smub.DELAY_AUTO
smub.source.levelv = 0
smub.source.func = smub.OUTPUT_DCVOLTS
smub.source.lowrangei = 1e-09
smub.source.limiti = 0.001
smub.source.rangev = 2
smub.source.delay = smub.DELAY_AUTO
smub.measure.lowrangei = 1e-09
smub.measure.autorangei = smub.AUTORANGE_ON
smub.measure.autozero = smub.AUTOZERO_AUTO
smub.measure.filter.enable = smub.FILTER_OFF
smub.measure.rel.enablei = smub.REL_OFF
smub.measure.rel.enablev = smub.REL_OFF
smub.measure.count = 1
smub.measure.nplc = 1
smub.sense = smub.SENSE_REMOTE                 -- 两线改为 smub.SENSE_LOCAL
```

- `highc`、`settling`、`limitp` 仅 A/B：高电容模式可把低限流抬至 1 µA，故关闭；不支持要求该模式的容性负载。`limitp=0` 表示关闭另一个功率钳位，不是设成 0 W；本实现靠**扫描边界和仪器的 `source.limiti`**，不承诺额外的硬件功率保护。无后缀机器中仅 2635/2636 配置 `measure.delay` 和 `delayfactor`（R 12-58～59）。
- 固定能覆盖扫描的最小电压档，避免带载切换源量程。源电压回读量程跟随源量程，不是独立自动量程（RB 2-44～46）。开输出前再次核对 OFF，查询 `print(format.asciiprecision)`、`print(smub.sense)`、`print(smub.source.func)`、`print(smub.source.autorangev)`、`print(smub.source.rangev)`、`print(smub.source.limiti)`。三代一致：LOCAL/REMOTE 为 0/1，DCVOLTS 为 1，固定档的 autorangev 为 0，HIGH_Z 模式为 2。限流和量程以相对误差 ≤5×10⁻⁶ 比较，不用绝对容差放过小电流设置。读回的是**编程值**而不是硬件瞬态极限。
- 每点例如 `smub.source.levelv = 0.3`，仅首点后 `smub.source.output = smub.OUTPUT_ON`，按设置等待。普通两线 `print(smub.measure.i())`，返回设定电压及实测电流，不生成假实测电压或限流标志。PV 或四线 `print(smub.measure.iv())` **先 I 后 V**（TSP `print` 用制表符分列），再 `print(smub.source.compliance)`（`true`/`false`，也接受 1/0），交给引擎的顺序是 `(V, I, compliance, None)`。限流是紧随测量的状态快照，不是锁存的逐点状态字；若限流，端电压可能明显偏离设定值。缺列、多列、非有限数、`±9.91e37` 等过量程值直接失败，绝不拿设定值填补。原系列 R 2-33、12-65 及第 7 章对无缓冲返回值描述较简；固件若不返回两列则拒收。
- `print(errorqueue.count)` 必须返回非负整数；非空则 `print(errorqueue.next())` 最多取 10 条并报错，保留上下文。错误队列是**整机共享**资源，读取会移除最早记录，其他通道或历史消息也会阻止扫描，不可并发控制。普通 OFF 逻辑查询不能代替人工故障排查。

### 命令逐项出处（印刷页码）

| 内容 | R 原系列 | RA 2600A | RB 2600B |
|---|---|---|---|
| sense；offmode / output；通道 abort | 12-69、12-73～74；无通道 abort | 7-213～214、7-223～224、7-178 | 9-237、9-248～249、9-199 |
| func、level、限流、固定量程、稳定时间 | 12-69～73、12-76 | 7-214、7-217～221、7-225～226 | 9-238、9-241～246、9-251～252 |
| 自动量程、延时、滤波、NPLC、相对值 | 12-55～64 | 7-195～208 | 9-217～231 |
| 测量、过量程、compliance | 12-65、12-63、12-71 | 7-210、7-207、7-216 | 9-233、9-230、9-240、15-9 |
| 错误队列 | 12-35～36 | 7-83～84 | 9-88～89；另见 9-100、9-170 的 ASCII 精度与 `print()` |

## 官方原件与复核

下面的链接指向 Tektronix 服务器。原件只在本机忽略目录 `verification-manuals/Keithley/`，不随源代码或安装包分发。`SOURCES.tsv` 逐份记录 55 个原件的文件名、原始 URL、`pdftotext` 页数（共 4092 页）及 SHA-256；`.work/` 为核对用文本等中间文件。章节页码按下列版本，其他修订可能不同。

| 代号 | 文件（点击下载） | 用途 |
|---|---|---|
| R | [2600S-901-01(C-Jan2008)(Ref).pdf](<https://download.tek.com/manual/2600S-901-01(C-Jan2008)(Ref).pdf>) | 原系列 Rev. C，TSP 编程、控制库、规格 |
| U | [2600S-900-01(C-Jan2008)(User).pdf](<https://download.tek.com/manual/2600S-900-01(C-Jan2008)(User).pdf>) | 第 2、3 章远程操作与测试脚本 |
| RA | [2600AS-901-01--E-Aug2011--Ref.pdf](https://download.tek.com/manual/2600AS-901-01--E-Aug2011--Ref.pdf) | Rev. E；第 2 章也包含一般操作。未取得单独的 A 系列用户/快速入门手册 |
| RB | [2600BS-901-01F_2600B_Reference_Aug2021.pdf](https://download.tek.com/manual/2600BS-901-01F_2600B_Reference_Aug2021.pdf) | Rev. F，第 7～9 章 TSP；另存 [2016 Rev. C](https://download.tek.com/manual/2600BS-901-01_C_Aug_2016_2.pdf) |
| UB | [2600BS-900-01A_2600B_Users_Aug2021.pdf](https://download.tek.com/manual/2600BS-900-01A_2600B_Users_Aug2021.pdf) | Rev. A，第 3、4 章接口、接线、限流和联锁 |
| DS | [1KW-60906-0_Series_2600BSystem_SourceMeter_SMU_Datasheet_011525.pdf](https://download.tek.com/datasheet/1KW-60906-0_Series_2600BSystem_SourceMeter_SMU_Datasheet_011525.pdf) | B 系列规格、选型 |
| PV | [SMU_AppsOverview_SolarCells.pdf](https://download.tek.com/document/SMU_AppsOverview_SolarCells.pdf) | 第 1 页图 1、2 与开路电压、短路电流；第 2 页 2600B 选型 |
| 应用 | [Series 2600 Diode Testing AN.pdf](https://download.tek.com/document/Series%202600%20Diode%20Testing%20AN.pdf)、[LEDProdTestAppNote.pdf](https://download.tek.com/document/LEDProdTestAppNote.pdf)、[1KW-57501-1_SimplifyFET-Testing_AppNote.pdf](https://download.tek.com/document/1KW-57501-1_SimplifyFET-Testing_AppNote.pdf) | 二极管、LED、FET；仅作为应用背景，脉冲及多通道例程不属于本驱动 |

在仓库根目录可离线复核（示例为 Bash；安装 Poppler）：

```bash
python -m unittest discover -s tests -p 'test_keithley2600.py'
cd verification-manuals/Keithley
pdftotext -layout -enc UTF-8 -f 554 -l 554 2600BS-901-01F_2600B_Reference_Aug2021.pdf -
pdftotext -layout -enc UTF-8 2600AS-901-01--E-Aug2011--Ref.pdf - | grep -i 'current compliance:'
pdftotext -layout -enc UTF-8 '2600S-901-01(C-Jan2008)(Ref).pdf' - | grep -F 'Model 2601/2611/2635:'
```

`-f/-l` 是从 1 开始的 PDF 物理页，不是印刷页码，例如 RB PDF 554 对应 9-233。文本抽取会打散多栏表格，图形边界、上下标和单位应核对原页，尤其 RB PDF 167～169。
