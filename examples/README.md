<!--
SPDX-FileCopyrightText: 2026 littleBlack2003
SPDX-License-Identifier: Apache-2.0
-->

# 示例配置

本目录的项目自有示例按根目录 Apache-2.0 许可证发布，原作者为 littleBlack2003；再分发时遵守 LICENSE 和 NOTICE 的相关要求。

`pv-2400.json`、`pv-2602B.json`、`pv-B2902B.json` 用于 `--pv-config` 填充界面。顶层 `channel` 为通道编号，例如 2602B 的 `2` 表示 B，B2902B 的 `2` 表示 CH2。缺省为 `1`。VISA 地址须在使用前替换；点击连接会操作真实仪器。端口号、量程、限流和其他参数是演示值，需按实际设备核对；载入配置不会自动连接或扫描。
