// SPDX-FileCopyrightText: 2026 littleBlack2003
// SPDX-License-Identifier: Apache-2.0

using System.Windows;
namespace KeithleyMaster;
public partial class App : Application
{
    public static string? SmokeFolder { get; private set; }
    public static string? UsbTestFolder { get; private set; }
    public static bool SearchUsbOnStartup { get; private set; }
    public static string? RealMeasureTestFolder { get; private set; }
    public static string? SerialSmokeFolder { get; private set; }
    public static string? SerialConnectFolder { get; private set; }
    public static string? SerialStartupPort { get; private set; }
    public static string? PvTestFolder { get; private set; }
    public static string? PvTestModel { get; private set; }
    public static string? PvConfigurationPath { get; private set; }
    public static bool KeepTestWindow { get; private set; }
    public static bool PvTestReversed { get; private set; }
    public static string[] ReviewCsvPaths { get; private set; } = [];
    public static string? WorkbenchTestFolder { get; private set; }
    public static string? ReviewSnapshotFile { get; private set; }
    public static bool CloseAfterPreview { get; private set; }
    protected override void OnStartup(StartupEventArgs e)
    {
        SearchUsbOnStartup = e.Args.Contains("--search-usb");
        if (e.Args.Length == 2 && e.Args[0] == "--smoke-test")
            SmokeFolder = e.Args[1];
        if (e.Args.Length == 2 && e.Args[0] == "--usb-test")
            UsbTestFolder = e.Args[1];
        if (e.Args.Length == 2 && e.Args[0] == "--real-measure-test")
            RealMeasureTestFolder = e.Args[1];
        if (e.Args.Length == 2 && e.Args[0] == "--smoke-2400") SerialSmokeFolder = e.Args[1];
        if (e.Args.Length == 2 && e.Args[0] == "--connect-2400-test") SerialConnectFolder = e.Args[1];
        if (e.Args.Length == 2 && e.Args[0] == "--rs232") SerialStartupPort = e.Args[1];
        if (e.Args.Length >= 2 && e.Args[0] is "--smoke-pv-2400" or "--smoke-pv-2450")
        {
            PvTestFolder = e.Args[1]; PvTestModel = e.Args[0].EndsWith("2400") ? "2400" : "2450";
            PvTestReversed = e.Args.Contains("--reversed");
        }
        if (e.Args.Length >= 3 && e.Args[0] == "--pv-measure-test")
        {
            PvConfigurationPath = e.Args[1]; PvTestFolder = e.Args[2]; KeepTestWindow = e.Args.Contains("--keep-open");
        }
        var snapshotIndex = Array.IndexOf(e.Args, "--save-preview");
        var reviewEnd = snapshotIndex >= 0 ? snapshotIndex : e.Args.Length;
        if (e.Args.Length >= 2 && e.Args[0] == "--pv-config")
        {
            PvConfigurationPath = e.Args[1];
            if (e.Args.Length > 3 && e.Args[2] == "--review-csv") ReviewCsvPaths = e.Args.Skip(3).Take(reviewEnd - 3).ToArray();
        }
        if (e.Args.Length >= 2 && e.Args[0] == "--review-csv") ReviewCsvPaths = e.Args.Skip(1).Take(reviewEnd - 1).ToArray();
        if (e.Args.Length == 2 && e.Args[0] == "--workbench-test") WorkbenchTestFolder = e.Args[1];
        if (snapshotIndex >= 0 && snapshotIndex + 1 < e.Args.Length)
        {
            ReviewSnapshotFile = e.Args[snapshotIndex + 1]; CloseAfterPreview = e.Args.Contains("--close-after-preview");
        }
        base.OnStartup(e);
    }
}
