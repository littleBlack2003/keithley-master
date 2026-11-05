// SPDX-FileCopyrightText: 2026 littleBlack2003
// SPDX-License-Identifier: Apache-2.0

using System.Globalization;
using System.Windows;
using System.Windows.Media;

namespace KeithleyMaster;

public record PlotCurve(string Name, IReadOnlyList<MeasurementPoint> Points, Color Color,
    int DeviceSign, double? AreaCm2, PhotovoltaicResult? Analysis);

public sealed class IvPlot : FrameworkElement
{
    public List<MeasurementPoint> Points { get; set; } = [];
    public IReadOnlyList<PlotCurve> OtherCurves { get; set; } = [];
    public bool Power { get; set; }
    public int AxisSign { get; set; } = 1;
    public bool DeviceCoordinates { get; set; } = true;
    public bool FocusPhotovoltaic { get; set; }
    public bool Density { get; set; }
    public bool SemiLog { get; set; }
    public bool ShowPrimary { get; set; } = true;
    public string PrimaryName { get; set; } = "当前测量";
    public Color PrimaryColor { get; set; } = Color.FromRgb(24, 105, 184);
    public double? AreaCm2 { get; set; }
    public PhotovoltaicResult? Analysis { get; set; }
    public int CurveCount => (ShowPrimary && Points.Count > 0 ? 1 : 0) + OtherCurves.Count;

