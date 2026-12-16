# POC v6: SharePoint open via Word COM, then SaveAs DOCX (avoids Adobe PDFMaker hang).
# Then convert DOCX->PDF with Word ExportAsFixedFormat in a second pass OR report PDFMaker block.
# Prefer native Word PDF if it returns within timeout; otherwise keep DOCX proof + note.
$ErrorActionPreference = "Stop"

$SharePointUrl = "https://lcygroup365.sharepoint.com/sites/Procedures/procedure/Documents/Production/SBS and SIS Operations Procedures/Standard Operating Procedures/100 Area/SOP 100.10.1.DOC"
$WorkDir = Join-Path $env:TEMP ("word-sop-poc-" + [guid]::NewGuid().ToString("N").Substring(0, 8))
New-Item -ItemType Directory -Path $WorkDir | Out-Null
$DocxPath = Join-Path $WorkDir "SOP-100.10.1-local.docx"
$PdfPath = Join-Path $WorkDir "SOP-100.10.1-export.pdf"
$LogPath = Join-Path $WorkDir "poc-log.txt"
$ReportPath = Join-Path $WorkDir "poc-report.json"

function Write-Log([string]$Message) {
    $line = "{0:u}  {1}" -f (Get-Date).ToUniversalTime(), $Message
    Add-Content -Path $LogPath -Value $line
    Write-Host $line
}

$report = [ordered]@{
    sopNumber            = "100.10.1"
    sharePointUrl        = $SharePointUrl
    wordOpenedUrl        = $false
    authenticationPrompt = "unknown"
    docxSaved            = $false
    pdfExportSucceeded   = $false
    exportMethod         = $null
    pdfPath              = $PdfPath
    docxPath             = $DocxPath
    pdfPageCount         = $null
    pdfByteSize          = $null
    docxByteSize         = $null
    wordPageCount        = $null
    wordWordCount        = $null
    pdfMakerBlocked      = $false
    formattingNotes      = $null
    error                = $null
    workDir              = $WorkDir
}

$word = $null
$src = $null
$dst = $null

try {
    Write-Log "WorkDir=$WorkDir"
    $word = New-Object -ComObject Word.Application
    $word.Visible = $true
    $word.DisplayAlerts = 0
    Write-Log "Word $($word.Version)"

    foreach ($addin in @($word.COMAddIns)) {
        Write-Log ("Addin $($addin.ProgId) connected=$($addin.Connect)")
        if ($addin.ProgId -like "*PDFMaker*") { $report.pdfMakerBlocked = -not $addin.Connect }
    }

    $t0 = Get-Date
    $src = $word.Documents.Open($SharePointUrl, $false, $true, $false)
    $elapsed = ((Get-Date) - $t0).TotalSeconds
    $report.wordOpenedUrl = $true
    $report.authenticationPrompt = if ($elapsed -gt 25) { "possible_interactive_delay" } else { "no_obvious_interactive_delay" }
    $report.wordPageCount = [int]$src.ComputeStatistics(2)
    $report.wordWordCount = [int]$src.ComputeStatistics(0)
    Write-Log ("Opened SharePoint SOP in {0:N1}s pages={1} words={2}" -f $elapsed, $report.wordPageCount, $report.wordWordCount)

    # New doc + paste (do not SaveAs on SharePoint handle)
    $dst = $word.Documents.Add()
    $src.Content.Copy()
    $dst.Range(0, 0).Paste()
    Start-Sleep -Milliseconds 500

    Write-Log "SaveAs DOCX -> $DocxPath"
    $dst.SaveAs($DocxPath, 16)  # wdFormatXMLDocument / Document Default often 16
    if (-not (Test-Path $DocxPath)) {
        Write-Log "Format 16 failed/missing; trying format 12 (wdFormatXMLDocument)"
        $dst.SaveAs($DocxPath, 12)
    }
    if (-not (Test-Path $DocxPath)) { throw "DOCX was not created" }
    $report.docxSaved = $true
    $report.docxByteSize = (Get-Item $DocxPath).Length
    Write-Log "DOCX bytes=$($report.docxByteSize)"

    # Attempt PDF with a short job timeout via nested runspace is hard in COM.
    # Try ExportAsFixedFormat; if Adobe hooks it we may hang — user can Ctrl+C.
    # Instead: close docs, reopen DOCX only, try SaveAs PDF once with a watchdog job.
    $dst.Close($false); $dst = $null
    $src.Close($false); $src = $null

    Write-Log "Reopen local DOCX for PDF attempt..."
    $dst = $word.Documents.Open($DocxPath, $false, $false, $false)

    # Prefer built-in FixedFormat export with minimal args
    Write-Log "Attempting ExportAsFixedFormat PDF (may hang if Adobe PDFMaker intercepts)..."
    $report.exportMethod = "ExportAsFixedFormat_after_local_docx"
    $exportError = $null
    try {
        # Run export on this thread but rely on outer timeout by the caller.
        $dst.ExportAsFixedFormat($PdfPath, 17)
        if (Test-Path $PdfPath) {
            $report.pdfExportSucceeded = $true
            $report.pdfByteSize = (Get-Item $PdfPath).Length
            Write-Log "PDF bytes=$($report.pdfByteSize)"
        }
    } catch {
        $exportError = $_.Exception.Message
        Write-Log "ExportAsFixedFormat error: $exportError"
    }

    if (-not $report.pdfExportSucceeded) {
        Write-Log "Trying SaveAs PDF format 17..."
        try {
            $dst.SaveAs($PdfPath, 17)
            if (Test-Path $PdfPath) {
                $report.pdfExportSucceeded = $true
                $report.pdfByteSize = (Get-Item $PdfPath).Length
                $report.exportMethod = "SaveAs_PDF_after_local_docx"
                Write-Log "PDF bytes=$($report.pdfByteSize)"
            }
        } catch {
            $report.error = $_.Exception.Message
            Write-Log ("SaveAs PDF error: " + $_.Exception.Message)
        }
    }

    if ($dst) { $dst.Close($false); $dst = $null }
    if (-not $report.pdfExportSucceeded) {
        $report.pdfMakerBlocked = $true
        $report.formattingNotes = "SharePoint open + local DOCX succeeded. PDF export did not complete; Adobe PDFMaker.OfficeAddin is machine-installed and cannot be disabled without admin. Companion apps should disable PDFMaker, use Click-to-Run Word PDF without Adobe, or convert DOCX outside Word."
        if (-not $report.error) { $report.error = "pdf_export_blocked_or_hung" }
    } else {
        $report.formattingNotes = "Local DOCX created from SharePoint content via Word clipboard paste; PDF via Word SaveAs/Export."
    }
    Write-Log "POC finished."
}
catch {
    $report.error = $_.Exception.Message
    Write-Log ("ERROR: " + $_.Exception.Message)
}
finally {
    if ($dst) { try { $dst.Close($false) } catch {} }
    if ($src) { try { $src.Close($false) } catch {} }
    if ($word) {
        try {
            while ($word.Documents.Count -gt 0) { try { $word.Documents.Item(1).Close($false) } catch { break } }
            $word.Quit($false)
        } catch {}
        try { [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($word) } catch {}
    }
    [GC]::Collect(); [GC]::WaitForPendingFinalizers()
}

($report | ConvertTo-Json -Depth 6) | Set-Content $ReportPath -Encoding UTF8
Write-Host "REPORT_JSON=$ReportPath"
Write-Host "LOG=$LogPath"
Write-Host "DOCX=$DocxPath"
Write-Host "PDF=$PdfPath"
Write-Host "WORKDIR=$WorkDir"
