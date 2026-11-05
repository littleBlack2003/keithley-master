namespace KeithleyMaster;
public record MeasurementPoint(double Voltage, double Current, double Timestamp, bool? Compliance = null,
    double? SourceVoltage = null, int? Status = null);
