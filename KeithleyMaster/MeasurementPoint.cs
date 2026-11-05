// SPDX-FileCopyrightText: 2026 littleBlack2003
// SPDX-License-Identifier: Apache-2.0

namespace KeithleyMaster;
public record MeasurementPoint(double Voltage, double Current, double Timestamp, bool? Compliance = null,
    double? SourceVoltage = null, int? Status = null);
