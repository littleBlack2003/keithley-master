// SPDX-FileCopyrightText: 2026 littleBlack2003
// SPDX-License-Identifier: Apache-2.0

namespace KeithleyMaster;

public record ScanSettings(double startV, double stopV, double stepV, double complianceI, double delayMs, string runId,
    bool photovoltaic = false, string polarity = "normal", string? simulatedDevicePolarity = null, bool fourWire = false);
public record SerialSettings(string port, int baudRate, int dataBits, string parity, int stopBits, string flowControl, string terminator);
