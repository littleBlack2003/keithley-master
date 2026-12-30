// SPDX-FileCopyrightText: 2026 littleBlack2003
// SPDX-License-Identifier: Apache-2.0

using System.Collections.Concurrent;
using System.Diagnostics;
using System.IO;
using System.Text;
using System.Text.Json;

namespace KeithleyMaster;

public sealed class DriverClient : IAsyncDisposable
{
    private Process? process;
    private readonly SemaphoreSlim writeLock = new(1);
    private readonly ConcurrentDictionary<string, TaskCompletionSource<JsonElement>> pending = new();
    private readonly TaskCompletionSource ready = new(TaskCreationOptions.RunContinuationsAsynchronously);
    public event Action<JsonElement>? Message;
    public event Action<string>? Failed;
    public bool IsAlive => process is { HasExited: false };
    public bool SupportsFourWire { get; private set; }
    public IReadOnlyDictionary<string, int> Channels { get; private set; } = new Dictionary<string, int>();

    public async Task LaunchAsync()
    {
        var executable = Path.Combine(AppContext.BaseDirectory, "driver", "keithley-driver.exe");
        if (!File.Exists(executable)) throw new IOException("内置驱动文件缺失，请完整解压软件压缩包后运行");
        var info = new ProcessStartInfo(executable) { UseShellExecute = false, CreateNoWindow = true,
            RedirectStandardInput = true, RedirectStandardOutput = true, RedirectStandardError = true,
            StandardInputEncoding = new UTF8Encoding(false), StandardOutputEncoding = Encoding.UTF8, StandardErrorEncoding = Encoding.UTF8 };
        info.Environment["PYTHONIOENCODING"] = "utf-8";
        process = Process.Start(info) ?? throw new IOException("无法启动 Python");
        _ = ReadAsync(process);
        _ = ErrorsAsync(process);
        await ready.Task.WaitAsync(TimeSpan.FromSeconds(15));
    }

    private void Fail(string error)
    {
        ready.TrySetException(new IOException(error));
        foreach (var item in pending.Values) item.TrySetException(new IOException(error));
        Failed?.Invoke(error);
    }

    private async Task ErrorsAsync(Process p)
    {
        try { while (await p.StandardError.ReadLineAsync() is { } line) Failed?.Invoke(line); }
        catch (Exception e) { Failed?.Invoke(e.Message); }
    }

    private async Task ReadAsync(Process p)
    {
        try
        {
            while (await p.StandardOutput.ReadLineAsync() is { } line)
            {
                using var doc = JsonDocument.Parse(line);
                var message = doc.RootElement.Clone();
                var type = message.GetProperty("type").GetString();
                if (type == "ready")
                {
                    if (!message.TryGetProperty("hardwareOnly", out var hardware) || hardware.ValueKind != JsonValueKind.True)
                    {
                        ready.TrySetException(new IOException("驱动版本不匹配，请完整解压新版软件后再连接仪器。"));
                        continue;
                    }
                    SupportsFourWire = message.TryGetProperty("supportsFourWire", out var support) && support.ValueKind == JsonValueKind.True;
                    Channels = message.GetProperty("channels").EnumerateObject().ToDictionary(m => m.Name, m => m.Value.GetInt32());
                    ready.TrySetResult();
                }
                else if (type == "response")
                {
                    var id = message.GetProperty("id").GetString();
                    if (id != null && pending.TryRemove(id, out var tcs))
                    {
                        if (message.GetProperty("ok").GetBoolean()) tcs.TrySetResult(message);
                        else tcs.TrySetException(new IOException(message.GetProperty("error").GetString()));
                    }
                }
                else Message?.Invoke(message);
            }
            Fail("驱动已退出；仪器输出状态未知，请检查仪器");
        }
        catch (Exception e) { Fail(e.Message); }
    }

    public async Task<JsonElement> SendAsync(string action, object? payload = null)
    {
        if (process == null || process.HasExited) throw new IOException("驱动未运行");
        var id = Guid.NewGuid().ToString("N");
        var completion = new TaskCompletionSource<JsonElement>(TaskCreationOptions.RunContinuationsAsynchronously);
        pending[id] = completion;
        try
        {
            await writeLock.WaitAsync();
            try { await process.StandardInput.WriteLineAsync(JsonSerializer.Serialize(new { id, action, payload }));
                await process.StandardInput.FlushAsync(); }
            finally { writeLock.Release(); }
            return await completion.Task.WaitAsync(TimeSpan.FromSeconds(30));
        }
        finally { pending.TryRemove(id, out _); }
    }

    public async ValueTask DisposeAsync()
    {
        if (process == null) return;
        try { if (!process.HasExited) { await SendAsync("shutdown"); await process.WaitForExitAsync().WaitAsync(TimeSpan.FromSeconds(5)); } }
        finally { if (!process.HasExited) process.Kill(true); process.Dispose(); process = null; }
    }
}
