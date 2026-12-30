<!--
SPDX-FileCopyrightText: 2026 littleBlack2003
SPDX-License-Identifier: Apache-2.0
-->

# Keithley 特殊型号核验资料

以下文件名链接到 Tektronix 官方 PDF。本地副本在 `verification-manuals/Special/`（Git 忽略），已用 `pdftotext` 核对封面和相关正文，未连接仪器。**不能仅凭 `26` 前缀或支持 TSP 就套用常规 2600 的输出流程。**

## 2651A：大电流

- [1KW-73819-0_2651A_High_Power_System_SourceMeter_SMU_Datasheet_011525.pdf](https://download.tek.com/datasheet/1KW-73819-0_2651A_High_Power_System_SourceMeter_SMU_Datasheet_011525.pdf)：核对直流和脉冲工作区。50 A 量程仅限脉冲，须按电压、电流组合核对最大脉宽和占空比，不能当作直流额定值。
- [PA-1038(A-Dec2011)(2651A-KIT)_1.pdf](https://download.tek.com/datasheet/PA-1038%28A-Dec2011%29%282651A-KIT%29_1.pdf)：核对低阻抗大电流电缆和夹具接线。

[2651A 参考手册入口](https://www.tek.com/en/manual/model-2651a-high-power-system-sourcemeter-instrument-reference-manual) 返回 HTTP 403，未取得整机手册。以上两份资料不能替代编程参考。

## 2657A：高压

- [2657A-901-01(B-Dec2012)(Reference).pdf](https://download.tek.com/manual/2657A-901-01%28B-Dec2012%29%28Reference%29.pdf)：参考手册，核对量程和高压接线。输出可达 3 kV；必须确认高压三同轴电缆、接地防护罩和安全联锁，软件限流不能替代防触电措施。

## 2601B-PULSE：专用脉冲模式

- [2601B-PULSE-900-01A_Aug2021_User.pdf](https://download.tek.com/manual/2601B-PULSE-900-01A_Aug2021_User.pdf)：用户手册，核对脉冲接线和触发示例。
- [2601B-PULSE-901-01A_April_2020_Ref.pdf](https://download.tek.com/manual/2601B-PULSE-901-01A_April_2020_Ref.pdf)：参考手册第 4-33 至 4-36 页。启用 Pulser 后只能输出电流脉冲，需配置触发模型；部分普通 SMU 设置会被忽略，关断行为也有差异。

## 2606B：双模块四通道

- [2606B-901-01C_Nov_2021_Reference.pdf](https://download.tek.com/manual/2606B-901-01C_Nov_2021_Reference.pdf)：参考手册，核对远程接口及 TSP-Link 寻址。两个独立模块各有自己的接口和 A/B 通道。必须先确认模块与通道的映射；对一个模块关断 A/B 不代表整机已关断。
