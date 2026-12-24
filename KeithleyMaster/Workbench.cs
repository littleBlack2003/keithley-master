// SPDX-FileCopyrightText: 2026 littleBlack2003
// SPDX-License-Identifier: Apache-2.0

using System.Collections.ObjectModel;
using System.ComponentModel;
using System.IO;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using Microsoft.Win32;

namespace KeithleyMaster;

public partial class MainWindow
{
    private readonly ObservableCollection<MeasurementRun> runs = [];
    private static readonly string[] CurveColors = ["#1869B8", "#07847E", "#CA4A42", "#8A5AB5", "#A66C0F", "#546BAF", "#B54184", "#4F7E34"];
    private MeasurementRun? selectedRun;
    private bool changingSelection, refreshingPlot;
    private string runName = "", runColor = CurveColors[0];
    private string HistoryDirectory => Environment.GetEnvironmentVariable("KEITHLEY_MASTER_DATA_DIR") ??
        ((App.SmokeFolder ?? App.SerialSmokeFolder ?? App.PvTestFolder ?? App.UsbTestFolder ?? App.SerialConnectFolder ?? App.RealMeasureTestFolder ?? App.WorkbenchTestFolder) is { } test
            ? Path.Combine(test, "session-history")
            : Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "KeithleyMaster", "measurements"));

    private void InitializeWorkbench()
    {
        TaskList.ItemsSource = ResultsGrid.ItemsSource = runs;
        CommandBindings.Add(new(ApplicationCommands.New, (_, _) => NewTestClick(this, new()), (_, e) => e.CanExecute = !scanning && !operating));
        CommandBindings.Add(new(ApplicationCommands.Open, (_, _) => ImportClick(this, new()), (_, e) => e.CanExecute = !scanning && !operating));
        InputBindings.Add(new KeyBinding(ApplicationCommands.New, Key.N, ModifierKeys.Control));
        InputBindings.Add(new KeyBinding(ApplicationCommands.Open, Key.O, ModifierKeys.Control));
        Loaded += async (_, _) =>
        {
            foreach (var file in App.ReviewCsvPaths)
                try { AddImportedRun(MeasurementCsv.Read(file), true); } catch (Exception ex) { Log("导入失败：" + ex.Message); }
            UpdateWorkbenchStatus();
            if (App.ReviewSnapshotFile is { } snapshotFile)
            {
                await Dispatcher.InvokeAsync(() => { }, System.Windows.Threading.DispatcherPriority.ApplicationIdle);
                try
                {
                    Directory.CreateDirectory(Path.GetDirectoryName(Path.GetFullPath(snapshotFile))!);
                    SaveWindowImage(snapshotFile);
                }
                catch (Exception ex) { Log("界面快照保存失败：" + ex.Message); }
                if (App.CloseAfterPreview) CloseUnattended();
            }
        };
    }
    private void BeginWorkbenchRun()
    {
        selectedRun = null;
        changingSelection = true; TaskList.SelectedItem = ResultsGrid.SelectedItem = null; changingSelection = false;
        runName = string.IsNullOrWhiteSpace(TestNameBox.Text) ? "Sample" : TestNameBox.Text.Trim();
        runName += $" · {runs.Count + 1:000}";
        runColor = CurveColors[runs.Count % CurveColors.Length];
        Plot.Points = []; PowerPlot.Points = Plot.Points;
    }
    private void CaptureWorkbenchRun()
    {
        if (snapshot == null || Plot.Points.Count == 0 || runs.Any(r => r.Settings.runId == snapshot.runId)) return;
        var run = new MeasurementRun
        {
            Name = runName, ColorHex = runColor, Settings = snapshot, Points = Plot.Points.ToArray(), Identity = runIdentity,
            Address = runAddress, Model = runModel, Mode = runMode, Serial = runSerial, Outcome = outcome,
            OutputOff = runOutputOff, MeasuredVoltage = runMeasuredVoltage, Parameters = photovoltaicParameters, Analysis = photovoltaicResult
        };
        AddRun(run); selectedRun = run;
        changingSelection = true; TaskList.SelectedItem = ResultsGrid.SelectedItem = run; changingSelection = false;
        SaveCurrentArchive(); RefreshCurveSeries(); UpdateWorkbenchStatus();
    }
    private void AddRun(MeasurementRun run)
    {
        run.PropertyChanged += RunPropertyChanged;
        runs.Insert(0, run);
        foreach (var older in runs.Skip(8)) older.IsVisible = false;
    }
    private void RunPropertyChanged(object? sender, PropertyChangedEventArgs e)
    {
        if (selectedRun is { } active && ReferenceEquals(sender, active) && e.PropertyName == nameof(MeasurementRun.Name)) { runName = active.Name; SaveCurrentArchive(); }
        RefreshCurveSeries(); UpdateWorkbenchStatus();
    }
    private void SaveCurrentArchive()
    {
        if (snapshot == null || selectedRun == null || scanning) return;
        selectedRun.BackupSaved = false;
        try
        {
            Directory.CreateDirectory(HistoryDirectory);
            // Use a digest-like identifier as a filename, never a user-entered sample name.
            var fileId = Convert.ToHexString(System.Security.Cryptography.SHA256.HashData(System.Text.Encoding.UTF8.GetBytes(snapshot.runId)))[..24];
            var path = Path.Combine(HistoryDirectory, "Run_" + fileId + ".csv");
            ExportCsv(path); selectedRun.FilePath = path; selectedRun.BackupSaved = true;
        }
        catch (Exception ex) { Log("自动保存未完成，请手动导出：" + ex.Message); }
    }
    private void TaskSelectionChanged(object sender, SelectionChangedEventArgs e)
    {
        if (uiReady && !changingSelection && !scanning && !operating && TaskList.SelectedItem is MeasurementRun run) ReviewRun(run);
    }
    private void ResultSelectionChanged(object sender, SelectionChangedEventArgs e)
    {
        if (uiReady && !changingSelection && !scanning && !operating && ResultsGrid.SelectedItem is MeasurementRun run) ReviewRun(run);
    }
    private void ReviewRun(MeasurementRun run)
    {
        selectedRun = run;
        changingSelection = true; TaskList.SelectedItem = ResultsGrid.SelectedItem = run; changingSelection = false;
        snapshot = run.Settings; runIdentity = run.Identity; runAddress = run.Address; runModel = run.Model; runMode = run.Mode; runSerial = run.Serial;
        runName = run.Name; runColor = run.ColorHex; outcome = run.Outcome; runOutputOff = run.OutputOff; runMeasuredVoltage = run.MeasuredVoltage;
        photovoltaicParameters = run.Parameters; photovoltaicResult = run.Analysis;
        Plot.Points = run.Points.ToList(); PowerPlot.Points = Plot.Points;
        Plot.Analysis = PowerPlot.Analysis = run.Analysis;
        CountText.Text = $"{run.PointCount} 点";
        LatestText.Text = $"{run.Name} · {run.Status}";
        if (run.Settings.photovoltaic) UpdatePhotovoltaic();
        Controls(); RefreshCurveSeries();
    }
    private void SyncReviewedAnalysis()
    {
        if (selectedRun == null || scanning) return;
        selectedRun.Parameters = photovoltaicParameters;
        selectedRun.RefreshAnalysis();
        SaveCurrentArchive(); RefreshCurveSeries();
    }
    private void AddImportedRun(MeasurementRun run, bool archive)
    {
        var existing = runs.FirstOrDefault(r => r.Settings.runId == run.Settings.runId);
        if (existing != null)
        {
            run.ColorHex = existing.ColorHex;
            existing.PropertyChanged -= RunPropertyChanged;
            runs.Remove(existing);
        }
        else run.ColorHex = CurveColors[runs.Count % CurveColors.Length];
        AddRun(run); ReviewRun(run);
        if (archive) SaveCurrentArchive();
    }
    private void ImportClick(object sender, RoutedEventArgs e)
    {
        if (scanning || operating) return;
        var dialog = new OpenFileDialog { Filter = "Keithley 测量 CSV|*.csv", Multiselect = true };
        if (dialog.ShowDialog(this) != true) return;
        foreach (var path in dialog.FileNames)
            try { AddImportedRun(MeasurementCsv.Read(path), true); Log("已导入：" + path); }
            catch (Exception ex) { Log("导入失败：" + Path.GetFileName(path) + "；" + ex.Message); }
        WorkspaceTabs.SelectedIndex = 0;
    }
    private void NewTestClick(object sender, RoutedEventArgs e)
    {
        if (scanning || operating) return;
        selectedRun = null; snapshot = null; photovoltaicResult = null;
        changingSelection = true; TaskList.SelectedItem = ResultsGrid.SelectedItem = null; changingSelection = false;
        Plot.Points = []; PowerPlot.Points = Plot.Points; Plot.Analysis = PowerPlot.Analysis = null;
        TestNameBox.Text = $"样品 {runs.Count + 1:00}"; CountText.Text = "0 点";
        LatestText.Text = "设置参数后点击“扫描”";
        SettingsTabs.SelectedIndex = 0; TestNameBox.Focus(); TestNameBox.SelectAll();
        Controls(); RefreshCurveSeries();
    }
    private void ShowIvClick(object sender, RoutedEventArgs e) => PlotTabs.SelectedIndex = 0;
    private void ShowPowerClick(object sender, RoutedEventArgs e) { if (PowerTab.Visibility == Visibility.Visible) PlotTabs.SelectedIndex = 1; }
    private void ShowLogClick(object sender, RoutedEventArgs e) => WorkspaceTabs.SelectedIndex = 1;
    private void AboutClick(object sender, RoutedEventArgs e) => MessageBox.Show(this,
        $"Keithley Master {typeof(MainWindow).Assembly.GetName().Version?.ToString(3)}\n\n© 2026 littleBlack2003\nApache License 2.0 · 详见 LICENSE / NOTICE\n\nhttps://github.com/littleBlack2003/keithley-master",
        "关于 Keithley Master", MessageBoxButton.OK, MessageBoxImage.Information);
    private void HelpClick(object sender, RoutedEventArgs e) => MessageBox.Show(this,
        "1. 连接设置：选择型号、端口和通信参数，点击连接。\n2. 扫描设置：填写器件方向的电压范围和限流，选择正接或反接。\n3. 点击扫描；停止或结束后自动关闭并核验输出。\n4. 任务自动备份，退出可导出全部或清除工作区。下次启动为空，可手动导入备份。\n5. 导入仅读取 CSV；左侧设置用于下一次扫描。\n6. J–V 需要面积；半对数显示电流幅值。\n7. 面积、光强未知可留空。悬停提示查看完整说明。",
        "Keithley Master · 操作说明", MessageBoxButton.OK, MessageBoxImage.Information);
    private void PlotTabChanged(object sender, SelectionChangedEventArgs e) { if (uiReady && e.Source == PlotTabs) RefreshCurveSeries(); }
    private void PlotOptionChanged(object sender, RoutedEventArgs e)
    {
        if (!uiReady || refreshingPlot) return;
        if (DensityBox.IsChecked == true && photovoltaicParameters.AreaCm2 == null)
        { DensityBox.IsChecked = false; Log("J–V 需要当前任务的有效受光面积，请填写并应用面积后再切换。"); }
        else if (DensityBox.IsChecked == true && runs.Any(r => r.IsVisible && r.Parameters.AreaCm2 == null))
            Log("J–V 只显示已填写受光面积的任务；缺少面积的任务保留原始数据。");
        RefreshCurveSeries();
    }
    private void RefreshCurveSeries()
    {
        if (!uiReady || refreshingPlot) return;
        refreshingPlot = true;
        try
        {
            if (photovoltaicParameters.AreaCm2 == null && DensityBox.IsChecked == true) DensityBox.IsChecked = false;
            var density = DensityBox.IsChecked == true && photovoltaicParameters.AreaCm2.HasValue;
            var overlays = runs.Where(r => r.IsVisible && r.Settings.runId != snapshot?.runId)
                .Select(r => new PlotCurve(r.Name, r.Points, (Color)ColorConverter.ConvertFromString(r.ColorHex), r.Sign, r.Parameters.AreaCm2, r.Analysis)).ToArray();
            foreach (var plot in new[] { Plot, PowerPlot })
            {
                plot.OtherCurves = overlays; plot.PrimaryName = string.IsNullOrEmpty(runName) ? "当前测量" : runName;
                plot.PrimaryColor = (Color)ColorConverter.ConvertFromString(runColor);
                plot.ShowPrimary = selectedRun?.IsVisible ?? true; plot.AreaCm2 = photovoltaicParameters.AreaCm2;
                plot.Density = density && !plot.Power; plot.SemiLog = SemiLogBox.IsChecked == true && !plot.Power;
                plot.InvalidateVisual();
            }
            DensityBox.IsEnabled = SemiLogBox.IsEnabled = PlotTabs.SelectedIndex == 0;
        }
        finally { refreshingPlot = false; }
    }
    private void UpdateWorkbenchStatus()
    {
        if (!uiReady) return;
        NewTestButton.IsEnabled = ImportButton.IsEnabled = TaskList.IsEnabled = ResultsGrid.IsEnabled = !scanning && !operating;
        ExportCheckedButton.IsEnabled = !scanning && !operating && runs.Any(r => r.IsVisible);
        HistoryCountText.Text = $"{runs.Count} 项";
        EmptyResultsText.Visibility = runs.Count == 0 ? Visibility.Visible : Visibility.Collapsed;
        DeviceSummaryText.Text = connected ? $"{connectedModel} · {(mode == "simulation" ? "模拟" : address)}" : "未连接";
        ConnectionLamp.Fill = connected ? (Brush)FindResource("AccentBrush") : Brushes.SlateGray;
        WorkspaceStatusText.Text = scanning ? "采集中" : selectedRun != null ? $"{runs.Count(r => r.IsVisible)} 条曲线" : "自动保存";
    }

    public async Task WorkbenchSmokeAsync(string folder)
    {
        Directory.CreateDirectory(folder);
        ModelBox.SelectedValue = "2400"; AddressBox.Text = "COM7"; SimulationBox.IsChecked = true;
        PhotovoltaicBox.IsChecked = true; WiringBox.SelectedValue = "normal";
        TestNameBox.Text = "Sample A · 正接";
        StartBox.Text = "-0.05"; EndBox.Text = "0.65"; StepBox.Text = "0.01"; LimitBox.Text = "0.001"; DelayBox.Text = "1";
        var previousCount = runs.Count;
        if (previousCount != 0 || snapshot != null || Plot.CurveCount != 0 || ExportAllButton.IsEnabled)
            throw new Exception("启动时载入了上次的任务或结果");
        await Execute(ConnectAsync);
        if (!connected || mode != "simulation") throw new Exception("工作台模拟连接失败");
        await Execute(StartAsync); await finished!.Task.WaitAsync(TimeSpan.FromSeconds(20));
        if (outcome != "completed" || runs.Count != previousCount + 1) throw new Exception("首条任务未加入结果表");
        var first = selectedRun ?? throw new Exception("首条任务未选中");
        var firstData = first.Points.ToArray();
        ExportCsv(Path.Combine(folder, "run-a.csv"));
        var firstExport = File.ReadAllText(Path.Combine(folder, "run-a.csv"));

        TestNameBox.Text = "Sample B · 反接"; WiringBox.SelectedValue = "reversed"; SenseBox.SelectedValue = "4wire";
        await Execute(StartAsync); await finished!.Task.WaitAsync(TimeSpan.FromSeconds(20));
        var second = selectedRun ?? throw new Exception("第二条任务未选中");
        if (first.Settings.fourWire || !second.Settings.fourWire || !second.MeasuredVoltage)
            throw new Exception("两线 / 四线测量模式记录错误");
        if (runs.Count != previousCount + 2 || second == first || second.Analysis?.DetectedPolarity != "reversed" || first.Analysis?.DetectedPolarity != "normal")
            throw new Exception("连续测量或接线极性记录错误");
        if (!first.Points.SequenceEqual(firstData)) throw new Exception("新扫描修改了历史原始点");
        ExportCsv(Path.Combine(folder, "run-b.csv"));
        TaskList.SelectedItem = first;
        if (Choice(SenseBox) != "4wire" || snapshot?.fourWire != false) throw new Exception("历史任务改变了下次测量模式");
        if (snapshot?.runId != first.Settings.runId || ResultsGrid.SelectedItem != first || !connected || mode != "simulation" || Choice(WiringBox) != "reversed")
            throw new Exception("任务选择污染了仪器连接或下一次扫描设置");
        ExportCsv(Path.Combine(folder, "review-a.csv"));
        if (File.ReadAllText(Path.Combine(folder, "review-a.csv")) != firstExport) throw new Exception("回看历史任务的导出发生变化");
        if (Plot.CurveCount < 2) throw new Exception("曲线未叠加");
        second.IsVisible = false; if (Plot.CurveCount != 1) throw new Exception("曲线勾选隐藏失败");
        second.IsVisible = true;
        AreaBox.Text = "0.1"; IrradianceBox.Text = "100";
        RecalculateButton.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
        if (first.Analysis?.EfficiencyPercent is not > 0 || second.Analysis?.EfficiencyPercent != null) throw new Exception("重算污染了另一任务的参数");
        DensityBox.IsChecked = true; SemiLogBox.IsChecked = true;
        if (!Plot.Density || !Plot.SemiLog || PowerPlot.SemiLog) throw new Exception("J–V 或半对数切换失败");
        await Dispatcher.InvokeAsync(() => { }, System.Windows.Threading.DispatcherPriority.Render);
        SaveWindowImage(Path.Combine(folder, "workbench-jv-log.png"));
        DensityBox.IsChecked = false; SemiLogBox.IsChecked = false;
        SaveWindowImage(Path.Combine(folder, "workbench-overlay.png"));
        PlotTabs.SelectedIndex = 1;
        await Dispatcher.InvokeAsync(() => { }, System.Windows.Threading.DispatcherPriority.Render);
        SaveWindowImage(Path.Combine(folder, "workbench-power.png"));
        PlotTabs.SelectedIndex = 0;
        AddImportedRun(MeasurementCsv.Read(Path.Combine(folder, "run-b.csv")), false);
        if (runs.Count != previousCount + 2 || snapshot?.runId != second.Settings.runId || mode != "simulation") throw new Exception("CSV 导入或去重失败");

        NewTestClick(this, new());
        if (snapshot != null || Plot.Points.Count != 0 || runs.Count != previousCount + 2 || !connected) throw new Exception("新建测试清除了历史记录或连接");
        DelayBox.Text = "100"; StepBox.Text = "0.001";
        await Execute(StartAsync);
        if (ExportAllButton.IsEnabled || ExportCheckedButton.IsEnabled) throw new Exception("扫描中不应允许导出");
        await Task.Delay(250); await StopForExitAsync();
        if (outcome != "cancelled" || !runOutputOff || runs.Count != previousCount + 3 || selectedRun?.Analysis?.EfficiencyPercent != null)
            throw new Exception("工作台停止或部分任务保存失败");
        ExportCsv(Path.Combine(folder, "cancelled.csv"));
        if (Directory.GetFiles(HistoryDirectory, "*.csv").Length < 3) throw new Exception("自动保存未完成");
        first.IsVisible = false;
        var stopped = runs[0];
        stopped.IsVisible = false;
        var single = Path.Combine(folder, "checked.csv");
        await ExportSessionToAsync(single, RunsToExport(checkedOnly: true), singleCsv: true);
        if (MeasurementCsv.Read(single).Settings.runId != second.Settings.runId || selectedRun != stopped)
            throw new Exception("单项导出误用了高亮行而非勾选项");
        runs[1].IsVisible = false;
        if (ExportCheckedButton.IsEnabled || !ExportAllButton.IsEnabled || RunsToExport(true).Length != 0)
            throw new Exception("取消全部勾选后导出范围有误");
        runs[1].IsVisible = stopped.IsVisible = true;
        NewTestClick(this, new());
        var archive = Path.Combine(folder, "session.zip");
        if (!ExportAllButton.IsEnabled || !ExportCheckedButton.IsEnabled) throw new Exception("新建后仍应允许导出已有任务");
        var visible = runs.Where(r => r.IsVisible).ToArray();
        var subset = Path.Combine(folder, "checked.zip");
        await ExportSessionToAsync(subset, RunsToExport(checkedOnly: true));
        using (var zip = System.IO.Compression.ZipFile.OpenRead(subset))
        {
            using var summary = new StreamReader(zip.GetEntry("Results.csv")!.Open());
            var rows = summary.ReadToEnd();
            if (zip.Entries.Count != 3 || rows.Contains(first.Name) || !rows.Contains(second.Name) || !rows.Contains(stopped.Name))
                throw new Exception("勾选导出未正确筛选汇总和原始数据");
        }
        await ExportSessionToAsync(archive, RunsToExport(checkedOnly: false));
        if (!IsEnabled || !ExportAllButton.IsEnabled || !connected || selectedRun != null ||
            runs.Count != 3 || !visible.SequenceEqual(runs.Where(r => r.IsVisible)))
            throw new Exception("导出全部改变了工作区或连接状态");
        using (var zip = System.IO.Compression.ZipFile.OpenRead(archive))
        {
            if (zip.Entries.Count != 4 || zip.GetEntry("Results.csv") == null) throw new Exception("批量导出缺少原始数据或汇总");
            foreach (var entry in zip.Entries.Where(e => e.Name.EndsWith("_PV.csv")))
            {
                var file = Path.Combine(folder, entry.Name);
                using (var input = entry.Open())
                using (var output = File.Create(file)) input.CopyTo(output);
                var saved = MeasurementCsv.Read(file);
                var original = runs.Reverse().ElementAt(int.Parse(entry.Name[..3]) - 1);
                if (saved.Settings != original.Settings || saved.Name != original.Name || saved.Outcome != original.Outcome ||
                    saved.Parameters != original.Parameters || !saved.Points.SequenceEqual(
                        original.Points.Select(p => p with { Timestamp = (long)p.Timestamp })))
                    throw new Exception("批量导出未保留各任务的原始数据与参数");
            }
        }
        await driver!.SendAsync("disconnect"); connected = false;
        File.WriteAllText(Path.Combine(folder, "result.txt"), "PASS: empty startup; independent runs; J-V/log/P-V; CSV import; backup; stop on exit; output OFF; ZIP round trip including hidden and partial runs.");
    }
}
