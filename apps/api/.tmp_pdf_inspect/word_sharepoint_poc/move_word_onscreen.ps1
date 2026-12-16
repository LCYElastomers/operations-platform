$ErrorActionPreference = "Continue"
Add-Type @"
using System;
using System.Runtime.InteropServices;
public class WinMove {
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hWnd);
  [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);
  [DllImport("user32.dll")] public static extern bool MoveWindow(IntPtr hWnd, int X, int Y, int nWidth, int nHeight, bool bRepaint);
  [DllImport("user32.dll")] public static extern bool IsIconic(IntPtr hWnd);
}
"@

$p = Get-Process WINWORD -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $p) { Write-Host "NO_WINWORD"; exit 0 }
$h = [IntPtr]$p.MainWindowHandle
Write-Host ("pid=" + $p.Id + " hwnd=" + $h + " title=" + $p.MainWindowTitle + " iconic=" + [WinMove]::IsIconic($h))
[WinMove]::ShowWindow($h, 9) | Out-Null   # SW_RESTORE
[WinMove]::MoveWindow($h, 80, 80, 1400, 900, $true) | Out-Null
[WinMove]::SetForegroundWindow($h) | Out-Null
Start-Sleep -Milliseconds 500
$p2 = Get-Process -Id $p.Id -ErrorAction SilentlyContinue
Write-Host ("after title=" + $p2.MainWindowTitle)
