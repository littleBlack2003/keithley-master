// SPDX-FileCopyrightText: 2026 littleBlack2003
// SPDX-License-Identifier: Apache-2.0

using System.Text.Json;
using KeithleyMaster;

int passed = 0;
void Assert(bool condition, string message) { if (!condition) throw new Exception(message); }
void Near(double? a, double b) => Assert(a.HasValue && Math.Abs(a.Value - b) < 1e-9, $"Expected {b}, got {a}");
var root = Path.GetFullPath(Path.Combine(AppContext.BaseDirectory, "../../../../../"));
var fixtures = Path.Combine(root, "tests/fixtures");
var normal = MeasurementCsv.Read(Path.Combine(fixtures, "pv-normal.csv"));
var reversed = MeasurementCsv.Read(Path.Combine(fixtures, "pv-reversed.csv"));
Assert(!normal.Settings.fourWire && !reversed.Settings.fourWire, "Legacy CSV must default to local sense"); passed++;
Assert(normal.Mode == "simulation" && normal.Subtitle.Contains("历史模拟数据"), "Legacy data mislabeled as hardware"); passed++;
var acquired = new MeasurementRun { Settings = normal.Settings, Points = [] };
Assert(acquired.Mode == "hardware" && !JsonSerializer.Serialize(acquired.Settings).Contains("simulatedDevicePolarity"), "Invalid new measurement defaults"); passed++;
foreach (var option in new[] { "{\"mode\":\"simulation\"}", "{\"simulation\":true}", "{\"address\":\"SIMULATION\"}",
    "{\"settings\":{\"simulatedDevicePolarity\":\"normal\"}}", "{\"settings\":{\"Simulation\":true}}",
    "{\"transport\":\"sim\"}", "{\"serial\":{\"port\":\"DEMO\"}}" })
{
    using var doc = JsonDocument.Parse(option);
    bool blocked = false;
    try { ScanSettings.RequireHardwareConfig(doc.RootElement); } catch (ArgumentException) { blocked = true; }
    Assert(blocked, "Accepted non-hardware configuration: " + option); passed++;
}
foreach (var path in Directory.GetFiles(Path.Combine(root, "examples"), "pv-*.json"))
{
    using var doc = JsonDocument.Parse(File.ReadAllText(path));
    ScanSettings.RequireHardwareConfig(doc.RootElement); passed++;
}
Assert(normal.PointCount == 141 && normal.Sign == 1 && normal.Analysis?.MppCaptured == true, "Normal synthetic data import failed"); passed++;
Assert(reversed.PointCount == 141 && reversed.Sign == -1 && reversed.Analysis?.DetectedPolarity == "reversed", "Reverse synthetic data import failed"); passed++;
Assert(normal.Analysis?.EfficiencyPercent == null && reversed.Analysis?.JscMaCm2 == null, "Unknown inputs were invented"); passed++;
Assert(reversed.Analysis?.VocVoltsSigned < 0 && reversed.Analysis.IscAmpsSigned > 0 && reversed.Points.Any(p => p.SourceVoltage < -1), "Raw polarity lost"); passed++;
var before = normal.Analysis;
reversed.Parameters = new(.1, 100); reversed.RefreshAnalysis();
Assert(normal.Analysis == before && normal.Parameters.AreaCm2 == null && reversed.Analysis?.EfficiencyPercent > 0, "Run parameters leaked between rows"); passed++;
Near(normal.IscMilliAmpsValue, Math.Abs(normal.Analysis!.IscAmpsSigned!.Value) * 1000); passed++;
var temp = Path.Combine(root, "verification-workbench/checks"); Directory.CreateDirectory(temp);
var lines = File.ReadAllLines(Path.Combine(fixtures, "pv-normal.csv"));
Assert(normal.Channel == 1 && reversed.Channel == 1, "Legacy CSV must default to the first channel"); passed++;
var unmarked = lines.ToArray();
unmarked[1] = unmarked[1].Replace("\"mode\":\"simulation\",", "");
var unknown = Path.Combine(temp, "unknown.csv"); File.WriteAllLines(unknown, unmarked);
Assert(MeasurementCsv.Read(unknown).Mode == "unknown", "Missing data source mislabeled as hardware"); passed++;
foreach (var model in new[] { "2602B", "B2902B" })
{
    var copy = lines.ToArray();
    var metadata = System.Text.Json.Nodes.JsonNode.Parse(copy[1][2..])!;
    metadata["model"] = model; metadata["channel"] = 2;
    copy[1] = "# " + metadata.ToJsonString();
    var path = Path.Combine(temp, model + ".csv"); File.WriteAllLines(path, copy);
    var imported = MeasurementCsv.Read(path);
    Assert(imported.Model == model && imported.Channel == 2 && imported.Subtitle.StartsWith(model + (model == "2602B" ? " · B" : " · CH2")), "Channel lost in history"); passed++;
}
foreach (var kind in new[] { "header", "nan", "status", "time", "channel" })
{
    var bad = lines.ToArray();
    if (kind == "channel") bad[1] = "# {\"channel\":3," + bad[1][3..];
    else if (kind == "header") bad[2] = bad[2].Replace("Voltage_V", "UnknownVoltage");
    else
    {
        var values = bad[3].Split(',');
        if (kind == "nan") values[3] = "NaN";
        if (kind == "status") values[6] = "yes";
        if (kind == "time") values[0] = "not-a-date";
        bad[3] = string.Join(',', values);
    }
    var file = Path.Combine(temp, kind + ".csv"); File.WriteAllLines(file, bad);
    bool rejected = false; try { MeasurementCsv.Read(file); } catch { rejected = true; }
    Assert(rejected, "Malformed CSV accepted: " + kind); passed++;
}
bool summaryRejected = false;
try { MeasurementCsv.Read(Path.Combine(fixtures, "pv-summary.csv")); } catch (InvalidDataException) { summaryRejected = true; }
Assert(summaryRejected, "Parameter summary was treated as raw data"); passed++;
Console.WriteLine($"PASS: {passed} CSV/history checks; synthetic normal/reversed data, units, independent calculation and malformed-input rejection.");
