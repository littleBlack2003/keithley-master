// SPDX-FileCopyrightText: 2026 littleBlack2003
// SPDX-License-Identifier: Apache-2.0

using System.Text.Json;
using KeithleyMaster;

var failures = new List<string>(); int checks = 0;
void Check(string name, Action test)
{
    try { test(); checks++; Console.WriteLine("PASS: " + name); }
    catch (Exception e) { failures.Add(name + ": " + e.Message); Console.Error.WriteLine("FAIL: " + name + ": " + e.Message); }
}
void Assert(bool condition, string message = "Assertion failed") { if (!condition) throw new Exception(message); }
void Near(double? actual, double expected, double tolerance = 1e-10)
{
    Assert(actual.HasValue && double.IsFinite(actual.Value) && Math.Abs(actual.Value - expected) <= tolerance, $"Expected {expected}, got {actual}");
}
var parameters = new PhotovoltaicParameters(1, 100);
var linear = Enumerable.Range(-1, 9).Select(i => { double v = i / 10.0; return new MeasurementPoint(v, (v - .6) / 60, i + 1, false, v); }).ToArray();
PhotovoltaicResult Analyze(IEnumerable<MeasurementPoint> data, bool complete = true, bool measured = true) =>
    PhotovoltaicAnalysis.Calculate(data.ToArray(), parameters, complete, measured);
Check("known linear solar cell and SI units", () =>
{
    var r = Analyze(linear);
    Near(r.VocVoltsSigned, .6); Near(r.IscAmpsSigned, -.01); Near(r.PmaxWatts, .0015);
    Near(r.VmpVoltsSigned, .3); Near(r.ImpAmpsSigned, -.005); Near(r.FillFactorPercent, 25);
    Near(r.JscMaCm2, 10); Near(r.EfficiencyPercent, 1.5); Assert(r.MppCaptured);
    Assert(Engineering.Format(-15e-6, "A") == "-15 µA"); Assert(Engineering.Format(3e-9, "W") == "3 nW");
});
Check("reverse electrical polarity preserves generating metrics", () =>
{
    var r = Analyze(linear.Select(p => p with { Voltage = -p.Voltage, Current = -p.Current, SourceVoltage = -p.SourceVoltage }));
    Near(r.VocVoltsSigned, -.6); Near(r.IscAmpsSigned, .01); Near(r.PmaxWatts, .0015); Near(r.FillFactorPercent, 25);
    Assert(r.DetectedPolarity == "reversed");
});
Check("explicit reversed mode validates negative-V positive-I power generation", () =>
{
    var points = linear.Select(p => p with { Voltage = -p.Voltage, Current = -p.Current, SourceVoltage = -p.SourceVoltage }).ToArray();
    var r = PhotovoltaicAnalysis.Calculate(points, parameters, expectedPolarity: "reversed");
    Near(r.FillFactorPercent, 25); Near(r.EfficiencyPercent, 1.5); Assert(r.MppCaptured);
    var wrong = PhotovoltaicAnalysis.Calculate(points, parameters, expectedPolarity: "normal");
    Assert(!wrong.MppCaptured && wrong.FillFactorPercent == null && wrong.EfficiencyPercent == null);
    Assert(wrong.Warnings.Any(w => w.Contains("所选模式相反")));
});
Check("normal data with reversed selection does not pass quality validation", () =>
{
    var r = PhotovoltaicAnalysis.Calculate(linear, parameters, expectedPolarity: "reversed");
    Assert(r.DetectedPolarity == "normal" && r.FillFactorPercent == null && !r.MppCaptured);
});
Check("reversed clipped Isc is unavailable", () =>
{
    var points = linear.Select(p => p with { Voltage = -p.Voltage, Current = -p.Current, SourceVoltage = -p.SourceVoltage, Compliance = p.Voltage == 0 }).ToArray();
    var r = PhotovoltaicAnalysis.Calculate(points, parameters, expectedPolarity: "reversed");
    Assert(r.IscAmpsSigned == null && r.FillFactorPercent == null && r.EfficiencyPercent == null);
});
Check("reverse wiring still requires the negative-V open circuit bracket", () =>
{
    var points = linear.Where(p => p.Voltage <= .4).Select(p => p with { Voltage = -p.Voltage, Current = -p.Current, SourceVoltage = -p.SourceVoltage }).ToArray();
    var r = PhotovoltaicAnalysis.Calculate(points, parameters, expectedPolarity: "reversed");
    Assert(r.VocVoltsSigned == null && r.FillFactorPercent == null && !r.MppCaptured);
});
Check("descending sweep supported", () => Near(Analyze(linear.Reverse()).FillFactorPercent, 25));
Check("duplicate voltages safely averaged", () => Near(Analyze(linear.SelectMany(p => new[] { p, p })).FillFactorPercent, 25));
Check("bracketed zero voltage interpolation", () => Near(Analyze(linear.Where(p => p.Voltage != 0)).IscAmpsSigned, -.01));
Check("unbracketed Isc is absent, no extrapolation", () =>
{
    var r = Analyze(linear.Where(p => p.Voltage > 0));
    Assert(r.IscAmpsSigned == null && r.FillFactorPercent == null && r.EfficiencyPercent == null); Near(r.VocVoltsSigned, .6);
});
Check("unbracketed Voc and global MPP are absent", () =>
{
    var r = Analyze(linear.Where(p => p.Voltage <= .4));
    Assert(r.VocVoltsSigned == null && !r.MppCaptured && r.FillFactorPercent == null && r.EfficiencyPercent == null);
});
Check("dark diode absorption is not generated power", () =>
{
    var r = Analyze(linear.Select(p => p with { Current = p.Voltage * .01 }));
    Near(r.PmaxWatts, 0); Assert(r.FillFactorPercent == null && r.EfficiencyPercent == null);
});
Check("zero current plateau gives no spurious Voc or FF", () =>
{
    var r = Analyze(linear.Select(p => p with { Current = 0 }));
    Assert(r.VocVoltsSigned == null && r.FillFactorPercent == null && r.EfficiencyPercent == null);
});
Check("multiple current zero crossings rejected", () =>
{
    double[] currents = [-.01, -.008, .003, -.003, .004, .01];
    var r = Analyze(currents.Select((i, k) => new MeasurementPoint(k / 10.0, i, k, false)));
    Assert(r.VocVoltsSigned == null && r.FillFactorPercent == null);
});
Check("partial scan cannot claim FF or efficiency", () =>
{
    var r = Analyze(linear, false); Assert(r.PmaxWatts > 0 && !r.MppCaptured && r.FillFactorPercent == null && r.EfficiencyPercent == null);
});
Check("nominal source voltage cannot claim FF or efficiency", () => Assert(Analyze(linear, measured:false).FillFactorPercent == null));
Check("missing compliance status cannot claim FF or efficiency", () => Assert(Analyze(linear.Select(p => p with { Compliance = null })).EfficiencyPercent == null));
Check("compliance within generating region blocks performance metrics", () =>
{
    var r = Analyze(linear.Select(p => p.Voltage == .3 ? p with { Compliance = true } : p));
    Assert(r.CurrentLimited && r.FillFactorPercent == null && r.EfficiencyPercent == null);
});
Check("clipped short circuit is never reported as Isc", () =>
{
    var r = Analyze(linear.Select(p => p.Voltage == 0 ? p with { Compliance = true } : p));
    Assert(r.IscAmpsSigned == null && r.JscMaCm2 == null && r.FillFactorPercent == null);
});
Check("compliance beyond Voc does not invalidate measured generating region", () =>
{
    var r = Analyze(linear.Select(p => p.Voltage == .7 ? p with { Compliance = true } : p));
    Assert(r.CurrentLimited); Near(r.FillFactorPercent, 25); Near(r.EfficiencyPercent, 1.5);
});
Check("backtracking scan blocks FF", () => Assert(Analyze(linear.Concat(linear.Reverse())).FillFactorPercent == null));
Check("unstable measured generating voltage blocks FF even with monotonic commands", () =>
{
    var r = Analyze(linear.Select(p => p.Voltage == .3 ? p with { Voltage = .15, Current = (.15 - .6) / 60 } : p));
    Assert(r.FillFactorPercent == null);
});
Check("unknown area and light are not assumed", () =>
{
    var r = PhotovoltaicAnalysis.Calculate(linear, new());
    Assert(r.JscMaCm2 == null && r.EfficiencyPercent == null); Near(r.FillFactorPercent, 25);
});
Check("area alone calculates Jsc but no efficiency", () =>
{
    var r = PhotovoltaicAnalysis.Calculate(linear, new(.5)); Near(r.JscMaCm2, 20); Assert(r.EfficiencyPercent == null);
});
Check("invalid area or light rejected", () =>
{
    foreach (var p in new[] { new PhotovoltaicParameters(0, 100), new(-1, 100), new(1, double.NaN), new(double.PositiveInfinity, 1) })
    { bool rejected = false; try { PhotovoltaicAnalysis.Calculate(linear, p); } catch (ArgumentOutOfRangeException) { rejected = true; } Assert(rejected); }
});
Check("invalid or overloaded electrical readings rejected", () =>
{
    foreach (double value in new[] { double.NaN, double.PositiveInfinity, 9.91e37 })
    { var r = Analyze(linear.Select((p, k) => k == 3 ? p with { Current = value } : p)); Assert(r.PmaxWatts == null && r.FillFactorPercent == null); }
});
Check("tiny area cannot produce infinity or impossible efficiency", () =>
{
    var r = PhotovoltaicAnalysis.Calculate(linear, new(double.Epsilon, double.Epsilon));
    Assert(r.JscMaCm2 == null && r.EfficiencyPercent == null);
    JsonSerializer.Serialize(r);
});
Check("too few points return unavailable", () => Assert(Analyze(linear.Take(2)).PmaxWatts == null));

