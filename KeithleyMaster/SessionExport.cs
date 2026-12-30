// SPDX-FileCopyrightText: 2026 littleBlack2003
// SPDX-License-Identifier: Apache-2.0

using System.IO;
using System.IO.Compression;
using System.Text;
using System.Windows;
using System.Windows.Controls;
using Microsoft.Win32;

namespace KeithleyMaster;

public partial class MainWindow
{
    private void CommitResultEdits()
    {
        if (!ResultsGrid.CommitEdit(DataGridEditingUnit.Cell, true) ||
            !ResultsGrid.CommitEdit(DataGridEditingUnit.Row, true))
            throw new InvalidOperationException("请先完成结果表中的编辑。");
    }

    private async void ExportCheckedClick(object sender, RoutedEventArgs e) => await ExportFromToolbarAsync(checkedOnly: true);
    private async void ExportAllClick(object sender, RoutedEventArgs e) => await ExportFromToolbarAsync(checkedOnly: false);

    private async Task ExportFromToolbarAsync(bool checkedOnly)
    {
        if (scanning || operating || closing || runs.Count == 0) return;
        try
        {
            CommitResultEdits();
            await ExportSessionAsync(checkedOnly);
        }
        catch (Exception ex)
        {
            Log("导出失败：" + ex.Message);
            MessageBox.Show(this, ex.Message, "导出失败", MessageBoxButton.OK, MessageBoxImage.Warning);
        }
    }

    private MeasurementRun[] RunsToExport(bool checkedOnly) =>
        runs.Where(r => !checkedOnly || r.IsVisible).Reverse().ToArray();

    private async Task<bool> ExportSessionAsync(bool checkedOnly = false)
    {
        var items = RunsToExport(checkedOnly);
        if (items.Length == 0) return false;
        var singleCsv = checkedOnly && items.Length == 1;
        var prefix = singleCsv ? (items[0].Settings.photovoltaic ? "PV" : "IV") :
            checkedOnly ? "KeithleyMaster_Checked" : "KeithleyMaster";
        var dialog = new SaveFileDialog
        {
            Title = checkedOnly ? $"导出勾选的 {items.Length} 项测量结果" : "导出全部测量结果",
            Filter = singleCsv ? "CSV 数据 (*.csv)|*.csv" : "测量数据包 (*.zip)|*.zip",
            DefaultExt = singleCsv ? ".csv" : ".zip",
            FileName = $"{prefix}_{DateTime.Now:yyyyMMdd_HHmmss}" + (singleCsv ? ".csv" : ".zip")
        };
        if (dialog.ShowDialog(this) != true) return false;
        await ExportSessionToAsync(dialog.FileName, items, singleCsv);
        WorkspaceStatusText.Text = checkedOnly ? $"已导出勾选的 {items.Length} 项" : $"已导出全部 {items.Length} 项";
        return true;
    }

    private async Task ExportSessionToAsync(string path, MeasurementRun[] items, bool singleCsv = false)
    {
        IsEnabled = false;
        WorkspaceStatusText.Text = $"正在导出 {items.Length} 项测量结果…";
        try
        {
            await Task.Run(() =>
            {
                if (singleCsv) ExportCsv(path, items.Single());
                else WriteSessionArchive(path, items);
            });
            Log($"已导出 {items.Length} 项：" + path);
        }
        finally { IsEnabled = true; UpdateWorkbenchStatus(); }
    }

    private static void WriteSessionArchive(string path, IReadOnlyList<MeasurementRun> items)
    {
        if (items.Count == 0) throw new InvalidOperationException("没有可导出的任务");
        var temporary = path + "." + Guid.NewGuid().ToString("N") + ".tmp";
        try
        {
            using (var zip = ZipFile.Open(temporary, ZipArchiveMode.Create))
            {
                var rows = new List<string>();
                for (int index = 0; index < items.Count; index++)
                {
                    var run = items[index];
                    var filename = $"{index + 1:000}_{(run.Settings.photovoltaic ? "PV" : "IV")}.csv";
                    using var writer = new StreamWriter(zip.CreateEntry(filename).Open(), new UTF8Encoding(true));
                    WriteRunCsv(writer, run);
                    rows.Add(string.Join(',', filename, CsvText(run.Name), Numeric(run.IscMilliAmpsValue),
                        Numeric(run.VocVoltsValue), Numeric(run.PmaxMilliWattsValue), Numeric(run.ImpMilliAmpsValue),
                        Numeric(run.VmpVoltsValue), Numeric(run.FillFactorValue), Numeric(run.EfficiencyValue),
                        Numeric(run.JscValue), run.PointCount, CsvText(run.Subtitle), run.OutputOff, run.SenseMode, CsvText(run.Model), run.Channel));
                }
                using var summary = new StreamWriter(zip.CreateEntry("Results.csv").Open(), new UTF8Encoding(true));
                summary.WriteLine("原始文件,样品,Isc (mA),Voc (V),Pmax (mW),Imp (mA),Vmp (V),FF (%),效率 (%),Jsc (mA/cm²),点数,状态 / 来源,输出关闭已确认,测量模式,型号,通道");
                foreach (var row in rows) summary.WriteLine(row);
            }
            File.Move(temporary, path, true);
        }
        finally { if (File.Exists(temporary)) File.Delete(temporary); }
    }

    private static string CsvText(string value)
    {
        // Keep imported sample names literal when the summary is opened in Excel.
        if (value.TrimStart().FirstOrDefault() is '=' or '+' or '-' or '@') value = "'" + value;
        return "\"" + value.Replace("\"", "\"\"") + "\"";
    }
}
