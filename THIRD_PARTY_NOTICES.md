<!--
SPDX-FileCopyrightText: 2026 littleBlack2003
SPDX-License-Identifier: Apache-2.0
-->

# 第三方组件

根目录的 Apache-2.0 许可证和 NOTICE 署名声明仅适用于项目自有内容，不会替换以下组件的许可证或将其作者署名改为项目作者。

| 组件 | 用途 | 许可证 / 官方说明 |
| --- | --- | --- |
| [.NET / WPF](https://github.com/dotnet/wpf) | Windows 界面与运行时 | MIT 及运行时的第三方声明 |
| [CPython](https://www.python.org/psf/license/) | 内置 Python 运行时 | PSF License 等；保留 Python LICENSE |
| [PyVISA](https://github.com/pyvisa/pyvisa) | VISA 接口 | MIT |
| [PySerial](https://pyserial.readthedocs.io/en/latest/appendix.html#license) | RS-232 传输 | BSD-3-Clause |
| [typing_extensions](https://github.com/python/typing_extensions) | Python 兼容依赖 | PSF-2.0 |
| [PyInstaller](https://pyinstaller.org/en/stable/license.html) | 构建驱动可执行程序 | GPL-2.0-or-later，含应用打包例外；部分文件 Apache-2.0 |

`build.ps1` 将项目 LICENSE、NOTICE、此说明、Python / .NET 许可和 Python 运行依赖的许可证复制到发布目录；PyInstaller 也保留所收集的包元数据。若增添依赖，请同步更新说明和打包许可证。

`licenses/MIT-1.4.1.txt` 是本项目 1.4.1 的旧版许可归档，不是当前版本的另一个可选许可证；见 [许可历史](docs/LICENSING.md)。

PySerial 3.5 的发布 wheel 未附带完整许可文件，因此仓库在 `licenses/pyserial-LICENSE.txt` 保留其 [v3.5 上游原文](https://github.com/pyserial/pyserial/blob/v3.5/LICENSE.txt)，构建时一并复制。

## VISA 系统驱动

NI-VISA、NI Package Manager、IVI Shared Components、Keysight IO Libraries 等均为第三方系统软件，不属于本项目 Apache-2.0 许可。仓库和公开 CI 产物不包含其安装介质。应从原厂获取，并遵守原厂和相应组件的许可条款；本项目许可证不能授予这些文件的再分发权。

- [NI-VISA 下载](https://www.ni.com/en/support/downloads/drivers/download.ni-visa.html)
- [NI 软件许可协议](https://www.ni.com/en/legal/license.html)

## 名称与参考

Keithley / Tektronix、NI、Enlitech 等名称和商标归相应权利人所有，仅用于兼容性和参考说明。项目不复制第三方品牌标志或产品截图。README 中的界面图由本项目生成，显示合成数据。
