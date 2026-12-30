<!--
SPDX-FileCopyrightText: 2026 littleBlack2003
SPDX-License-Identifier: Apache-2.0
-->

# CSV 数据格式

所有数据文件使用 UTF-8 BOM，数值使用小数点。前两行是格式说明和 JSON 元数据，第三行起为标准 CSV 表头与数据。

```text
# Keithley Master WPF; schema=3
# {"name":"...","model":"2400","mode":"hardware",...}
TimestampUTC,Elapsed_s,Voltage_V,Current_A,...
```

## 原始数据

| 列 | 含义 |
| --- | --- |
| TimestampUTC | UTC 采样时间 |
| Elapsed_s | 相对首点的时间，秒 |
| Voltage_V / Current_A | 源表坐标的电压 / 电流，保留原始符号 |
| OutputPower_W | `−Voltage_V × Current_A`，光伏模式 |
| CurrentDensity_mA_cm2 | `1000 × Current_A / AreaCm2`，未知面积时为空 |
| Compliance | `1` 限流，`0` 未限流，空值表示状态未知 |
| SourceVoltage_V | 扫描时的源设定电压 |
| Status | 2400 或 B2900 的原始状态字（位含义不同）；2450 / 2600 留空 |
| DeviceVoltage_V / DeviceCurrent_A | 按本次正反接设置归一后的器件坐标 |
| DeviceCurrentDensity_mA_cm2 | 器件坐标的电流密度，未知面积时为空 |

普通 I–V 使用 schema=2。两线模式包含前四列，电压为源设定值；B2900 另保留逐点返回的 Compliance、SourceVoltage_V 和 Status。四线模式的 Voltage_V 为实测电压，另附 Compliance、SourceVoltage_V 和 Status。光伏模式使用 schema=3，两线和四线均记录实测电压。元数据 `voltageKind` 区分 `measured` 与 `source_setpoint`。

## 元数据

- `name`、`identity`、`model`、`address`、`serial`：任务名、仪器标识与连接参数。
- `channel`：本次连接锁定的物理通道编号 `1` 或 `2`；旧文件缺省为 `1`。2600 的 1/2 对应 A/B，B2900 对应 CH1/CH2。ZIP 的 `Results.csv` 末尾另列“型号”和“通道”。
- `mode`：新采集的任务固定为 `hardware`。导入旧 CSV 时保留 `simulation` 等原始来源，缺失时标记为 `unknown`，不会将历史模拟数据当作真机测量。
- `settings`：不可变的本次扫描快照，含 `runId`、`polarity`、电压、步长、限流和延时。
- `settings.fourWire` 为布尔值，true 表示四线远端感测，false 或旧文件中缺省表示两线。ZIP 汇总表中显示“测量模式”，光伏参数表中记录 `SenseMode`。
- `outcome`：`completed`、`cancelled` 或 `fault`。
- `outputOff`：是否已核验所选通道输出开关关闭；不指示其他通道的输出状态，也不等于无残余电压。
- `deviceCoordinateSign`：正接为 `1`，反接为 `−1`；器件 V/I 均乘此系数。
- `photovoltaic.parameters`：面积、光强；缺失值是 `null`。
- `photovoltaic.result`：参数、识别极性、结果有效性与警告。

已停止或故障的部分数据仍可导出；存在数据不等于扫描完整或输出关闭已经核验。新扫描或改变连接、下次扫描条件，不会改写历史记录。

## 参数汇总与导入

“导出参数”生成 `# Keithley Master photovoltaic summary; schema=1` 和 `Parameter,Value,Unit` 列。幅值和原始符号参数分别列出，不可用参数的值留空。

“导入”只接受本软件的原始 schema=2/3 CSV，并重新计算可用参数；参数汇总不能代替原始测量点。不会连接仪器或开启输出。

`tests/fixtures` 是公开的合成数据。实际数据和日志可能包含仪器序列号、地址及样品名，提交 Issue 前请脱敏。