if (args.Length > 0)
{
    Check("real driver dataset regression", () =>
    {
        using var doc = JsonDocument.Parse(File.ReadAllText(args[0]));
        var points = doc.RootElement.GetProperty("events").EnumerateArray().Where(e => e.GetProperty("type").GetString() == "point")
            .Select(e => new MeasurementPoint(e.GetProperty("voltage").GetDouble(), e.GetProperty("current").GetDouble(),
                e.GetProperty("timestamp").GetDouble(), e.GetProperty("compliance").GetBoolean(), e.GetProperty("sourceVoltage").GetDouble(),
                e.GetProperty("status").ValueKind == JsonValueKind.Number ? e.GetProperty("status").GetInt32() : null)).ToArray();
        var result = PhotovoltaicAnalysis.Calculate(points, new());
        Assert(points.Length == 141); Assert(result.VocVoltsSigned is > 0 and < 1.2);
        Assert(result.IscAmpsSigned is < 0 && result.PmaxWatts is > 0 && result.FillFactorPercent is > 0 and < 100);
        Assert(result.EfficiencyPercent == null && result.JscMaCm2 == null);
        Console.WriteLine(JsonSerializer.Serialize(result));
        if (args.Length > 1) File.WriteAllText(args[1], JsonSerializer.Serialize(result, new JsonSerializerOptions { WriteIndented = true }));
    });
}
Console.WriteLine($"{checks} checks passed; {failures.Count} failed.");
return failures.Count == 0 ? 0 : 1;
