$ErrorActionPreference = "Continue"
Add-Type @"
using System;
using System.Runtime.InteropServices;
public class WinFocus2 {
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hWnd);
  [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);
  [DllImport("user32.dll")] public static extern bool BringWindowToTop(IntPtr hWnd);
  [DllImport("user32.dll")] public static extern IntPtr FindWindow(string lpClassName, string lpWindowName);
}
"@

$word = $null
try { $word = [Runtime.InteropServices.Marshal]::GetActiveObject("Word.Application") } catch {}
if (-not $word) { Write-Host "NO_WORD_COM"; exit 1 }

$word.Visible = $true
try { $word.Activate() } catch {}
$hwnd = [IntPtr]$word.Hwnd
Write-Host ("COM_HWND=" + $hwnd + " docs=" + $word.Documents.Count)

[WinFocus2]::ShowWindow($hwnd, 3) | Out-Null  # SW_MAXIMIZE
[WinFocus2]::BringWindowToTop($hwnd) | Out-Null
[WinFocus2]::SetForegroundWindow($hwnd) | Out-Null

# Also try titled windows
foreach ($title in @("Microsoft Word", "Word", "Sign in", "Open")) {
  $h = [WinFocus2]::FindWindow($null, $title)
  if ($h -ne [IntPtr]::Zero) {
    Write-Host ("Found titled window '" + $title + "' hwnd=" + $h)
    [WinFocus2]::ShowWindow($h, 9) | Out-Null
    [WinFocus2]::SetForegroundWindow($h) | Out-Null
  }
}

try { (New-Object -ComObject WScript.Shell).AppActivate("Word") | Out-Null } catch {}
Write-Host "focus attempted"
