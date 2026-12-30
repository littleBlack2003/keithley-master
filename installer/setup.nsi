; SPDX-FileCopyrightText: 2026 littleBlack2003
; SPDX-License-Identifier: Apache-2.0

Unicode true
!include "MUI2.nsh"
!include "LogicLib.nsh"
!include "x64.nsh"

Name "Keithley Master"
!ifdef VERIFY_BUILD
  OutFile "output\KeithleyMaster-ExtractionTest.exe"
  RequestExecutionLevel user
!else
  OutFile "output\KeithleyMaster-Setup-Offline.exe"
  RequestExecutionLevel admin
!endif
InstallDir "$PROGRAMFILES64\Keithley Master"
SetCompressor lzma
SetCompressorDictSize 8
ShowInstDetails show
ShowUninstDetails show
!define MUI_ABORTWARNING
!define MUI_WELCOMEPAGE_TEXT "支持 Keithley 2400、2450，新增 Keithley 2600 和 Keysight B2900 系列实验性驱动，包含 I-V 扫描和光伏性能分析。已包含 Python、PySerial、PyVISA 和 .NET，无需联网下载组件。$\r$\n$\r$\n2400 串口连接无需 NI-VISA。VISA 连接可选择安装随包附带的 NI-VISA 离线运行时。"
!define MUI_FINISHPAGE_TEXT "安装结束。$\r$\n$\r$\n2400：选择 RS-232 型号和 COM 端口，核对波特率及结束符。$\r$\n2450：使用 USB-B 线，将仪器语言设为 TSP；按 NI 安装器要求重启。$\r$\n2600 / B2900：详见 README。请独占仪器并确认通道；只核验所选通道关闭。$\r$\n$\r$\n扫描前请核对接线、量程和样品允许的电压与电流。"
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_COMPONENTS
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "SimpChinese"

Section "Keithley Master 测量软件（必需）" SECAPP
  SectionIn RO
  SetOutPath "$INSTDIR"
  File /r "..\publish\*.*"
  FileOpen $0 "$INSTDIR\.keithley-install-marker" w
  FileWrite $0 "KeithleyMaster-WPF-1"
  FileClose $0
  WriteUninstaller "$INSTDIR\Uninstall.exe"
!ifndef VERIFY_BUILD
  SetRegView 64
  WriteRegStr HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\KeithleyMasterWPF" "DisplayName" "Keithley Master"
  WriteRegStr HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\KeithleyMasterWPF" "DisplayVersion" "1.5.1"
  WriteRegStr HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\KeithleyMasterWPF" "InstallLocation" "$INSTDIR"
  WriteRegStr HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\KeithleyMasterWPF" "UninstallString" '$\"$INSTDIR\Uninstall.exe$\"'
  WriteRegDWORD HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\KeithleyMasterWPF" "NoModify" 1
  WriteRegDWORD HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\KeithleyMasterWPF" "NoRepair" 1
  SetShellVarContext all
  CreateDirectory "$SMPROGRAMS\Keithley Master"
  CreateShortcut "$SMPROGRAMS\Keithley Master\Keithley Master.lnk" "$INSTDIR\KeithleyMaster.exe"
  CreateShortcut "$DESKTOP\Keithley Master.lnk" "$INSTDIR\KeithleyMaster.exe"
!endif
SectionEnd

Section "NI-VISA 离线运行时（VISA 连接使用；2400 串口可不选）" SECNI
!ifndef VERIFY_BUILD
  InitPluginsDir
  SetOutPath "$PLUGINSDIR\NI-Runtime"
  ; NI packages are already compressed; store them unchanged.
  SetCompress off
  File /r "ni-runtime-offline\*.*"
  SetCompress auto
  DetailPrint "正在启动 NI 原厂离线安装器。请在其窗口中完成许可确认和驱动安装。"
  ExecWait '$\"$PLUGINSDIR\NI-Runtime\Install.exe$\"' $0
  ${If} $0 == 3010
    SetRebootFlag true
  ${ElseIf} $0 == 1641
    SetRebootFlag true
  ${ElseIf} $0 != 0
    MessageBox MB_ICONEXCLAMATION "NI 安装器退出码：$0。驱动安装未确认完成，请检查 NI 窗口提示或重新运行安装包。"
    SetErrorLevel 2
    Abort
  ${Else}
    nsExec::ExecToStack '$\"$INSTDIR\driver\keithley-driver.exe$\" --check-visa'
    Pop $0
    Pop $1
    ${If} $0 != 0
      DetailPrint $1
      MessageBox MB_ICONEXCLAMATION "VISA 初始化未通过。若 NI 安装器要求重新启动，请重启后再试；否则重新运行驱动安装。"
      SetRebootFlag true
    ${Else}
      DetailPrint "VISA 初始化通过。"
    ${EndIf}
  ${EndIf}
!endif
SectionEnd

Function .onInit
  ${IfNot} ${RunningX64}
    MessageBox MB_ICONSTOP "本软件仅支持 Windows x64。"
    Abort
  ${EndIf}
FunctionEnd

Section "Uninstall"
  IfFileExists "$INSTDIR\.keithley-install-marker" 0 invalid
  FileOpen $0 "$INSTDIR\.keithley-install-marker" r
  FileRead $0 $1
  FileClose $0
  StrCmp $1 "KeithleyMaster-WPF-1" 0 invalid
  !include "uninstall-files.nsh"
  Delete "$INSTDIR\.keithley-install-marker"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
!ifndef VERIFY_BUILD
  SetRegView 64
  DeleteRegKey HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\KeithleyMasterWPF"
  SetShellVarContext all
  Delete "$SMPROGRAMS\Keithley Master\Keithley Master.lnk"
  RMDir "$SMPROGRAMS\Keithley Master"
  Delete "$DESKTOP\Keithley Master.lnk"
!endif
  Goto done
invalid:
  MessageBox MB_ICONSTOP "安装目录标识不匹配，已停止卸载。"
  Abort
done:
SectionEnd

!insertmacro MUI_FUNCTION_DESCRIPTION_BEGIN
  !insertmacro MUI_DESCRIPTION_TEXT ${SECAPP} "支持 2400 和 2450，新增 2600、B2900 系列实验性驱动，包含 I-V 扫描、实时曲线、停止和 CSV 导出。运行时已内置。"
  !insertmacro MUI_DESCRIPTION_TEXT ${SECNI} "包含 NI-VISA Runtime 2026 Q3、USB 支持及所有必需依赖。已有可用 VISA 驱动的电脑可取消此项。原厂许可协议由 NI 安装器显示。"
!insertmacro MUI_FUNCTION_DESCRIPTION_END
