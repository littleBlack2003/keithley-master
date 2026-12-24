// SPDX-FileCopyrightText: 2026 littleBlack2003
// SPDX-License-Identifier: Apache-2.0

using System.Windows;

namespace KeithleyMaster;

public partial class ExitDialog : Window
{
    public bool ExportRequested { get; private set; }

    public ExitDialog(int count, int missingBackups)
    {
        InitializeComponent();
        Heading.Text = $"如何处理本次的 {count} 项测量结果？";
        if (missingBackups > 0)
        {
            Warning.Text = $"有 {missingBackups} 项未成功备份，清除后可能丢失。建议先导出全部。";
            Warning.Visibility = Visibility.Visible;
        }
    }

    private void ClearClick(object sender, RoutedEventArgs e) => DialogResult = true;

    private void ExportClick(object sender, RoutedEventArgs e)
    {
        ExportRequested = true;
        DialogResult = true;
    }
}
