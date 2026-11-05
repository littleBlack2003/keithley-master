// SPDX-FileCopyrightText: 2026 littleBlack2003
// SPDX-License-Identifier: Apache-2.0

using System.Globalization;

namespace KeithleyMaster;

public static class Engineering
{
    public static (double Scale, string Prefix) Units(double magnitude)
    {
        magnitude = Math.Abs(magnitude);
        if (magnitude == 0 || magnitude >= 1) return (1, "");
        if (magnitude >= 1e-3) return (1e3, "m");
        if (magnitude >= 1e-6) return (1e6, "µ");
        if (magnitude >= 1e-9) return (1e9, "n");
        return (1e12, "p");
    }

    public static string Format(double? value, string unit, bool magnitude = false)
    {
        if (value is not { } number || !double.IsFinite(number)) return "—";
        if (magnitude) number = Math.Abs(number);
        var (scale, prefix) = Units(number);
        return (number * scale).ToString("G5", CultureInfo.InvariantCulture) + " " + prefix + unit;
    }
}