    protected override void OnRender(DrawingContext dc)
    {
        base.OnRender(dc);
        const double left = 78, top = 25;
        var width = ActualWidth - 104; var height = ActualHeight - 74;
        if (width < 40 || height < 40) return;
        var series = new List<PlotCurve>();
        if (ShowPrimary && Points.Count > 0) series.Add(new(PrimaryName, Points, PrimaryColor, AxisSign, AreaCm2, Analysis));
        series.AddRange(OtherCurves);
        if (Density && !Power) series.RemoveAll(s => s.AreaCm2 is not > 0);
        bool logarithmic = SemiLog && !Power;
        int Sign(PlotCurve s) => DeviceCoordinates ? s.DeviceSign : 1;
        double X(PlotCurve s, MeasurementPoint p) => Sign(s) * p.Voltage;
        double Value(PlotCurve s, MeasurementPoint p) => Power ? -p.Voltage * p.Current :
            Sign(s) * p.Current * (Density ? 1000 / s.AreaCm2!.Value : 1);
        var all = series.SelectMany(s => s.Points.Select(p => (Series: s, Point: p, X: X(s, p), Y: Value(s, p))))
            .Where(p => double.IsFinite(p.X) && double.IsFinite(p.Y)).ToArray();
        double xmin = all.Length > 0 ? all.Min(p => p.X) : -.1;
        double xmax = all.Length > 0 ? all.Max(p => p.X) : .8;
        var roots = series.Where(s => s.Analysis?.VocVoltsSigned is { } v && v != 0)
            .Select(s => s.Analysis!.VocVoltsSigned!.Value * Sign(s)).ToArray();
        if (FocusPhotovoltaic && roots.Length > 0)
        {
            var margin = roots.Max(Math.Abs) * .05;
            xmin = Math.Min(0, roots.Min()) - margin; xmax = Math.Max(0, roots.Max()) + margin;
        }
        if (xmax - xmin < 1e-9) { xmin -= .1; xmax += .1; }
        var visible = all.Where(p => p.X >= xmin && p.X <= xmax && (!logarithmic || p.Y != 0)).ToArray();
        double ymin = visible.Length > 0 ? visible.Min(p => logarithmic ? Math.Log10(Math.Abs(p.Y)) : p.Y) : logarithmic ? -9 : -.001;
        double ymax = visible.Length > 0 ? visible.Max(p => logarithmic ? Math.Log10(Math.Abs(p.Y)) : p.Y) : logarithmic ? -3 : .001;
        var (scale, prefix) = logarithmic || Density ? (1.0, "") : Engineering.Units(Math.Max(Math.Abs(ymin), Math.Abs(ymax)));
        if (logarithmic)
        {
            ymin = Math.Floor(ymin); ymax = Math.Ceiling(ymax);
            if (ymax - ymin < 1) { ymin -= 1; ymax += 1; }
        }
        else
        {
            ymin = Math.Min(0, ymin) * scale; ymax = Math.Max(0, ymax) * scale;
            if (ymax - ymin < 1e-9) { ymin -= 1; ymax += 1; }
            var padding = (ymax - ymin) * .08; ymin -= padding; ymax += padding;
        }
        var muted = new SolidColorBrush(Color.FromRgb(83, 107, 122));
        void Text(string value, double x, double y, Brush? brush = null, double size = 11) => dc.DrawText(
            new FormattedText(value, CultureInfo.InvariantCulture, FlowDirection.LeftToRight,
                new Typeface("Microsoft YaHei UI"), size, brush ?? muted, VisualTreeHelper.GetDpi(this).PixelsPerDip), new Point(x, y));
        var gridPen = new Pen(new SolidColorBrush(Color.FromRgb(218, 228, 236)), .7);
        for (int tick = 0; tick <= 6; tick++)
        {
            double x = left + width * tick / 6, y = top + height * tick / 6;
            dc.DrawLine(gridPen, new(x, top), new(x, top + height));
            dc.DrawLine(gridPen, new(left, y), new(left + width, y));
            Text((xmin + (xmax - xmin) * tick / 6).ToString("G4", CultureInfo.InvariantCulture), x - 16, top + height + 9);
            var label = ymax - (ymax - ymin) * tick / 6;
            Text(logarithmic ? "1e" + label.ToString("0.#", CultureInfo.InvariantCulture) : label.ToString("G4", CultureInfo.InvariantCulture), 2, y - 7);
        }
        var unit = Power ? prefix + "W" : Density ? "mA/cm²" : prefix + "A";
        var quantity = Power ? "Pout" : Density ? "J" : "I";
        Text((logarithmic ? "|" + quantity + "|" : quantity) + " / " + unit, 2, 0);
        Text((DeviceCoordinates ? "器件电压" : "源表电压") + " / V", left + width - 99, top + height + 31);
        double Transform(double value) => logarithmic ? Math.Log10(Math.Abs(value)) : value * scale;
        Point Map(double x, double y) => new(left + (x - xmin) / (xmax - xmin) * width,
            top + (ymax - y) / (ymax - ymin) * height);
        var zeroPen = new Pen(new SolidColorBrush(Color.FromRgb(128, 150, 166)), 1);
        if (xmin <= 0 && xmax >= 0) dc.DrawLine(zeroPen, Map(0, ymin), Map(0, ymax));
        if (!logarithmic && ymin <= 0 && ymax >= 0) dc.DrawLine(zeroPen, Map(xmin, 0), Map(xmax, 0));
        if (all.Length == 0)
        {
            Text("等待扫描或导入数据", left + Math.Max(0, width / 2 - 65), top + height / 2, size: 12);
            return;
        }
        dc.PushClip(new RectangleGeometry(new Rect(left - 1, top - 1, width + 2, height + 2)));
        foreach (var s in series.AsEnumerable().Reverse())
        {
            var brush = new SolidColorBrush(s.Color);
            var geometry = new StreamGeometry();
            using (var context = geometry.Open())
            {
                bool started = false;
                foreach (var p in s.Points)
                {
                    double v = X(s, p), value = Value(s, p);
                    if (v < xmin || v > xmax || !double.IsFinite(value) || logarithmic && value == 0) { started = false; continue; }
                    var point = Map(v, Transform(value));
                    if (!started) { context.BeginFigure(point, false, false); started = true; }
                    else context.LineTo(point, true, false);
                }
            }
            dc.DrawGeometry(null, new Pen(brush, s.Name == PrimaryName ? 2 : 1.6), geometry);
        }
        if (ShowPrimary)
        {
            var primary = series.FirstOrDefault();
            if (primary != null)
                foreach (var p in primary.Points.Where(p => p.Compliance == true && X(primary, p) >= xmin && X(primary, p) <= xmax))
                {
                    var value = Value(primary, p);
                    if (!logarithmic || value != 0) dc.DrawEllipse(Brushes.DarkOrange, null, Map(X(primary, p), Transform(value)), 2.5, 2.5);
                }
        }
        dc.Pop();
        if (ShowPrimary && Analysis is { VmpVoltsSigned: { } vm, ImpAmpsSigned: { } im, PmaxWatts: > 0 } && (!Density || AreaCm2 is > 0))
        {
            double v = vm * (DeviceCoordinates ? AxisSign : 1);
            double y = Power ? -vm * im : (DeviceCoordinates ? AxisSign : 1) * im * (Density ? 1000 / AreaCm2!.Value : 1);
            if (v >= xmin && v <= xmax && (!logarithmic || y != 0))
            {
                var p = Map(v, Transform(y));
                dc.DrawEllipse(Brushes.White, new Pen(new SolidColorBrush(PrimaryColor), 1.8), p, 4.5, 4.5);
                Text("MPP", Math.Clamp(p.X + 8, left, left + width - 30), Math.Clamp(p.Y < top + 24 ? p.Y + 9 : p.Y - 19, top, top + height - 16), new SolidColorBrush(PrimaryColor), 10);
            }
        }
        var legends = series.Take(5).ToArray();
        var legendX = Math.Max(left + 10, left + width - 222);
        dc.DrawRoundedRectangle(new SolidColorBrush(Color.FromArgb(242, 249, 252, 253)),
            new Pen(new SolidColorBrush(Color.FromRgb(222, 231, 237)), .7), new Rect(legendX - 7, top + 3, 222, legends.Length * 20 + 10), 4, 4);
        for (int i = 0; i < legends.Length; i++)
        {
            var s = legends[i]; var brush = new SolidColorBrush(s.Color);
            var y = top + 12 + i * 20;
            dc.DrawLine(new Pen(brush, 2), new(legendX, y + 4), new(legendX + 19, y + 4));
            Text(s.Name.Length > 24 ? s.Name[..23] + "…" : s.Name, legendX + 26, y - 4, brush, 10);
        }
    }
}
