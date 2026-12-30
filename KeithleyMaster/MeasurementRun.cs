// SPDX-FileCopyrightText: 2026 littleBlack2003
// SPDX-License-Identifier: Apache-2.0

using System.ComponentModel;
using System.Globalization;
using System.IO;
using System.Text.Json;
using Microsoft.VisualBasic.FileIO;

namespace KeithleyMaster;

public sealed class MeasurementRun : INotifyPropertyChanged
{
    private string name = "测量";
    private bool isVisible = true;
    public string Name { get => name; set { name = string.IsNullOrWhiteSpace(value) ? "测量" : value.Trim(); Changed(nameof(Name)); } }
    public bool IsVisible { get => isVisible; set { isVisible = value; Changed(nameof(IsVisible)); } }
    public string ColorHex { get; set; } = "#1869B8";
    public required ScanSettings Settings { get; init; }
    public required IReadOnlyList<MeasurementPoint> Points { get; init; }
    public string Identity { get; init; } = "";
    public string Address { get; init; } = "";
    public string Model { get; init; } = "2450";
    public int Channel { get; init; } = 1;
    // Only imported CSV files can have a non-hardware origin. Never relabel them as measurements.
    public string Mode { get; init; } = "hardware";
    private string Origin => Mode switch { "hardware" => "真机", "simulation" => "历史模拟数据", _ => "来源未知" };
    public SerialSettings? Serial { get; init; }
    public string Outcome { get; init; } = "completed";
    public bool OutputOff { get; init; }
    public bool MeasuredVoltage { get; init; }
    public PhotovoltaicParameters Parameters { get; set; } = new();
    public PhotovoltaicResult? Analysis { get; set; }
    public string FilePath { get; set; } = "";
    public bool BackupSaved { get; set; }
    public int PointCount => Points.Count;
    public int Sign => WiringPolarity.Sign(Settings.polarity);
    public static string DeviceName(string model, int channel) => model is "2400" or "2450" ? model :
        model.StartsWith("26", StringComparison.Ordinal) ? $"{model} · {(channel == 2 ? "B" : "A")}" : $"{model} · CH{channel}";
    public string Subtitle => $"{DeviceName(Model, Channel)} · {Origin} · {WiringPolarity.Name(Settings.polarity)} · {PointCount} 点 · {Status}";
    public string SenseMode => Settings.fourWire ? "四线" : "两线";
    public string TaskSummary => (Model is "2400" or "2450" ? "" : DeviceName(Model, Channel) + " · ") +
        (Mode == "hardware" ? "" : Origin + " · ") + $"{Status} · {SenseMode} · {PointCount} 点";
    public string Status => Outcome switch { "completed" => "完成", "cancelled" => "已停止", "fault" => "故障", _ => Outcome };
    private static string F(double? number, double scale = 1) => number is { } v ? (Math.Abs(v) * scale).ToString("0.######", CultureInfo.InvariantCulture) : "—";
    public string IscMilliAmps => F(Analysis?.IscAmpsSigned, 1000);
    public string VocVolts => F(Analysis?.VocVoltsSigned);
    public string PmaxMilliWatts => F(Analysis?.PmaxWatts, 1000);
    public string ImpMilliAmps => F(Analysis?.ImpAmpsSigned, 1000);
    public string VmpVolts => F(Analysis?.VmpVoltsSigned);
    public string FillFactor => F(Analysis?.FillFactorPercent);
    public string Efficiency => F(Analysis?.EfficiencyPercent);
    public string Jsc => F(Analysis?.JscMaCm2);
    public double? IscMilliAmpsValue => Analysis?.IscAmpsSigned is { } v ? Math.Abs(v) * 1000 : null;
    public double? VocVoltsValue => Analysis?.VocVoltsSigned is { } v ? Math.Abs(v) : null;
    public double? PmaxMilliWattsValue => Analysis?.PmaxWatts * 1000;
    public double? ImpMilliAmpsValue => Analysis?.ImpAmpsSigned is { } v ? Math.Abs(v) * 1000 : null;
    public double? VmpVoltsValue => Analysis?.VmpVoltsSigned is { } v ? Math.Abs(v) : null;
    public double? FillFactorValue => Analysis?.FillFactorPercent;
    public double? EfficiencyValue => Analysis?.EfficiencyPercent;
    public double? JscValue => Analysis?.JscMaCm2;
    public int PointCountValue => PointCount;
    public string SubtitleValue => Subtitle;
    public void RefreshAnalysis()
    {
        Analysis = Settings.photovoltaic ? PhotovoltaicAnalysis.Calculate(Points, Parameters,
            Outcome == "completed" && OutputOff, MeasuredVoltage, Settings.polarity) : null;
        Changed("");
    }
    public event PropertyChangedEventHandler? PropertyChanged;
    private void Changed(string property) => PropertyChanged?.Invoke(this, new(property));
}

