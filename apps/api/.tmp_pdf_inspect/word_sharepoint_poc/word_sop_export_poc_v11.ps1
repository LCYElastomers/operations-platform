# POC v11: Open SharePoint SOP via ms-word: protocol (uses Office auth), then SaveAs DOCX.
$ErrorActionPreference = "Stop"

$SharePointUrl = "https://lcygroup365.sharepoint.com/sites/Procedures/procedure/Documents/Production/SBS and SIS Operations Procedures/Standard Operating Procedures/100 Area/SOP 100.10.1.DOC"
$WorkDir = Join-Path $env:TEMP ("word-sop-poc-" + [guid]::NewGuid().ToString("N").Substring(0, 8))
New-Item -ItemType Directory -Path $WorkDir | Out-Null
$DocxPath = Join-Path $WorkDir "SOP-100.10.1-local.docx"
$LogPath = Join-Path $WorkDir "poc-log.txt"
$ReportPath = Join-Path $WorkDir "poc-report.json"

function Write-Log([string]$Message) {
    $line = "{0:u}  {1}" -f (Get-Date).ToUniversalTime(), $Message
    [System.IO.File]::AppendAllText($LogPath, $line + [Environment]::NewLine)
    Write-Host $line
}

$report = [ordered]@{
    sopNumber            = "100.10.1"
    sharePointUrl        = $SharePointUrl
    wordOpenedUrl        = $false
    openMethod           = "ms-word:ofv|u|"
    docxSaved            = $false
    pdfExportSucceeded   = $false
    pdfExportAttempted   = $false
    exportMethod         = $null
    docxPath             = $DocxPath
    docxByteSize         = $null
    wordPageCount        = $null
    wordWordCount        = $null
    pdfMakerPresent      = $false
    pdfMakerConnected    = $false
    formattingNotes      = $null
    companionSuitability = $null
    error                = $null
    workDir              = $WorkDir
}

$word = $null
$src = $null
$dst = $null

try {
    Write-Log "WorkDir=$WorkDir"
    $protocol = "ms-word:ofv|u|" + $SharePointUrl
    Write-Log "Launching $protocol"
    Start-Process $protocol

    # Wait for Word + document
    $deadline = (Get-Date).AddSeconds(45)
    do {
        Start-Sleep -Milliseconds 800
        try { $word = [Runtime.InteropServices.Marshal]::GetActiveObject("Word.Application") } catch { $word = $null }
        if ($word -and $word.Documents.Count -gt 0) { break }
    } while ((Get-Date) -lt $deadline)

    if (-not $word) {
        # Fallback create/attach
        try { $word = New-Object -ComObject Word.Application } catch {}
    }
    if (-not $word) { throw "Word did not start via ms-word protocol" }

    $word.Visible = $true
    Write-Log ("Word attached docs=" + $word.Documents.Count)

    foreach ($addin in @($word.COMAddIns)) {
        Write-Log ("Addin $($addin.ProgId) connected=$($addin.Connect)")
        if ($addin.ProgId -like "*PDFMaker*") {
            $report.pdfMakerPresent = $true
            $report.pdfMakerConnected = [bool]$addin.Connect
        }
    }

    $deadline2 = (Get-Date).AddSeconds(30)
    while ($word.Documents.Count -lt 1 -and (Get-Date) -lt $deadline2) {
        Start-Sleep -Milliseconds 500
    }
    if ($word.Documents.Count -lt 1) { throw "No document opened via ms-word protocol" }

    $src = $word.Documents.Item(1)
    $report.wordOpenedUrl = $true
    $report.wordPageCount = [int]$src.ComputeStatistics(2)
    $report.wordWordCount = [int]$src.ComputeStatistics(0)
    Write-Log ("Opened doc name=$($src.Name) pages=$($report.wordPageCount) words=$($report.wordWordCount) path=$($src.FullName)")

    if ($report.wordWordCount -lt 10) {
        throw "Opened document looks empty/invalid (words=$($report.wordWordCount))"
    }

    $word.DisplayAlerts = 0
    $dst = $word.Documents.Add()
    $src.Content.Copy()
    $dst.Range(0, 0).Paste()
    Start-Sleep -Milliseconds 700

    Write-Log "SaveAs DOCX -> $DocxPath"
    $dst.SaveAs([string]$DocxPath, 16)
    if (-not (Test-Path $DocxPath)) { $dst.SaveAs([string]$DocxPath, 12) }
    if (-not (Test-Path $DocxPath)) { throw "DOCX missing" }

    $report.docxSaved = $true
    $report.docxByteSize = (Get-Item $DocxPath).Length
    $report.exportMethod = "ms-word_protocol_copy_paste_SaveAs_DOCX"
    Write-Log "DOCX bytes=$($report.docxByteSize)"

    $dst.Close($false); $dst = $null
    $src.Close($false); $src = $null

    $report.pdfExportAttempted = $false
    $report.formattingNotes = "Opened SharePoint SOP via ms-word:ofv protocol ($($report.wordPageCount) pages / $($report.wordWordCount) words) and saved local DOCX. PDF skipped (Adobe PDFMaker)."
    $report.companionSuitability = "ms-word protocol can reopen SharePoint docs with Office auth when COM Documents.Open(URL) is brittle. PDF still blocked by PDFMaker on this PC."
    Write-Log "POC finished."
}
catch {
    $detail = $_.Exception.Message
    try { $detail += (" | hr=0x{0:X8}" -f ($_.Exception.HResult -band 0xFFFFFFFF)) } catch {}
    $report.error = $detail
    Write-Log ("ERROR: " + $detail)
}
finally {
    if ($dst) { try { $dst.Close($false) } catch {} }
    if ($src) { try { $src.Close($false) } catch {} }
    if ($word) {
        try {
            while ($word.Documents.Count -gt 0) {
                try { $word.Documents.Item(1).Close($false) } catch { break }
            }
            $word.Quit($false)
        } catch {}
        try { [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($word) } catch {}
    }
    [GC]::Collect(); [GC]::WaitForPendingFinalizers()
}

($report | ConvertTo-Json -Depth 6) | Set-Content $ReportPath -Encoding UTF8
Write-Host "REPORT_JSON=$ReportPath"
Write-Host "WORKDIR=$WorkDir"
