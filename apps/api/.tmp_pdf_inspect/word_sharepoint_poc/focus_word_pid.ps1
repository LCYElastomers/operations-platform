$ErrorActionPreference = "Continue"
Add-Type @"
using System;
using System.Runtime.InteropServices;
public class WinFocus3 {
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hWnd);
  [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);
  [DllImport("user32.dll")] public static extern bool BringWindowToTop(IntPtr hWnd);
  [DllImport("user32.dll")] public static extern bool EnumWindows(EnumWindowsProc lpEnumFunc, IntPtr lParam);
  public delegate bool EnumWindowsProc(IntPtr hWnd, IntPtr lParam);
  [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint processId);
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr hWnd);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetWindowText(IntPtr hWnd, System.Text.StringBuilder lpString, int nMaxCount);
}
"@

$targets = @(Get-Process WINWORD -ErrorAction SilentlyContinue)
if (-not $targets) { Write-Host "NO_WINWORD"; exit 0 }
foreach ($p in $targets) {
  Write-Host ("WINWORD pid=" + $p.Id + " MainWindowHandle=" + $p.MainWindowHandle + " Title=" + $p.MainWindowTitle)
  if ($p.MainWindowHandle -ne 0) {
    $h = [IntPtr]$p.MainWindowHandle
    [WinFocus3]::ShowWindow($h, 9) | Out-Null
    [WinFocus3]::BringWindowToTop($h) | Out-Null
    [WinFocus3]::SetForegroundWindow($h) | Out-Null
  }
}

# Enumerate all visible windows owned by WINWORD PIDs
$pids = New-Object 'System.Collections.Generic.HashSet[uint]'
foreach ($p in $targets) { [void]$pids.Add([uint]$p.Id) }
$script:found = @()
$cb = [WinFocus3+EnumWindowsProc]{
  param([IntPtr]$hWnd, [IntPtr]$lParam)
  if (-not [WinFocus3]::IsWindowVisible($hWnd)) { return $true }
  $procId = [uint]0
  [void][WinFocus3]::GetWindowThreadProcessId($hWnd, [ref]$procId)
  if (-not $pids.Contains($procId)) { return $true }
  $sb = New-Object System.Text.StringBuilder 512
  [void][WinFocus3]::GetWindowText($hWnd, $sb, $sb.Capacity)
  $title = $sb.ToString()
  Write-Host ("WINWORD_HWND=" + $hWnd + " pid=" + $procId + " title=[" + $title + "]")
  [WinFocus3]::ShowWindow($hWnd, 9) | Out-Null
  [WinFocus3]::SetForegroundWindow($hWnd) | Out-Null
  return $true
}
[WinFocus3]::EnumWindows($cb, [IntPtr]::Zero) | Out-Null
Write-Host "done"
