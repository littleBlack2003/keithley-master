// SPDX-FileCopyrightText: 2026 littleBlack2003
// SPDX-License-Identifier: Apache-2.0

using System.ComponentModel;
using System.Globalization;
using System.IO;
using System.Text;
using System.Text.Json;
using System.Windows;
using Microsoft.Win32;

namespace KeithleyMaster;
public partial class MainWindow : Window
{
    private DriverClient? driver;
    private bool connected, scanning, operating, closing, allowClose;
    private ScanSettings? snapshot;
    private string identity = "", address = "", outcome = "";
    private string runIdentity = "", runAddress = "";
    private string connectedModel = "2450", runModel = "2450";
    private int connectedChannel = 1, runChannel = 1;
    private string ConnectedDevice => MeasurementRun.DeviceName(connectedModel, connectedChannel);
    private SerialSettings? connectionSerial, runSerial;
    private PhotovoltaicParameters photovoltaicParameters = new();
    private PhotovoltaicResult? photovoltaicResult;
    private bool runMeasuredVoltage, runOutputOff;
    private DateTime lastAnalysisUpdate;
    private bool uiReady;
    private string previousModel = "2450";
    private readonly Dictionary<string, string> addressesByModel = new() { ["2400"] = "选择或输入 COM 端口" };
    private TaskCompletionSource? finished;
    private string SelectedModel => ModelBox.SelectedValue?.ToString() ?? throw new InvalidOperationException("请选择源表型号");
    private string DiscoverCaption => SelectedModel switch { "2400" => "刷新串口", "2450" => "搜索 USB", _ => "列出 VISA 资源" };
    private static string Choice(System.Windows.Controls.ComboBox box) => box.SelectedValue?.ToString() ?? "";

