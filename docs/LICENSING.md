<!--
SPDX-FileCopyrightText: 2026 littleBlack2003
SPDX-License-Identifier: Apache-2.0
-->

# 许可证与作者署名

## 当前版本

自 **1.4.2** 起，项目自有源码、文档与合成样例采用未经修改的 **Apache License 2.0**。原作者署名为 **littleBlack2003**，写在根目录 [NOTICE](../NOTICE)、源码版权头、程序集版权信息和“帮助 → 关于”中。

选择这一方案是为了明确保留项目来源和署名，同时继续允许开源及商业使用。Apache-2.0 第 4 条规定的再分发条件包括：

1. 向接收者提供许可证。
2. 对修改过的文件作显著修改说明。
3. 在分发的衍生源码中保留适用的版权和署名等声明。
4. 当原项目包含 NOTICE 时，在衍生分发的 NOTICE、随附源码 / 文档或通常的第三方告知界面等规定位置之一，保留与所含部分相关的署名内容。

NOTICE 只记录署名和来源，不修改或增加 Apache-2.0 条款。贡献者可以为自己的修改增加版权声明。上述要求不意味着所有衍生软件必须在主界面、启动画面或广告中显示原作者，也不能保证无人违规删除署名；请以 [许可证原文](../LICENSE) 为准。

## 已发布的 MIT 版本

1.4.1 的公开提交 [`efa9eca6e978ab96d9c03979521d87b0ebd01d6b`](https://github.com/littleBlack2003/keithley-master/commit/efa9eca6e978ab96d9c03979521d87b0ebd01d6b) 按 MIT 许可证发布。原文保存在 [MIT-1.4.1.txt](../licenses/MIT-1.4.1.txt)，仅作旧版许可归档，并非为当前版本提供 MIT / Apache 二选一授权。

此次更改适用于当前及后续版本，不撤回已经授予旧版接收者的 MIT 权利。旧版 MIT 也要求在软件的副本或实质部分中保留其版权与许可声明。仓库保留原有提交历史，不通过改写历史掩盖旧版授权。

## 分发与第三方内容

`build.ps1` 将 LICENSE、NOTICE、第三方说明和对应许可文件复制到应用目录；绿色包及本地安装包据此包含这些文件。公开 CI 检查源码署名和分发文件是否齐全。

Python、.NET、PyVISA、PySerial、typing_extensions 和其他第三方材料按各自许可证保留原有版权。项目作者的署名不表示对这些组件主张作者身份。NI 安装介质也不因此改为 Apache-2.0 授权。

参考：[Apache-2.0 第 4 条](https://www.apache.org/licenses/LICENSE-2.0)、[MIT 原文](https://opensource.org/license/mit)、[GitHub 开源许可变更说明](https://opensource.guide/legal/#what-if-i-want-to-change-the-license-of-my-project)。
