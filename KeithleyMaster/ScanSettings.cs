// SPDX-FileCopyrightText: 2026 littleBlack2003
// SPDX-License-Identifier: Apache-2.0

using System.Text.Json;

namespace KeithleyMaster;

public record ScanSettings(double startV, double stopV, double stepV, double complianceI, double delayMs, string runId,
    bool photovoltaic = false, string polarity = "normal", bool fourWire = false)
{
    // Never interpret a retired configuration as authorization for a hardware run.
    public static void RequireHardwareConfig(JsonElement config)
    {
        foreach (var field in config.EnumerateObject())
        {
            var value = field.Value;
            var incompatible = field.Name.Replace("_", "").ToLowerInvariant() switch
            {
                "simulation" or "simulate" or "simulated" or "simulator" or "issimulation" => value.ValueKind != JsonValueKind.False,
                "simulateddevicepolarity" => value.ValueKind != JsonValueKind.Null,
                "mode" => !string.Equals(value.GetString()?.Trim(), "hardware", StringComparison.OrdinalIgnoreCase),
                "address" or "port" or "transport" => System.Text.RegularExpressions.Regex.IsMatch(value.ToString(),
                    @"(?<![a-z])(?:sim(?:ulat\w*)?|demo|mock)(?![a-z])|模拟", System.Text.RegularExpressions.RegexOptions.IgnoreCase | System.Text.RegularExpressions.RegexOptions.CultureInvariant),
                _ => false
            };
            if (incompatible) throw new ArgumentException("此配置不适用于真机测量，未连接仪器。");
            if (value.ValueKind == JsonValueKind.Object) RequireHardwareConfig(value);
        }
    }
}
public record SerialSettings(string port, int baudRate, int dataBits, string parity, int stopBits, string flowControl, string terminator);