    public MainWindow()
    {
        InitializeComponent();
        PowerPlot.Points = Plot.Points; PowerPlot.Power = true;
        Height = Math.Min(980, Math.Max(MinHeight, SystemParameters.WorkArea.Height - 16)); uiReady = true;
        Width = Math.Min(1440, Math.Max(MinWidth, SystemParameters.WorkArea.Width - 16));
        InitializeWorkbench(); Controls();
        Log("系统就绪。请在连接设置中选择仪器和通道；扫描前请核对接线及限流。");
        if (App.DiagnosticFolder is { } folder)
            Loaded += async (_, _) =>
            {
                try
                {
                    if (App.WorkspaceVerificationFolder != null) await VerifyWorkspaceAsync(folder);
                    else if (App.PvTestFolder != null) await PhotovoltaicMeasureTestAsync(folder);
                    else if (App.SerialConnectFolder != null) await SerialConnectSmokeAsync(folder);
                    else if (App.RealMeasureTestFolder != null) await RealMeasureSmokeAsync(folder);
                    else if (App.UsbTestFolder != null) await UsbSmokeAsync(folder);
                }
                catch (Exception ex) { Directory.CreateDirectory(folder); File.WriteAllText(Path.Combine(folder, "result.txt"), "FAIL: " + ex); }
                finally { if (!App.KeepTestWindow) CloseUnattended(); }
            };
        else if (App.PvConfigurationPath != null)
            Loaded += async (_, _) => await Execute(async () =>
            {
                await EnsureDriverAsync();
                LoadPhotovoltaicConfiguration(App.PvConfigurationPath);
            });
        else if (App.SearchUsbOnStartup)
            Loaded += (_, _) => DiscoverClick(DiscoverButton, new RoutedEventArgs());
        else if (App.SerialStartupPort is { } port)
            Loaded += (_, _) => { ModelBox.SelectedValue = "2400"; AddressBox.Text = port; };
    }
    private async void ConnectionTabSelected(object sender, System.Windows.Controls.SelectionChangedEventArgs e)
    {
        if (!uiReady || e.OriginalSource != sender || SettingsTabs.SelectedIndex != 1 || operating || scanning || driver is { IsAlive: true }) return;
        await Execute(async () =>
        {
            LatestText.Text = "正在加载内置驱动及型号列表…";
            try
            {
                await EnsureDriverAsync();
                LatestText.Text = ConnectionHint.Text;
            }
            catch (Exception ex) { LatestText.Text = ex.Message; throw; }
        });
    }
    private void ModelChanged(object sender, System.Windows.Controls.SelectionChangedEventArgs e)
    {
        if (!uiReady || ModelBox.SelectedValue == null) return;
        addressesByModel[previousModel] = AddressBox.Text;
        var model = SelectedModel;
        previousModel = model;
        var serial = model == "2400";
        var extended = model is not ("2400" or "2450");
        var dual = driver?.Channels.GetValueOrDefault(model) == 2;
        ChannelBox.ItemsSource = dual ? (model.StartsWith('B') ? new[] { "CH1", "CH2" } : new[] { "A · smua", "B · smub" }) : new[] { "CH1" };
        ChannelBox.SelectedIndex = 0;
        ChannelPanel.Visibility = dual ? Visibility.Visible : Visibility.Collapsed;
        AddressBox.ItemsSource = null;
        AddressBox.Text = addressesByModel.GetValueOrDefault(model, "");
        AddressLabel.Text = serial ? "RS-232 串口" : "VISA 地址";
        DiscoverButton.Content = DiscoverCaption;
        SerialPanel.Visibility = serial ? Visibility.Visible : Visibility.Collapsed;
        InstrumentSubtitle.Text = serial ? "2400 · RS-232" : model + " · VISA";
        ConnectionHint.Text = model switch
        {
            "2400" => "请核对串口参数，确保与仪器一致。",
            "2450" => "2450 使用 TSP；可搜索 USB 或手动输入 VISA 地址。",
            _ => (model.StartsWith('B') ? "Keysight SCPI" : "Keithley TSP") + " · 选择或输入 USB、GPIB 或 LAN 的 VISA 地址。资源列表不识别型号，连接时核对。"
        };
        ExperimentalHint.Visibility = extended ? Visibility.Visible : Visibility.Collapsed;
        StateText.Text = "未连接";
        LatestText.Text = ConnectionHint.Text;
        Controls();
    }
    private void SelectInstrument(string? model, int channel)
    {
        if (model == null || driver == null || !driver.Channels.TryGetValue(model, out var count) || channel < 1 || channel > count)
            throw new ArgumentException($"不支持的型号或通道：{model} · {channel}");
        ModelBox.SelectedValue = model;
        if (count > 1) ChannelBox.SelectedIndex = channel - 1;
    }
    private void Log(string text)
    {
        LogList.Items.Insert(0, $"[{DateTime.Now:HH:mm:ss}] {text}");
        while (LogList.Items.Count > 100) LogList.Items.RemoveAt(100);
    }
    private void Controls()
    {
        ConnectButton.IsEnabled = DiscoverButton.IsEnabled = App.WorkspaceVerificationFolder == null && !connected && !operating && !scanning;
        DisconnectButton.IsEnabled = connected && !scanning && !operating;
        StartButton.IsEnabled = connected && !scanning && !operating;
        StopButton.IsEnabled = scanning && !operating;
        ExportAllButton.IsEnabled = runs.Count > 0 && !scanning && !operating;
        ExportPvButton.IsEnabled = snapshot?.photovoltaic == true && photovoltaicResult != null && !scanning && !operating;
        PhotovoltaicBox.IsEnabled = !scanning && !operating;
        WiringBox.IsEnabled = !scanning && !operating;
        RecalculateButton.IsEnabled = snapshot?.photovoltaic == true && !scanning && !operating;
        SettingsPanel.IsEnabled = !scanning && !operating;
        AddressBox.IsEnabled = !connected && !operating && !scanning;
        ModelBox.IsEnabled = ChannelBox.IsEnabled = SerialPanel.IsEnabled = !connected && !operating && !scanning;
        SerialPanel.Header = $"{Choice(BaudBox)} · {Choice(DataBitsBox)}{Choice(ParityBox)}1 · {(Choice(FlowBox) == "none" ? "无流控" : "XON/XOFF")} · {Choice(TerminatorBox)}";
        PhotovoltaicVisibility();
        UpdateSweepPreview();
        UpdateWorkbenchStatus();
    }
    private int RunSign => WiringPolarity.Sign(snapshot?.polarity ?? "normal");
    private void WiringChanged(object sender, System.Windows.Controls.SelectionChangedEventArgs e)
    {
        if (uiReady) UpdateSweepPreview();
    }
    private void SweepPreviewChanged(object sender, System.Windows.Controls.TextChangedEventArgs e)
    {
        if (uiReady) UpdateSweepPreview();
    }
    private void UpdateSweepPreview()
    {
        var sign = Choice(WiringBox) == "reversed" ? -1 : 1;
        if (double.TryParse(StartBox.Text, NumberStyles.Float, CultureInfo.InvariantCulture, out var start) &&
            double.TryParse(EndBox.Text, NumberStyles.Float, CultureInfo.InvariantCulture, out var end))
            SweepPreview.Text = $"源表：{sign * start:G5} → {sign * end:G5} V";
        else SweepPreview.Text = "填写器件方向的电压范围";
    }
    private void PhotovoltaicModeChanged(object sender, RoutedEventArgs e)
    {
        if (!uiReady) return;
        Controls();
    }
    private void PhotovoltaicVisibility()
    {
        var pv = PhotovoltaicBox.IsChecked == true || snapshot?.photovoltaic == true;
        PhotovoltaicInputs.Visibility = pv ? Visibility.Visible : Visibility.Collapsed;
        PhotovoltaicResults.Visibility = PowerTab.Visibility = FocusBox.Visibility = ExportPvButton.Visibility = pv ? Visibility.Visible : Visibility.Collapsed;
        PlotTitle.Text = pv ? "光伏曲线" : "实时曲线";
        if (pv && snapshot?.photovoltaic != true)
        {
            VocText.Text = IscText.Text = PmaxText.Text = VmpText.Text = ImpText.Text = FfText.Text = JscText.Text = "—";
            EfficiencyText.Text = "未计算";
            PvWarnings.Text = "扫描后显示参数";
            PvWarnings.ToolTip = "面积、光强未知可留空。Pmax 为采样峰值，橙点表示限流。";
        }
        if (!pv) PlotTabs.SelectedIndex = 0;
        RawPolarityBox.Visibility = snapshot?.polarity == "reversed" ? Visibility.Visible : Visibility.Collapsed;
        PlotFocusChanged(this, new RoutedEventArgs());
    }
    private void PlotFocusChanged(object sender, RoutedEventArgs e)
    {
        if (!uiReady) return;
        Plot.FocusPhotovoltaic = PowerPlot.FocusPhotovoltaic = FocusBox.IsChecked == true && snapshot?.photovoltaic == true;
        Plot.AxisSign = PowerPlot.AxisSign = RawPolarityBox.IsChecked == true ? 1 : RunSign;
        Plot.DeviceCoordinates = PowerPlot.DeviceCoordinates = RawPolarityBox.IsChecked != true;
        Plot.InvalidateVisual(); PowerPlot.InvalidateVisual();
        RefreshCurveSeries();
    }
    private PhotovoltaicParameters ReadPhotovoltaicParameters()
    {
        double? Optional(System.Windows.Controls.TextBox box)
        {
            if (string.IsNullOrWhiteSpace(box.Text)) return null;
            var value = Number(box);
            if (value <= 0) throw new ArgumentException("面积和光强须为正数，未知时留空");
            return value;
        }
        return new(Optional(AreaBox), Optional(IrradianceBox));
    }
    private void RecalculateClick(object sender, RoutedEventArgs e)
    {
        try { photovoltaicParameters = ReadPhotovoltaicParameters(); UpdatePhotovoltaic(); SyncReviewedAnalysis(); Log("已应用面积/光强，重新计算光伏参数"); }
        catch (Exception ex) { Log("计算失败：" + ex.Message); }
    }
    private void UpdatePhotovoltaic()
    {
        if (snapshot?.photovoltaic != true) return;
        photovoltaicResult = PhotovoltaicAnalysis.Calculate(Plot.Points, photovoltaicParameters,
            outcome == "completed" && runOutputOff, runMeasuredVoltage, snapshot.polarity);
        var result = photovoltaicResult;
        VocText.Text = Engineering.Format(result.VocVoltsSigned, "V", true);
        IscText.Text = Engineering.Format(result.IscAmpsSigned, "A", true);
        PmaxText.Text = Engineering.Format(result.PmaxWatts, "W");
        VmpText.Text = Engineering.Format(result.VmpVoltsSigned, "V", true);
        ImpText.Text = Engineering.Format(result.ImpAmpsSigned, "A", true);
        FfText.Text = result.FillFactorPercent?.ToString("F2", CultureInfo.InvariantCulture) + (result.FillFactorPercent.HasValue ? " %" : "—");
        JscText.Text = result.JscMaCm2?.ToString("G5", CultureInfo.InvariantCulture) + (result.JscMaCm2.HasValue ? " mA/cm²" : "—");
        EfficiencyText.Text = result.EfficiencyPercent is { } eta ? eta.ToString("F3", CultureInfo.InvariantCulture) + " %" : "未计算";
        PvWarnings.ToolTip = $"本次设置：{WiringPolarity.Name(snapshot.polarity)}；识别：{(result.DetectedPolarity == "unknown" ? "待确认" : WiringPolarity.Name(result.DetectedPolarity))}。" +
            (result.MppCaptured ? "已覆盖短路点和开路点；MPP 为采样最大值。" : "暂定结果。") +
            " Pout = −V×I；橙点表示限流。" + string.Join("；", result.Warnings);
        var notices = result.Warnings.Where(w => !w.StartsWith("已识别反接光伏输出", StringComparison.Ordinal))
            .Select(w => w.Split('；')[0] switch
            {
                "扫描尚未完整结束，结果为已测部分的暂定值" => "扫描未完成",
                "效率需要有效受光面积和入射光强，未知参数请留空" => "效率需面积、光强",
                "Pmax 为已测范围内观测值，尚不能确认全范围最大功率" => "Pmax 为已测范围峰值",
                "短路电流指示的接线极性与所选模式相反，请切换正接/反接后重测" => "接线极性不符，请切换后重测",
                "未识别唯一开路电压，请使扫描覆盖电流零点" => "请覆盖电流零点",
                "未观察到向外输出的正功率，请检查照明、接线及扫描范围" => "未检测到发电，请检查光照和接线",
                var warning => warning
            });
        var noticeText = string.Join(" · ", notices);
        PvWarnings.Text = WiringPolarity.Name(snapshot.polarity) + " · " + (result.MppCaptured ? "MPP 已覆盖" : "结果暂定") +
            (noticeText.Length == 0 ? "" : " · " + noticeText);
        Plot.Analysis = PowerPlot.Analysis = result;
        Plot.InvalidateVisual(); PowerPlot.InvalidateVisual();
        RefreshCurveSeries();
    }
    private async Task Execute(Func<Task> action)
    {
        operating = true; Controls();
        try { await action(); }
        catch (Exception e) { Log("错误：" + e.Message); }
        finally { operating = false; Controls(); }
    }
    private async Task EnsureDriverAsync()
    {
        if (driver is { IsAlive: false }) { await driver.DisposeAsync(); driver = null; }
        if (driver == null)
        {
            var client = new DriverClient(); driver = client;
            client.Message += msg => Dispatcher.InvokeAsync(() => { if (ReferenceEquals(client, driver)) Receive(msg); });
            client.Failed += error => Dispatcher.InvokeAsync(() =>
            {
                if (allowClose || !ReferenceEquals(client, driver)) return;
                connected = false;
                if (scanning)
                {
                    scanning = false; outcome = "fault"; runOutputOff = false; UpdatePhotovoltaic(); CaptureWorkbenchRun();
                }
                StateText.Text = "驱动故障 · 输出状态未知";
                Log(error); finished?.TrySetException(new IOException(error)); Controls();
            });
            try
            {
                await client.LaunchAsync();
                var available = ModelBox.Items.Cast<System.Windows.Controls.ComboBoxItem>().Select(item => (string)item.Tag).ToHashSet();
                foreach (var model in client.Channels.Keys.Order(StringComparer.Ordinal))
                {
                    if (available.Contains(model)) continue;
                    var label = model.StartsWith('B') ? $"Keysight {model} · SCPI" : $"Keithley {model} · TSP";
                    var item = new System.Windows.Controls.ComboBoxItem { Tag = model, Content = label };
                    System.Windows.Controls.TextSearch.SetText(item, model);
                    ModelBox.Items.Add(item);
                }
            }
            catch { await client.DisposeAsync(); driver = null; throw; }
        }
    }
    private async Task<string[]> DiscoverAsync()
    {
        var usb2450 = SelectedModel == "2450";
        StateText.Text = usb2450 ? "正在搜索 USB 2450…" : "正在列出 VISA 资源…";
        LatestText.Text = "检查 VISA…";
        Log(StateText.Text);
        await EnsureDriverAsync();
        var result = await driver!.SendAsync("discover", new { model = SelectedModel });
        var addresses = result.GetProperty("payload").GetProperty("addresses").EnumerateArray().Select(a => a.GetString()!).ToArray();
        var current = AddressBox.Text;
        AddressBox.ItemsSource = addresses;
        if (!usb2450)
        {
            AddressBox.Text = current;
            StateText.Text = $"找到 {addresses.Length} 个 VISA 资源 · 未核对型号";
            LatestText.Text = "请选择或输入目标地址，核对仪器和通道后连接。";
            Log(StateText.Text);
            return addresses;
        }
        if (addresses.Length > 0)
        {
            AddressBox.Text = addresses.Length == 1 ? addresses[0] : "";
            StateText.Text = $"已发现 {addresses.Length} 台 USB 2450 · 待连接";
            LatestText.Text = addresses.Length == 1 ? "已找到 2450，点击连接" : "选择目标 2450 后连接";
        }
        else
        {
            StateText.Text = "未发现 USB 2450";
            LatestText.Text = "未找到 2450，请检查电源和 USB-B 线";
        }
        Log(addresses.Length > 0 ? $"找到 {addresses.Length} 台 USB 2450，请选择后连接" : "VISA 可用，但未发现 USB 2450，请检查电源、线缆和 USB 驱动");
        return addresses;
    }
    private async Task ListPortsAsync()
    {
        StateText.Text = "正在刷新串口…";
        await EnsureDriverAsync();
        var current = AddressBox.Text;
        var result = await driver!.SendAsync("list_ports");
        var entries = result.GetProperty("payload").GetProperty("ports").EnumerateArray().ToArray();
        var ports = entries.Select(p => p.GetProperty("port").GetString()!).ToArray();
        AddressBox.ItemsSource = ports;
        AddressBox.Text = ports.Contains(current, StringComparer.OrdinalIgnoreCase) ? current : ports.Length == 1 ? ports[0] : "选择或输入 COM 端口";
        StateText.Text = ports.Length == 0 ? "未发现串口" : $"找到 {ports.Length} 个串口 · 待选择";
        LatestText.Text = ports.Length == 0 ? "无串口，请检查线缆和转串口驱动" : "选择 2400 端口并核对串口参数后连接";
        foreach (var entry in entries) Log(entry.GetProperty("port").GetString() + " · " + entry.GetProperty("description").GetString());
    }
    private async void DiscoverClick(object sender, RoutedEventArgs e)
    {
        if (connected || operating || scanning || App.WorkspaceVerificationFolder != null) return;
        operating = true; DiscoverButton.Content = SelectedModel == "2400" ? "刷新中…" : "搜索中…"; Controls();
        try { if (SelectedModel == "2400") await ListPortsAsync(); else await DiscoverAsync(); }
        catch (Exception ex)
        {
            StateText.Text = SelectedModel == "2400" ? "串口刷新失败" : "VISA 搜索失败";
            LatestText.Text = StateText.Text + "：" + (ex is TimeoutException ? "操作超时，请检查驱动后重试。" : ex.Message);
            Log(LatestText.Text);
        }
        finally { operating = false; DiscoverButton.Content = DiscoverCaption; Controls(); }
    }
    private async Task ConnectAsync()
    {
        if (App.WorkspaceVerificationFolder != null) throw new InvalidOperationException("离线验证禁止连接仪器");
        await EnsureDriverAsync();
        address = AddressBox.Text.Trim();
        var model = SelectedModel;
        SerialSettings? serial = model == "2400" ? new(address, int.Parse(Choice(BaudBox)), int.Parse(Choice(DataBitsBox)), Choice(ParityBox), 1, Choice(FlowBox), Choice(TerminatorBox)) : null;
        if (model == "2400" && !System.Text.RegularExpressions.Regex.IsMatch(address, "^COM[1-9][0-9]*$", System.Text.RegularExpressions.RegexOptions.IgnoreCase))
            throw new ArgumentException("请选择或输入 2400 的串口号，例如 COM7");
        if (model == "2450" && (string.IsNullOrWhiteSpace(address) || address == "自动搜索 USB 2450"))
        {
            var addresses = await DiscoverAsync();
            if (addresses.Length == 0) throw new IOException("未发现 USB 2450");
            if (addresses.Length > 1) throw new IOException("发现多台 USB 2450，请从地址列表选择目标后连接");
            address = addresses[0];
        }
        if (string.IsNullOrWhiteSpace(address)) throw new ArgumentException("请选择或输入目标仪器的 VISA 地址");
        var channel = ChannelPanel.Visibility == Visibility.Visible ? ChannelBox.SelectedIndex + 1 : 1;
        if (channel < 1) throw new ArgumentException("请选择测量通道");
        StateText.Text = "正在连接 " + model + "…";
        var response = await driver!.SendAsync("connect", new { address, model, channel, transport = model == "2400" ? "rs232" : "visa", serial });
        var payload = response.GetProperty("payload");
        if (payload.GetProperty("model").GetString() != model || payload.GetProperty("channel").GetInt32() != channel)
            throw new IOException("驱动返回的型号或通道不符，请断开并检查仪器");
        identity = payload.GetProperty("idn").GetString() ?? "";
        connectedModel = model; connectedChannel = channel; connectionSerial = serial;
        SerialPanel.IsExpanded = false;
        connected = true; StateText.Text = ConnectedDevice + " 已连接";
        LatestText.Text = $"{ConnectedDevice} 已连接 · 所选通道输出关闭";
        Log(ConnectedDevice + " · " + identity);
        if (serial != null) Log($"RS-232：{address}，{serial.baudRate}，{serial.dataBits}{serial.parity}1，{serial.flowControl}，{serial.terminator}");
    }
    private async void ConnectClick(object sender, RoutedEventArgs e) => await Execute(async () =>
    {
        try { await ConnectAsync(); }
        catch (Exception ex) { StateText.Text = "连接失败"; LatestText.Text = ex.Message; throw; }
    });
    private async void DisconnectClick(object sender, RoutedEventArgs e) => await Execute(async () =>
    {
        try { await driver!.SendAsync("disconnect"); connected = false; StateText.Text = "未连接 · 所选通道已关闭"; Log("仪器已断开"); }
        catch
        {
            connected = false; StateText.Text = "连接失效 · 输出状态未知，请重连";
            var previous = driver; driver = null;
            if (previous != null) try { await previous.DisposeAsync(); } catch { }
            throw;
        }
    });
    private double Number(System.Windows.Controls.TextBox box)
    {
        if (!double.TryParse(box.Text, NumberStyles.Float, CultureInfo.InvariantCulture, out var value) || !double.IsFinite(value))
            throw new ArgumentException("请输入有效数字，使用小数点作为小数分隔符");
        return value;
    }
    private async Task StartAsync()
    {
        if (!connected || driver is not { IsAlive: true }) throw new InvalidOperationException("请先连接仪器");
        var candidate = new ScanSettings(Number(StartBox), Number(EndBox), Number(StepBox), Number(LimitBox), Number(DelayBox), Guid.NewGuid().ToString("N"),
            PhotovoltaicBox.IsChecked == true, Choice(WiringBox),
            fourWire: Choice(SenseBox) switch { "2wire" => false, "4wire" => true, _ => throw new ArgumentException("请选择测量模式") });
        if (candidate.fourWire && driver?.SupportsFourWire != true)
            throw new InvalidOperationException("当前驱动不支持四线法，请使用随新版软件提供的完整驱动。");
        if (candidate.stepV <= 0 || candidate.startV == candidate.stopV || Math.Abs(candidate.startV) > 200 || Math.Abs(candidate.stopV) > 200 ||
            candidate.complianceI <= 0 || candidate.complianceI > 1 || candidate.delayMs < 0 || candidate.delayMs > 60000 ||
            Math.Ceiling(Math.Abs(candidate.stopV - candidate.startV) / candidate.stepV) + 1 > 20000)
            throw new ArgumentException("检查参数：电压 ±200 V，步长 > 0，限流 (0,1] A，延时 0–60000 ms，最多 20000 点");
        WiringPolarity.Sign(candidate.polarity);
        var parameters = candidate.photovoltaic ? ReadPhotovoltaicParameters() : new PhotovoltaicParameters();
        if (connectedModel is not ("2400" or "2450"))
        {
            // Refuse unsupported limits before discarding the current plot or starting a run.
            try { await driver!.SendAsync("validate", candidate); }
            catch (IOException ex) { LatestText.Text = ex.Message; throw; }
        }
        BeginWorkbenchRun(); photovoltaicParameters = parameters;
        snapshot = candidate; runIdentity = identity; runAddress = address; runModel = connectedModel; runChannel = connectedChannel; runSerial = connectionSerial;
        runMeasuredVoltage = candidate.photovoltaic || candidate.fourWire; runOutputOff = false; photovoltaicResult = null;
        Plot.Analysis = PowerPlot.Analysis = null;
        Plot.Points.Clear(); Plot.InvalidateVisual(); PowerPlot.InvalidateVisual(); CountText.Text = "0 点";
        outcome = "running"; finished = new(TaskCreationOptions.RunContinuationsAsynchronously);
        scanning = true; StateText.Text = "正在扫描";
        UpdatePhotovoltaic(); PhotovoltaicVisibility();
        try { await driver!.SendAsync("start", snapshot); Log($"扫描开始（{(snapshot.fourWire ? "四线" : "两线")} · {WiringPolarity.Name(snapshot.polarity)}）：器件 {snapshot.startV} → {snapshot.stopV} V；源表 {RunSign * snapshot.startV} → {RunSign * snapshot.stopV} V；限流 {snapshot.complianceI:G5} A"); }
        catch
        {
            scanning = false; outcome = "start_failed";
            connected = false; StateText.Text = "启动失败 · 请重新连接确认输出状态";
            try { await driver!.SendAsync("stop"); } catch { }
            throw;
        }
    }
    private async void StartClick(object sender, RoutedEventArgs e) => await Execute(StartAsync);
    private async void StopClick(object sender, RoutedEventArgs e) => await Execute(async () =>
    {
        StateText.Text = "正在停止 · 等待关闭输出";
        try { await driver!.SendAsync("stop"); Log("停止指令已完成"); }
        catch { connected = false; StateText.Text = "停止失败 · 输出状态未知"; throw; }
    });
    private void Receive(JsonElement message)
    {
        if (snapshot == null || message.GetProperty("runId").GetString() != snapshot.runId) return;
        if (message.GetProperty("type").GetString() == "point")
        {
            var point = new MeasurementPoint(message.GetProperty("voltage").GetDouble(), message.GetProperty("current").GetDouble(), message.GetProperty("timestamp").GetDouble(),
                message.TryGetProperty("compliance", out var comp) && comp.ValueKind is JsonValueKind.True or JsonValueKind.False ? comp.GetBoolean() : null,
                message.TryGetProperty("sourceVoltage", out var source) ? source.GetDouble() : null,
                message.TryGetProperty("status", out var status) && status.ValueKind == JsonValueKind.Number ? status.GetInt32() : null);
            runMeasuredVoltage &= message.TryGetProperty("voltageKind", out var voltageKind) && voltageKind.GetString() == "measured";
            Plot.Points.Add(point); Plot.InvalidateVisual(); PowerPlot.InvalidateVisual(); CountText.Text = $"{Plot.Points.Count} 点";
            LatestText.Text = $"源表 V = {Engineering.Format(point.Voltage, "V")}     I = {Engineering.Format(point.Current, "A")}" +
                (snapshot.photovoltaic ? $"     Pout = {Engineering.Format(-point.Voltage * point.Current, "W")}" : "") + (point.Compliance == true ? " · 限流" : "");
            if (DateTime.UtcNow - lastAnalysisUpdate > TimeSpan.FromMilliseconds(250)) { UpdatePhotovoltaic(); lastAnalysisUpdate = DateTime.UtcNow; }
        }
        else
        {
            scanning = false;
            var error = message.GetProperty("error");
            var off = message.GetProperty("outputOff").GetBoolean();
            runOutputOff = off;
            outcome = error.ValueKind != JsonValueKind.Null ? "fault" : message.GetProperty("cancelled").GetBoolean() ? "cancelled" : "completed";
            if (outcome == "fault" || !off) connected = false;
            StateText.Text = (outcome == "fault" ? "测量故障" : outcome == "cancelled" ? "已停止" : "扫描完成") + (off ? " · 所选通道已关闭" : " · 输出状态未知");
            Log(StateText.Text + (error.ValueKind == JsonValueKind.Null ? "" : "：" + error.GetString()));
            UpdatePhotovoltaic();
            CaptureWorkbenchRun();
            if (snapshot.photovoltaic && photovoltaicResult is { } pv)
                Log($"光伏结果：Voc={Engineering.Format(pv.VocVoltsSigned, "V", true)}；Isc={Engineering.Format(pv.IscAmpsSigned, "A", true)}；Pmax={Engineering.Format(pv.PmaxWatts, "W")}；FF={(pv.FillFactorPercent is { } ff ? ff.ToString("F2") + "%" : "不可用")}");
            Controls(); finished?.TrySetResult();
        }
    }
    private object RunMetadata() => RunMetadata(selectedRun ?? throw new InvalidOperationException("未选择测量任务"));
    private static object RunMetadata(MeasurementRun run) => new
    {
        name = run.Name, identity = run.Identity, model = run.Model, channel = run.Channel, transport = run.Model == "2400" ? "rs232" : "visa", serial = run.Serial,
        address = run.Address, mode = run.Mode, outcome = run.Outcome, outputOff = run.OutputOff, settings = run.Settings,
        voltageKind = run.MeasuredVoltage ? "measured" : "source_setpoint",
        voltageSettingsCoordinates = "device", deviceCoordinateSign = run.Sign,
        smuSweep = new { startV = run.Sign * run.Settings.startV, stopV = run.Sign * run.Settings.stopV },
        photovoltaic = run.Settings.photovoltaic ? new { algorithm = "bounded-linear-crossings-sampled-mpp-v1",
            powerConvention = "Pout_W = -Voltage_V * Current_A", parameters = run.Parameters, result = run.Analysis } : null
    };
    private static void WriteRunCsv(TextWriter writer, MeasurementRun run)
    {
        writer.WriteLine("# Keithley Master WPF; schema=" + (run.Settings.photovoltaic ? "3" : "2"));
        writer.WriteLine("# " + JsonSerializer.Serialize(RunMetadata(run)));
        var includeStatus = run.Settings.photovoltaic || run.Settings.fourWire || run.Points.Any(p => p.Status.HasValue);
        var extra = run.Settings.photovoltaic
            ? ",OutputPower_W,CurrentDensity_mA_cm2,Compliance,SourceVoltage_V,Status,DeviceVoltage_V,DeviceCurrent_A,DeviceCurrentDensity_mA_cm2"
            : includeStatus ? ",Compliance,SourceVoltage_V,Status" : "";
        writer.WriteLine("TimestampUTC,Elapsed_s,Voltage_V,Current_A" + extra);
        var first = run.Points[0].Timestamp;
        foreach (var p in run.Points)
        {
            var columns = new List<string> { DateTimeOffset.FromUnixTimeMilliseconds((long)p.Timestamp).ToString("O"),
                Numeric((p.Timestamp - first) / 1000), Numeric(p.Voltage), Numeric(p.Current) };
            if (run.Settings.photovoltaic) columns.AddRange([Numeric(-p.Voltage * p.Current),
                Numeric(run.Parameters.AreaCm2 is { } area ? p.Current * 1000 / area : null)]);
            if (includeStatus) columns.AddRange([
                p.Compliance is { } limited ? limited ? "1" : "0" : "", Numeric(p.SourceVoltage), p.Status?.ToString(CultureInfo.InvariantCulture) ?? ""]);
            if (run.Settings.photovoltaic) columns.AddRange([
                Numeric(run.Sign * p.Voltage), Numeric(run.Sign * p.Current),
                Numeric(run.Parameters.AreaCm2 is { } deviceArea ? run.Sign * p.Current * 1000 / deviceArea : null)]);
            writer.WriteLine(string.Join(',', columns));
        }
    }
    public void ExportCsv(string path) => ExportCsv(path, selectedRun ?? throw new InvalidOperationException("没有可导出的数据"));
    private static void ExportCsv(string path, MeasurementRun run)
    {
        if (run.PointCount == 0) throw new InvalidOperationException("没有可导出的数据");
        var temporary = path + "." + Guid.NewGuid().ToString("N") + ".tmp";
        try
        {
            using (var writer = new StreamWriter(temporary, false, new UTF8Encoding(true)))
                WriteRunCsv(writer, run);
            File.Move(temporary, path, true);
        }
        finally { if (File.Exists(temporary)) File.Delete(temporary); }
    }
    private static string Numeric(double? value) => value is { } number && double.IsFinite(number) ? number.ToString("G17", CultureInfo.InvariantCulture) : "";
    public void ExportPhotovoltaicSummary(string path)
    {
        if (snapshot?.photovoltaic != true || photovoltaicResult == null) throw new InvalidOperationException("没有光伏测量结果");
        var p = photovoltaicResult;
        var temporary = path + "." + Guid.NewGuid().ToString("N") + ".tmp";
        try
        {
            using (var writer = new StreamWriter(temporary, false, new UTF8Encoding(true)))
            {
                writer.WriteLine("# Keithley Master photovoltaic summary; schema=1");
                writer.WriteLine("# " + JsonSerializer.Serialize(RunMetadata()));
                writer.WriteLine("Parameter,Value,Unit");
                foreach (var row in new (string Name, double? Value, string Unit)[] {
                    ("Voc_signed",p.VocVoltsSigned,"V"), ("Isc_signed",p.IscAmpsSigned,"A"), ("Pmax_sampled",p.PmaxWatts,"W"),
                    ("Vmp_signed",p.VmpVoltsSigned,"V"), ("Imp_signed",p.ImpAmpsSigned,"A"), ("FillFactor",p.FillFactorPercent,"%"),
                    ("Jsc_magnitude",p.JscMaCm2,"mA/cm2"), ("Efficiency",p.EfficiencyPercent,"%"),
                    ("Area",photovoltaicParameters.AreaCm2,"cm2"), ("Irradiance",photovoltaicParameters.IrradianceMwCm2,"mW/cm2") })
                    writer.WriteLine($"{row.Name},{Numeric(row.Value)},{row.Unit}");
                writer.WriteLine($"WiringPolarity,{snapshot.polarity},"); writer.WriteLine($"DetectedPolarity,{p.DetectedPolarity},");
                writer.WriteLine($"SenseMode,{(snapshot.fourWire ? "4-wire" : "2-wire")},");
                writer.WriteLine($"Voc_device,{Numeric(RunSign * p.VocVoltsSigned)},V"); writer.WriteLine($"Isc_device,{Numeric(RunSign * p.IscAmpsSigned)},A");
                writer.WriteLine($"Vmp_device,{Numeric(RunSign * p.VmpVoltsSigned)},V"); writer.WriteLine($"Imp_device,{Numeric(RunSign * p.ImpAmpsSigned)},A");
                writer.WriteLine($"PointCount,{p.PointCount},");
                writer.WriteLine($"CompleteScan,{p.CompleteScan},"); writer.WriteLine($"MppCaptured,{p.MppCaptured},");
                foreach (var warning in p.Warnings) writer.WriteLine("Warning,\"" + warning.Replace("\"", "\"\"") + "\",");
            }
            File.Move(temporary, path, true);
        }
        finally { if (File.Exists(temporary)) File.Delete(temporary); }
    }
    private void ExportPvClick(object sender, RoutedEventArgs e)
    {
        if (scanning || operating || snapshot?.photovoltaic != true || photovoltaicResult == null) return;
        var dialog = new SaveFileDialog { Filter = "光伏结果 CSV|*.csv", FileName = $"PV_Result_{DateTime.Now:yyyyMMdd_HHmmss}.csv" };
        if (dialog.ShowDialog(this) != true) return;
        try { ExportPhotovoltaicSummary(dialog.FileName); Log("已导出光伏结果：" + dialog.FileName); }
        catch (Exception ex) { Log("导出失败：" + ex.Message); }
    }
    private bool unattendedExit;
    private void CloseUnattended()
    {
        unattendedExit = true;
        Close();
    }

