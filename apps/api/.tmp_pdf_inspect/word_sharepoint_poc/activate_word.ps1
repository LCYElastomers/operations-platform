$ErrorActionPreference = "Continue"
$word = $null
try { $word = [Runtime.InteropServices.Marshal]::GetActiveObject("Word.Application") } catch {}
if (-not $word) { Write-Host "no active word"; exit 1 }
$word.Visible = $true
$word.Activate()
Write-Host ("Visible=" + $word.Visible + " docs=" + $word.Documents.Count)
try {
    $hwnd = $word.Hwnd
    Add-Type @"
using System;
using System.Runtime.InteropServices;
public class WinFocus {
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hWnd);
  [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);
}
"@
    [WinFocus]::ShowWindow([IntPtr]$hwnd, 9) | Out-Null
    [WinFocus]::SetForegroundWindow([IntPtr]$hwnd) | Out-Null
    Write-Host ("hwnd=" + $hwnd)
} catch {
    Write-Host ("focus err: " + $_.Exception.Message)
}
