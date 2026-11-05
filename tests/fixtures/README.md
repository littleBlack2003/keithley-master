<!--
SPDX-FileCopyrightText: 2026 littleBlack2003
SPDX-License-Identifier: Apache-2.0
-->

# 合成测试数据

本目录由 `python tests/generate-fixtures.py` 生成，不来自真实仪器、器件或实验。

- `pv-normal.csv`：正常接线，141 点，器件方向 −0.2～1.2 V。
- `pv-reversed.csv`：相同模型的反接坐标，保留负电压、正电流的发电象限。
- `pv-summary.csv`：仅含参数的汇总文件，用于验证导入器拒绝将汇总当作原始数据。

解析模型为 `I = (V − 0.6) / 60`，源表输出关闭标记和电压实测标记在此仅模拟真实 CSV 格式，不代表执行过测量。解析结果为 Voc = 0.6 V、|Isc| = 10 mA、Pmax = 1.5 mW、Vmp = 0.3 V、|Imp| = 5 mA、FF = 25%。面积、光强未知，因此无 Jsc / 效率。

CSV 可以在界面中导入或由 `--review-csv` 只读查看。它们不是实际器件模型，也不是可以直接用于真机的扫描推荐值。