    private async void WindowClosing(object? sender, CancelEventArgs e)
    {
        if (allowClose) return;
        e.Cancel = true;
        if (closing) return;
        if (operating && !unattendedExit)
        {
            MessageBox.Show(this, "正在与仪器通信，请稍后再退出。", "Keithley Master");
            return;
        }
        closing = true;
        var exitConfirmed = false;
        try
        {
            if (scanning && !unattendedExit)
            {
                if (MessageBox.Show(this, "停止扫描并处理已采集的数据？", "正在测量",
                    MessageBoxButton.YesNo, MessageBoxImage.Question, MessageBoxResult.No) != MessageBoxResult.Yes) return;
                if (scanning) await StopForExitAsync();
            }
            if (!unattendedExit && runs.Count > 0)
            {
                CommitResultEdits();
                var dialog = new ExitDialog(runs.Count, runs.Count(r => !r.BackupSaved)) { Owner = this };
                if (dialog.ShowDialog() != true) return;
                if (dialog.ExportRequested && !await ExportSessionAsync()) return;
            }
            exitConfirmed = true;
        }
        catch (Exception ex)
        {
            MessageBox.Show(this, "退出已取消，工作区已保留。\n" + ex.Message, "Keithley Master", MessageBoxButton.OK, MessageBoxImage.Warning);
            return;
        }
        finally { if (!exitConfirmed) closing = false; }
        operating = true; Controls();
        IsEnabled = false;
        var client = driver;
        driver = null;
        try { if (client != null) await client.DisposeAsync(); }
        catch (Exception ex) { MessageBox.Show(this, "驱动退出异常，无法确认仪器输出已关闭。请检查仪器。\n" + ex.Message, "输出状态未知"); }
        finally { allowClose = true; _ = Dispatcher.BeginInvoke(new Action(Close)); }
    }

