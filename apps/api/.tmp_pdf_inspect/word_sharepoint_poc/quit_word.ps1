$ErrorActionPreference = "Continue"
$word = $null
try {
    $word = [Runtime.InteropServices.Marshal]::GetActiveObject("Word.Application")
} catch {}
if (-not $word) {
    Write-Host "No active Word COM object"
    Get-Process WINWORD -ErrorAction SilentlyContinue | ForEach-Object { Write-Host ("orphan PID=" + $_.Id) }
    exit 0
}
Write-Host ("docs=" + $word.Documents.Count)
while ($word.Documents.Count -gt 0) {
    try { $word.Documents.Item(1).Close($false) } catch { break }
}
try { $word.Quit($false) } catch { Write-Host ("Quit error: " + $_.Exception.Message) }
Start-Sleep -Seconds 2
$left = Get-Process WINWORD -ErrorAction SilentlyContinue
if ($left) {
    Write-Host ("Word still running: " + (($left | ForEach-Object { $_.Id }) -join ","))
} else {
    Write-Host "Word quit cleanly"
}
