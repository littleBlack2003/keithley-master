// SPDX-FileCopyrightText: 2026 littleBlack2003
// SPDX-License-Identifier: Apache-2.0

namespace KeithleyMaster;

public static class WiringPolarity
{
    public static int Sign(string polarity) => polarity switch
    {
        "normal" => 1,
        "reversed" => -1,
        _ => throw new ArgumentException("请选择正接或反接")
    };

    public static string Name(string polarity) => polarity == "reversed" ? "反接" : "正接";
}