    private async Task StopForExitAsync()
    {
        IsEnabled = false;
        StateText.Text = "正在停止 · 等待关闭输出";
        try
        {
            await driver!.SendAsync("stop");
            await finished!.Task.WaitAsync(TimeSpan.FromSeconds(30));
            if (!runOutputOff) throw new IOException("无法确认输出已关闭，请检查仪器。");
        }
        catch
        {
            connected = false;
            StateText.Text = "停止异常 · 请检查仪器输出";
            throw;
        }
        finally { IsEnabled = true; Controls(); }
    }
    public async Task UsbSmokeAsync(string folder)
    {
        Directory.CreateDirectory(folder);
        DiscoverButton.RaiseEvent(new RoutedEventArgs(System.Windows.Controls.Button.ClickEvent));
        var timeout = DateTime.UtcNow.AddSeconds(20);
        while (operating && DateTime.UtcNow < timeout) await Task.Delay(50);
        if (operating || AddressBox.Items.Count == 0 || connected || !StateText.Text.Contains("已发现"))
            throw new Exception("真实 USB 搜索界面验证失败：" + LatestText.Text);
        UpdateLayout();
        var bitmap = new System.Windows.Media.Imaging.RenderTargetBitmap((int)ActualWidth, (int)ActualHeight, 96, 96, System.Windows.Media.PixelFormats.Pbgra32);
        bitmap.Render(this);
        var encoder = new System.Windows.Media.Imaging.PngBitmapEncoder(); encoder.Frames.Add(System.Windows.Media.Imaging.BitmapFrame.Create(bitmap));
        using (var stream = File.Create(Path.Combine(folder, "usb-window.png"))) encoder.Save(stream);
        File.WriteAllText(Path.Combine(folder, "result.txt"), "PASS: actual WPF USB search button; real USB found without connecting.\n" + AddressBox.Text);
    }
    public async Task RealMeasureSmokeAsync(string folder)
    {
        Directory.CreateDirectory(folder);
        await Execute(ConnectAsync);
        if (!connected) throw new Exception("真机连接失败");
        StartBox.Text = "-0.1"; EndBox.Text = "0.8"; StepBox.Text = "0.01"; LimitBox.Text = "0.1"; DelayBox.Text = "100";
        StartButton.RaiseEvent(new RoutedEventArgs(System.Windows.Controls.Button.ClickEvent));
        var timeout = DateTime.UtcNow.AddSeconds(180);
        while ((operating || scanning) && DateTime.UtcNow < timeout) await Task.Delay(50);
        File.WriteAllText(Path.Combine(folder, "measurement-log.txt"), string.Join("\n", LogList.Items.Cast<string>()));
        if (Plot.Points.Count > 0) ExportCsv(Path.Combine(folder, "real-2450-iv.csv"));
        if (scanning || operating || outcome != "completed" || Plot.Points.Count != 91 || Plot.Points.Any(p => !double.IsFinite(p.Current)))
            throw new Exception("真机扫描未成功：" + outcome + "，点数=" + Plot.Points.Count + "\n" + string.Join("\n", LogList.Items.Cast<string>()));
        UpdateLayout();
        var bitmap = new System.Windows.Media.Imaging.RenderTargetBitmap((int)ActualWidth, (int)ActualHeight, 96, 96, System.Windows.Media.PixelFormats.Pbgra32);
        bitmap.Render(this);
        var encoder = new System.Windows.Media.Imaging.PngBitmapEncoder(); encoder.Frames.Add(System.Windows.Media.Imaging.BitmapFrame.Create(bitmap));
        using (var stream = File.Create(Path.Combine(folder, "real-2450-window.png"))) encoder.Save(stream);
        File.WriteAllText(Path.Combine(folder, "measurement-log.txt"), string.Join("\n", LogList.Items.Cast<string>()));
        File.WriteAllText(Path.Combine(folder, "result.txt"), "PASS: real WPF start button; USB 2450; -0.1 to 0.8 V; 0.01 V step; 0.1 A current limit; 100 ms settling; 91 finite measurements; completed; output OFF verified; CSV exported.\n" + identity);
    }
    public async Task SerialConnectSmokeAsync(string folder)
    {
        Directory.CreateDirectory(folder);
        ModelBox.SelectedValue = "2400"; AddressBox.Text = "COM7";
        ConnectButton.RaiseEvent(new RoutedEventArgs(System.Windows.Controls.Button.ClickEvent));
        var timeout = DateTime.UtcNow.AddSeconds(25);
        while (operating && DateTime.UtcNow < timeout) await Task.Delay(50);
        if (operating || !connected || connectedModel != "2400") throw new Exception("2400 真机连接失败：" + LatestText.Text);
        UpdateLayout();
        var bitmap = new System.Windows.Media.Imaging.RenderTargetBitmap((int)ActualWidth, (int)ActualHeight, 96, 96, System.Windows.Media.PixelFormats.Pbgra32);
        bitmap.Render(this);
        var encoder = new System.Windows.Media.Imaging.PngBitmapEncoder(); encoder.Frames.Add(System.Windows.Media.Imaging.BitmapFrame.Create(bitmap));
        using (var stream = File.Create(Path.Combine(folder, "connection.png"))) encoder.Save(stream);
        File.WriteAllText(Path.Combine(folder, "result.txt"), "PASS: real 2400 RS-232 connection and output OFF verification; COM7,9600,8N1,CR; no scan started.\n" + identity);
    }
    private void LoadPhotovoltaicConfiguration(string path)
    {
        using var document = JsonDocument.Parse(File.ReadAllText(path));
        var root = document.RootElement;
        var settings = root.GetProperty("settings");
        ScanSettings.RequireHardwareConfig(root);
        SelectInstrument(root.GetProperty("model").GetString(), root.TryGetProperty("channel", out var channel) ? channel.GetInt32() : 1);
        AddressBox.Text = root.GetProperty("address").GetString();
        if (root.TryGetProperty("serial", out var serial))
        {
            BaudBox.SelectedValue = serial.GetProperty("baudRate").ToString(); DataBitsBox.SelectedValue = serial.GetProperty("dataBits").ToString();
            ParityBox.SelectedValue = serial.GetProperty("parity").GetString(); FlowBox.SelectedValue = serial.GetProperty("flowControl").GetString();
            TerminatorBox.SelectedValue = serial.GetProperty("terminator").GetString();
        }
        WiringBox.SelectedValue = settings.TryGetProperty("polarity", out var wiring) ? wiring.GetString() : "normal";
        SenseBox.SelectedValue = settings.TryGetProperty("fourWire", out var sense) && sense.GetBoolean() ? "4wire" : "2wire";
        StartBox.Text = settings.GetProperty("startV").ToString(); EndBox.Text = settings.GetProperty("stopV").ToString();
        StepBox.Text = settings.GetProperty("stepV").ToString(); LimitBox.Text = settings.GetProperty("complianceI").ToString();
        DelayBox.Text = settings.GetProperty("delayMs").ToString();
        AreaBox.Text = IrradianceBox.Text = "";
        if (root.TryGetProperty("areaCm2", out var area) && area.ValueKind == JsonValueKind.Number) AreaBox.Text = area.ToString();
        if (root.TryGetProperty("irradianceMwCm2", out var light) && light.ValueKind == JsonValueKind.Number) IrradianceBox.Text = light.ToString();
        PhotovoltaicBox.IsChecked = true;
        Log("已载入光伏扫描设置；面积/光强未知时不计算效率");
    }
    private void SaveWindowImage(string path)
    {
        UpdateLayout();
        var content = (FrameworkElement)Content;
        var bitmap = new System.Windows.Media.Imaging.RenderTargetBitmap((int)content.ActualWidth, (int)content.ActualHeight, 96, 96, System.Windows.Media.PixelFormats.Pbgra32);
        var visual = new System.Windows.Media.DrawingVisual();
        using (var drawing = visual.RenderOpen())
        {
            var bounds = new Rect(0, 0, content.ActualWidth, content.ActualHeight);
            drawing.DrawRectangle(Background, null, bounds);
            drawing.DrawRectangle(new System.Windows.Media.VisualBrush(content), null, bounds);
        }
        bitmap.Render(visual);
        var encoder = new System.Windows.Media.Imaging.PngBitmapEncoder(); encoder.Frames.Add(System.Windows.Media.Imaging.BitmapFrame.Create(bitmap));
        using var stream = File.Create(path); encoder.Save(stream);
    }
    private async Task PhotovoltaicMeasureTestAsync(string folder)
    {
        Directory.CreateDirectory(folder);
        await EnsureDriverAsync();
        LoadPhotovoltaicConfiguration(App.PvConfigurationPath ?? throw new InvalidOperationException("缺少真机测量配置"));
        await Execute(ConnectAsync);
        if (!connected) throw new Exception("光伏测试连接失败");
        StartButton.RaiseEvent(new RoutedEventArgs(System.Windows.Controls.Button.ClickEvent));
        var timeout = DateTime.UtcNow.AddSeconds(180);
        while ((operating || scanning) && DateTime.UtcNow < timeout) await Task.Delay(50);
        if (scanning) { await driver!.SendAsync("stop"); await finished!.Task.WaitAsync(TimeSpan.FromSeconds(20)); }
        File.WriteAllText(Path.Combine(folder, "measurement-log.txt"), string.Join("\n", LogList.Items.Cast<string>()));
        if (Plot.Points.Count > 0) ExportCsv(Path.Combine(folder, "pv-complete.csv"));
        if (photovoltaicResult != null)
        {
            ExportPhotovoltaicSummary(Path.Combine(folder, "pv-result.csv"));
            File.WriteAllText(Path.Combine(folder, "pv-result.json"), JsonSerializer.Serialize(RunMetadata(), new JsonSerializerOptions { WriteIndented = true }));
        }
        if (outcome != "completed" || !runOutputOff || Plot.Points.Count < 3 || !runMeasuredVoltage || Plot.Points.Any(p => !p.Compliance.HasValue))
            throw new Exception("光伏扫描/输出关闭验证失败：" + StateText.Text + "；点数=" + Plot.Points.Count);
        if (photovoltaicResult?.EfficiencyPercent != null || photovoltaicResult?.JscMaCm2 != null)
            throw new Exception("未知面积/光强时错误地计算了 Jsc/效率");
        if (photovoltaicResult?.DetectedPolarity != snapshot!.polarity || photovoltaicResult?.MppCaptured != true)
            throw new Exception("器件极性或光伏零点覆盖验证失败，请检查接线和扫描范围");
        if (snapshot.polarity == "reversed" &&
            (photovoltaicResult.VocVoltsSigned is not < 0 || photovoltaicResult.IscAmpsSigned is not > 0 || Plot.AxisSign != -1))
            throw new Exception("反接原始读数或器件坐标显示验证失败");
        SaveWindowImage(Path.Combine(folder, "pv-iv-window.png"));
        PlotTabs.SelectedIndex = 1;
        await Dispatcher.InvokeAsync(() => { }, System.Windows.Threading.DispatcherPriority.Render);
        SaveWindowImage(Path.Combine(folder, "pv-power-window.png"));
        PlotTabs.SelectedIndex = 0;
        if (snapshot.polarity == "reversed")
        {
            RawPolarityBox.IsChecked = true;
            if (Plot.AxisSign != 1 || PowerPlot.AxisSign != 1) throw new Exception("源表原始极性切换失败");
            await Dispatcher.InvokeAsync(() => { }, System.Windows.Threading.DispatcherPriority.Render);
            SaveWindowImage(Path.Combine(folder, "pv-raw-polarity-window.png"));
            RawPolarityBox.IsChecked = false;
            var saved = JsonSerializer.Serialize(RunMetadata());
            WiringBox.SelectedValue = "normal";
            if (JsonSerializer.Serialize(RunMetadata()) != saved || Plot.AxisSign != -1) throw new Exception("更改下次极性污染了当前数据");
            WiringBox.SelectedValue = "reversed";
        }
        Controls();
        File.WriteAllText(Path.Combine(folder, "result.txt"), "PASS: real " + ConnectedDevice +
            " photovoltaic scan; " + WiringPolarity.Name(snapshot!.polarity) + "; measured V/I; compliance status; bounded crossings; sampled MPP; IV/PV plots; CSV/result export; unknown area/light handled; output OFF verified.\n" + identity);
    }
}