public static class MeasurementCsv
{
    public static MeasurementRun Read(string path)
    {
        if (new FileInfo(path).Length > 32 * 1024 * 1024) throw new InvalidDataException("CSV 文件过大，请选择软件导出的单次测量数据");
        using var reader = new StreamReader(path);
        var schema = reader.ReadLine() ?? "";
        var metadata = reader.ReadLine() ?? "";
        if (!schema.StartsWith("# Keithley Master WPF; schema=") || !metadata.StartsWith("# "))
            throw new InvalidDataException("请选择 Keithley Master 导出的测量 CSV，不是参数汇总文件");
        using var doc = JsonDocument.Parse(metadata[2..]);
        var root = doc.RootElement;
        var options = new JsonSerializerOptions { PropertyNameCaseInsensitive = true };
        var settings = root.GetProperty("settings").Deserialize<ScanSettings>(options) ?? throw new InvalidDataException("缺少扫描设置");
        WiringPolarity.Sign(settings.polarity);
        var parameters = new PhotovoltaicParameters();
        if (root.TryGetProperty("photovoltaic", out var pv) && pv.ValueKind == JsonValueKind.Object && pv.TryGetProperty("parameters", out var p))
            parameters = p.Deserialize<PhotovoltaicParameters>(options) ?? new();
        using var parser = new TextFieldParser(reader) { HasFieldsEnclosedInQuotes = true };
        parser.SetDelimiters(",");
        var header = parser.ReadFields() ?? throw new InvalidDataException("缺少数据列");
        var columns = header.Select((name, index) => (name, index)).ToDictionary(p => p.name, p => p.index, StringComparer.OrdinalIgnoreCase);
        foreach (var required in new[] { "TimestampUTC", "Voltage_V", "Current_A" })
            if (!columns.ContainsKey(required)) throw new InvalidDataException("缺少测量数据列：" + required);
        var points = new List<MeasurementPoint>();
        while (!parser.EndOfData)
        {
            var fields = parser.ReadFields(); if (fields == null) continue;
            string Field(string name) => columns.TryGetValue(name, out var index) && index < fields.Length ? fields[index] : "";
            double Number(string name)
            {
                if (!double.TryParse(Field(name), NumberStyles.Float, CultureInfo.InvariantCulture, out var value) || !double.IsFinite(value) || Math.Abs(value) >= 1e30)
                    throw new InvalidDataException("无效的测量数值：" + name);
                return value;
            }
            if (!DateTimeOffset.TryParse(Field("TimestampUTC"), CultureInfo.InvariantCulture, DateTimeStyles.None, out var timestamp))
                throw new InvalidDataException("无效的采样时间");
            var compliance = Field("Compliance");
            if (compliance is not ("" or "0" or "1")) throw new InvalidDataException("无效的限流状态");
            int? status = string.IsNullOrWhiteSpace(Field("Status")) ? null : int.Parse(Field("Status"), CultureInfo.InvariantCulture);
            points.Add(new(Number("Voltage_V"), Number("Current_A"), timestamp.ToUnixTimeMilliseconds(),
                compliance == "" ? null : compliance == "1", Field("SourceVoltage_V") == "" ? null : Number("SourceVoltage_V"), status));
            if (points.Count > 20000) throw new InvalidDataException("单次测量最多导入 20000 点");
        }
        if (points.Count == 0) throw new InvalidDataException("CSV 中没有采样点");
        string Text(string key, string fallback = "") => root.TryGetProperty(key, out var item) && item.ValueKind == JsonValueKind.String ? item.GetString() ?? fallback : fallback;
        var channel = root.TryGetProperty("channel", out var ch) ? ch.GetInt32() : 1;
        if (channel is not (1 or 2)) throw new InvalidDataException("无效的测量通道");
        var run = new MeasurementRun
        {
            Name = Text("name", $"{(settings.photovoltaic ? "PV" : "IV")} · {DateTimeOffset.FromUnixTimeMilliseconds((long)points[0].Timestamp).LocalDateTime:MM/dd HH:mm:ss} · {WiringPolarity.Name(settings.polarity)}"), Settings = settings, Points = points.ToArray(),
            Identity = Text("identity"), Address = Text("address"), Model = Text("model", "2450"), Channel = channel, Mode = Text("mode", "unknown"),
            Outcome = Text("outcome", "imported"), OutputOff = root.TryGetProperty("outputOff", out var off) && off.ValueKind == JsonValueKind.True,
            MeasuredVoltage = Text("voltageKind") == "measured", Parameters = parameters, FilePath = Path.GetFullPath(path),
            Serial = root.TryGetProperty("serial", out var serial) && serial.ValueKind == JsonValueKind.Object ? serial.Deserialize<SerialSettings>(options) : null
        };
        run.RefreshAnalysis();
        return run;
    }
}
