# POC v4: Open SharePoint SOP in Word via COM, copy content into a new local doc,
# export that local doc to PDF. Avoids SaveAs on the read-only SharePoint handle
# (which hung under automation). No Graph. No print. No SharePoint writes.
$ErrorActionPreference = "Stop"

$SopNumber = "100.10.1"
$SharePointUrl = "https://lcygroup365.sharepoint.com/sites/Procedures/procedure/Documents/Production/SBS and SIS Operations Procedures/Standard Operating Procedures/100 Area/SOP 100.10.1.DOC"
$WorkDir = Join-Path $env:TEMP ("word-sop-poc-" + [guid]::NewGuid().ToString("N").Substring(0, 8))
New-Item -ItemType Directory -Path $WorkDir | Out-Null
$PdfPath = Join-Path $WorkDir "SOP-100.10.1-export.pdf"
$LogPath = Join-Path $WorkDir "poc-log.txt"
$ReportPath = Join-Path $WorkDir "poc-report.json"

function Write-Log([string]$Message) {
    $line = "{0:u}  {1}" -f (Get-Date).ToUniversalTime(), $Message
    Add-Content -Path $LogPath -Value $line
    Write-Host $line
}

$report = [ordered]@{
    sopNumber            = $SopNumber
    sharePointUrl        = $SharePointUrl
    wordOpenedUrl        = $false
    authenticationPrompt = "unknown"
    pdfExportSucceeded   = $false
    exportMethod         = "copy_into_new_doc_then_SaveAs_PDF"
    pdfPath              = $PdfPath
    pdfPageCount         = $null
    pdfByteSize          = $null
    wordPageCount        = $null
    wordWordCount        = $null
    formattingNotes      = $null
    error                = $null
    workDir              = $WorkDir
}

$word = $null
$src = $null
$dst = $null

try {
    Write-Log "WorkDir=$WorkDir"
    # Close any leftover Automation Word from prior hung run if it only has our SOP.
    try {
        $existing = [Runtime.InteropServices.Marshal]::GetActiveObject("Word.Application")
        Write-Log "Found existing Word; checking for leftover SOP doc..."
        foreach ($d in @($existing.Documents)) {
            if ($d.Name -eq "SOP 100.10.1.DOC") {
                Write-Log "Closing leftover SOP 100.10.1.DOC without save"
                $d.Close($false)
            }
        }
        if ($existing.Documents.Count -eq 0) {
            Write-Log "Quitting empty leftover Automation Word"
            $existing.Quit($false)
        }
    } catch {
        Write-Log "No usable existing Word instance (ok)"
    }

    Write-Log "Creating Word.Application Visible=true..."
    $word = New-Object -ComObject Word.Application
    $word.Visible = $true
    $word.DisplayAlerts = 0
    Write-Log "Word version=$($word.Version)"

    Write-Log "Opening SharePoint URL read-only..."
    $t0 = Get-Date
    $src = $word.Documents.Open($SharePointUrl, $false, $true, $false)
    $elapsed = ((Get-Date) - $t0).TotalSeconds
    $report.wordOpenedUrl = $true
    $report.authenticationPrompt = if ($elapsed -gt 25) { "possible_interactive_delay" } else { "no_obvious_interactive_delay" }
    $report.wordPageCount = [int]$src.ComputeStatistics(2)
    $report.wordWordCount = [int]$src.ComputeStatistics(0)
    Write-Log ("Open ok in {0:N1}s pages={1} words={2} name={3}" -f $elapsed, $report.wordPageCount, $report.wordWordCount, $src.Name)

    Write-Log "Copy formatted content into a new local document..."
    $dst = $word.Documents.Add()
    $src.Content.Copy()
    $dst.Range(0, 0).Paste()
    Start-Sleep -Milliseconds 500

    Write-Log "Save new document as PDF -> $PdfPath"
    $dst.SaveAs($PdfPath, 17)  # wdFormatPDF
    if (-not (Test-Path -LiteralPath $PdfPath)) { throw "PDF was not created" }
    $report.pdfExportSucceeded = $true
    $report.pdfByteSize = (Get-Item -LiteralPath $PdfPath).Length
    Write-Log "PDF bytes=$($report.pdfByteSize)"

    Write-Log "Close documents without saving to SharePoint..."
    $dst.Close($false)
    $dst = $null
    $src.Close($false)
    $src = $null
    Write-Log "POC complete."
}
catch {
    $report.error = $_.Exception.Message
    Write-Log ("ERROR: " + $_.Exception.Message)
}
finally {
    if ($null -ne $dst) { try { $dst.Close($false) } catch { }; $dst = $null }
    if ($null -ne $src) { try { $src.Close($false) } catch { }; $src = $null }
    if ($null -ne $word) {
        try {
            while ($word.Documents.Count -gt 0) {
                try { $word.Documents.Item(1).Close($false) } catch { break }
            }
            $word.Quit($false)
        } catch {
            Write-Log ("Word quit warning: " + $_.Exception.Message)
        }
        try { [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($word) } catch { }
        $word = $null
    }
    [GC]::Collect(); [GC]::WaitForPendingFinalizers()
}

($report | ConvertTo-Json -Depth 5) | Set-Content -Path $ReportPath -Encoding UTF8
Write-Host "REPORT_JSON=$ReportPath"
Write-Host "LOG=$LogPath"
Write-Host "PDF=$PdfPath"
Write-Host "WORKDIR=$WorkDir"
