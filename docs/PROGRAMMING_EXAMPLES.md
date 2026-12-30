<!--
SPDX-FileCopyrightText: 2026 littleBlack2003
SPDX-License-Identifier: Apache-2.0
-->

# SMU 厂商编程示例与工具

## Tektronix / Keithley 2600（已核对 GitHub 源码）

- [2602 逐点测量（TSP）](https://github.com/tektronix/keithley/blob/main/Instrument_Examples/Series_2600/2602/ASimpleTest/main.tsp)：循环设置电压、读取电流。示例使用 B 通道，不能原样用于单通道机型。
- [2600B 直流扫描（TSP）](https://github.com/tektronix/keithley/blob/main/Instrument_Examples/Series_2600/Sweeps/KE26XXB_DC_Sweeps.tsp)：对照线性、对数和列表扫描的触发配置及双缓冲区读数。扫描由仪器执行，与本项目由主机逐点控制不同。
- [2604B / 2614B / 2634B 软件触发（Python）](https://github.com/tektronix/keithley/blob/main/Instrument_Examples/Series_2600/Triggering/Software_trig_26x4B.py)：演示用 `*TRG` 启动列表扫描。厂商注明这只是片段，未建立 PyVISA 等 VISA 会话；示例开启输出后也未显式关断。

## Keysight B2900（厂商工具入口）

- [B2900A Quick IV](https://www.keysight.com/my/en/lib/software-detail/computer-software/keysight-b2900a-quick-iv-measurement-software-2056828.html?jmpid=zzfindquickiv)：图形化测量工具，可用于对照 I–V 曲线和时序读数，不是 SCPI 源码。功能依据厂商资料 5991-3634，链接出自 7122-1082.EN 第 3 页。
- [B2900 系列驱动与软件支持](https://www.keysight.com/us/en/support/key-34678/b2900-series-precision-source-measure-units-smu.html#drivers)：链接出自厂商 B2900B FPGA 更新说明第 3 页。请按具体型号和固件版本核对适用性。

上述两个 Keysight 网址已与厂商原文核对，但本次访问均返回 HTTP 403，未能确认当前下载项或示例代码。

仅作阅读参考，未连接仪器或运行示例。上机前应核对接线、通道、量程及限流／限压，并确保取消或异常时关闭输出。
