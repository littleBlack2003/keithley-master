// SPDX-FileCopyrightText: 2026 littleBlack2003
// SPDX-License-Identifier: Apache-2.0

namespace KeithleyMaster;

public record PhotovoltaicParameters(double? AreaCm2 = null, double? IrradianceMwCm2 = null);
public record PhotovoltaicResult(
    int PointCount, double? VocVoltsSigned, double? IscAmpsSigned,
    double? PmaxWatts, double? VmpVoltsSigned, double? ImpAmpsSigned,
    double? FillFactorPercent, double? JscMaCm2, double? EfficiencyPercent,
    bool CompleteScan, bool MppCaptured, bool CurrentLimited, IReadOnlyList<string> Warnings, string DetectedPolarity = "unknown");

public static class PhotovoltaicAnalysis
{
    // Passive SMU sign convention: positive V and negative I deliver power.
    // Zero crossings are interpolated only inside measured brackets. MPP is
    // the largest sampled generating power, with no extrapolation or fitting.
    public static PhotovoltaicResult Calculate(IReadOnlyList<MeasurementPoint> source,
        PhotovoltaicParameters parameters, bool completeScan = true, bool measuredVoltage = true, string expectedPolarity = "auto")
    {
        if (expectedPolarity is not ("auto" or "normal" or "reversed")) throw new ArgumentException("无效的接线极性");
        foreach (var value in new[] { parameters.AreaCm2, parameters.IrradianceMwCm2 })
            if (value is { } x && (!double.IsFinite(x) || x <= 0))
                throw new ArgumentOutOfRangeException(nameof(parameters), "面积和光强须为正数，未知时留空");
        var warnings = new List<string>();
        bool limited = source.Any(p => p.Compliance == true);
        PhotovoltaicResult Empty(string reason) => new(source.Count, null, null, null, null, null, null, null, null,
            completeScan, false, limited, new[] { reason });
        if (source.Count < 3) return Empty("至少需要 3 个有效采样点");
        if (source.Any(p => !double.IsFinite(p.Voltage) || !double.IsFinite(p.Current) || Math.Abs(p.Current) >= 1e30 || Math.Abs(p.Voltage) >= 1e30 ||
            p.SourceVoltage is { } setpoint && !double.IsFinite(setpoint)))
            return Empty("包含无效或过量程读数，无法计算光伏参数");
        if (!completeScan) warnings.Add("扫描尚未完整结束，结果为已测部分的暂定值");
        if (!measuredVoltage) warnings.Add("使用源设定电压，未取得实测电压；FF 和效率不可用");
        bool statusKnown = source.All(p => p.Compliance.HasValue);
        if (!statusKnown) warnings.Add("缺少限流状态，FF 和效率不可用");

        // Repeated readings at the same voltage are averaged, never divided by dV=0.
        var data = source.GroupBy(p => p.Voltage).Select(g => new MeasurementPoint(g.Key,
            g.Average(p => p.Current), g.First().Timestamp, g.Any(p => p.Compliance == true)))
            .OrderBy(p => p.Voltage).ToArray();
        if (data.Length < 3) return Empty("有效电压点不足");
        var span = data[^1].Voltage - data[0].Voltage;
        int lastDirection = 0; bool nonMonotonic = false;
        for (int index = 1; index < source.Count; index++)
        {
            var delta = (source[index].SourceVoltage ?? source[index].Voltage) - (source[index - 1].SourceVoltage ?? source[index - 1].Voltage);
            if (Math.Abs(delta) <= Math.Max(1e-12, span * 1e-4)) continue;
            int direction = Math.Sign(delta);
            if (lastDirection != 0 && lastDirection != direction) nonMonotonic = true;
            lastDirection = direction;
        }

        double? isc = null;
        var exactZero = data.FirstOrDefault(p => p.Voltage == 0);
        bool shortCircuitLimited = false;
        if (exactZero != null)
        {
            shortCircuitLimited = exactZero.Compliance == true;
            if (!shortCircuitLimited) isc = exactZero.Current;
        }
        else
            for (int index = 0; index < data.Length - 1; index++)
                if (data[index].Voltage < 0 && data[index + 1].Voltage > 0)
                {
                    var a = data[index]; var b = data[index + 1];
                    shortCircuitLimited = a.Compliance == true || b.Compliance == true;
                    if (!shortCircuitLimited) isc = a.Current + (b.Current - a.Current) * (-a.Voltage) / (b.Voltage - a.Voltage);
                    break;
                }
        if (isc == null) warnings.Add(shortCircuitLimited ? "短路点触发限流，Isc/Jsc 不可用" : "未覆盖 0 V，无法计算 Isc/Jsc");
        var strongest = data.OrderByDescending(p => -p.Voltage * p.Current).First();
        int polarity = isc is { } current && current != 0 ? -Math.Sign(current)
            : -strongest.Voltage * strongest.Current > 0 ? Math.Sign(strongest.Voltage) : 1;
        string detectedPolarity = isc is { } sc && sc != 0 ? sc > 0 ? "reversed" : "normal" : "unknown";
        bool polarityMismatch = expectedPolarity != "auto" && detectedPolarity != "unknown" && expectedPolarity != detectedPolarity;
        if (polarity < 0) warnings.Add("已识别反接光伏输出；参数显示幅值，源表原始电压/电流符号保留在导出中");
        if (polarityMismatch) warnings.Add("短路电流指示的接线极性与所选模式相反，请切换正接/反接后重测；FF 和效率不可用");
        var branch = data.Where(p => polarity * p.Voltage >= 0).OrderBy(p => polarity * p.Voltage).ToList();
        if (isc != null && branch.All(p => p.Voltage != 0)) branch.Insert(0, new(0, isc.Value, 0));
        var roots = new List<double>();
        for (int index = 0; index < branch.Count - 1; index++)
        {
            var a = branch[index]; var b = branch[index + 1];
            var ia = -polarity * a.Current; var ib = -polarity * b.Current;
            if (a.Voltage != 0 && ia == 0 && (index == 0 || branch[index - 1].Current != 0)) roots.Add(a.Voltage);
            if (ia * ib < 0) roots.Add(a.Voltage - a.Current * (b.Voltage - a.Voltage) / (b.Current - a.Current));
        }
        if (branch.Count > 0 && branch[^1].Voltage != 0 && branch[^1].Current == 0 &&
            (branch.Count == 1 || branch[^2].Current != 0)) roots.Add(branch[^1].Voltage);
        double? voc = roots.Count == 1 && branch.Any(p => -p.Voltage * p.Current > 0) ? roots[0] : null;
        if (roots.Count > 1) warnings.Add("多处电流过零，Voc 不唯一，无法可靠计算 FF/效率");
        else if (voc == null) warnings.Add("未识别唯一开路电压，请使扫描覆盖电流零点");
        if (branch.Zip(branch.Skip(1)).Any(pair => pair.First.Current == 0 && pair.Second.Current == 0))
        {
            voc = null; warnings.Add("存在零电流平台，Voc 不唯一");
        }
        bool generationLimited = shortCircuitLimited || (voc == null ? limited :
            source.Any(p => p.Compliance == true && p.Voltage * polarity >= 0 && Math.Abs(p.Voltage) <= Math.Abs(voc.Value)));
        if (voc is { } openVoltage)
        {
            var region = source.Where(p => p.Compliance != true && p.Voltage * polarity >= 0 && Math.Abs(p.Voltage) <= Math.Abs(openVoltage)).ToArray();
            lastDirection = 0;
            for (int index = 1; index < region.Length; index++)
            {
                var delta = region[index].Voltage - region[index - 1].Voltage;
                if (Math.Abs(delta) <= Math.Max(1e-12, Math.Abs(openVoltage) * 1e-4)) continue;
                int direction = Math.Sign(delta);
                if (lastDirection != 0 && lastDirection != direction) nonMonotonic = true;
                lastDirection = direction;
            }
        }
        if (nonMonotonic) warnings.Add("扫描电压存在往返或明显波动，请分段测量；FF 和效率不可用");
        if (generationLimited) warnings.Add("光伏发电区触发限流/量程限制，FF 和效率不可用");
        else if (limited) warnings.Add("发电区外触发限流；该区不参与光伏最大功率和 FF 计算");
        var generating = data.Where(p => p.Voltage * polarity >= 0 && -p.Voltage * p.Current > 0 &&
            (voc == null || Math.Abs(p.Voltage) <= Math.Abs(voc.Value))).ToArray();
        var peak = generating.OrderByDescending(p => -p.Voltage * p.Current).FirstOrDefault();
        double pmax = peak == null ? 0 : -peak.Voltage * peak.Current;
        if (pmax == 0) warnings.Add("未观察到向外输出的正功率，请检查照明、接线及扫描范围");
        bool captured = completeScan && measuredVoltage && !generationLimited && statusKnown && !nonMonotonic && !polarityMismatch &&
            isc is { } iscv && iscv != 0 && voc is { } vocv && vocv != 0 && peak != null;
        if (!captured && peak != null) warnings.Add("Pmax 为已测范围内观测值，尚不能确认全范围最大功率");
        double? ff = captured ? 100 * pmax / Math.Abs(voc!.Value * isc!.Value) : null;
        if (ff is { } fill && (!double.IsFinite(fill) || fill > 100 + 1e-6))
        {
            ff = null; captured = false; warnings.Add("FF 超过 100%，请检查噪声、迟滞或接线；效率不可用");
        }
        double? jsc = isc.HasValue && parameters.AreaCm2.HasValue ? Math.Abs(isc.Value) * 1000 / parameters.AreaCm2.Value : null;
        if (jsc is { } density && !double.IsFinite(density)) { jsc = null; warnings.Add("面积过小，Jsc 无法计算，请核对单位"); }
        double? efficiency = captured && parameters.AreaCm2.HasValue && parameters.IrradianceMwCm2.HasValue
            ? 100 * pmax / (parameters.AreaCm2.Value * parameters.IrradianceMwCm2.Value / 1000) : null;
        if (!parameters.AreaCm2.HasValue || !parameters.IrradianceMwCm2.HasValue)
            warnings.Add("效率需要有效受光面积和入射光强，未知参数请留空");
        if (efficiency is { } eta && (!double.IsFinite(eta) || eta > 100))
        {
            efficiency = null; warnings.Add("计算效率超过 100%，请核对面积、光强和电流单位");
        }
        return new(source.Count, voc, isc, pmax, peak?.Voltage, peak?.Current, ff, jsc, efficiency,
            completeScan, captured, limited, warnings, detectedPolarity);
    }
}
