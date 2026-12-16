# POC v3: Word COM opens SharePoint URL, saves local copy, exports local copy to PDF.
# No Graph. No print. No SharePoint writes (local SaveAs copy only; close without save to SP).
$ErrorActionPreference = "Stop"

$SopNumber = "100.10.1"
$SharePointUrl = "https://lcygroup365.sharepoint.com/sites/Procedures/procedure/Documents/Production/SBS and SIS Operations Procedures/Standard Operating Procedures/100 Area/SOP 100.10.1.DOC"
$WorkDir = Join-Path $env:TEMP ("word-sop-poc-" + [guid]::NewGuid().ToString("N").Substring(0, 8))
New-Item -ItemType Directory -Path $WorkDir | Out-Null
$LocalDoc = Join-Path $WorkDir "SOP-100.10.1-local.doc"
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
    localCopySucceeded   = $false
    pdfExportSucceeded   = $false
    exportMethod         = $null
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
$doc = $null

try {
    Write-Log "WorkDir=$WorkDir"
    Write-Log "Creating Word.Application (Visible=true for Office auth UX if needed)..."
    $word = New-Object -ComObject Word.Application
    $word.Visible = $true
    $word.DisplayAlerts = 0
    Write-Log "Word version=$($word.Version)"

    Write-Log "Opening SharePoint URL read-only..."
    $t0 = Get-Date
    $doc = $word.Documents.Open($SharePointUrl, $false, $true, $false)
    $elapsed = ((Get-Date) - $t0).TotalSeconds
    $report.wordOpenedUrl = $true
    $report.authenticationPrompt = if ($elapsed -gt 25) { "possible_interactive_delay" } else { "no_obvious_interactive_delay" }
    $report.wordPageCount = [int]$doc.ComputeStatistics(2)
    $report.wordWordCount = [int]$doc.ComputeStatistics(0)
    Write-Log ("Open ok in {0:N1}s pages={1} words={2} name={3}" -f $elapsed, $report.wordPageCount, $report.wordWordCount, $doc.Name)

    # Save a local copy so PDF export is not against the live SharePoint handle.
    Write-Log "SaveAs local .doc copy -> $LocalDoc"
    # Avoid [ref] (PowerShell COM binding issues). wdFormatDocument = 0.
    $doc.SaveAs($LocalDoc, 0)
    $report.localCopySucceeded = Test-Path -LiteralPath $LocalDoc
    Write-Log ("Local copy exists=" + $report.localCopySucceeded + " bytes=" + ((Get-Item -LiteralPath $LocalDoc).Length))

    Write-Log "Close SharePoint document without saving changes to SharePoint..."
    $doc.Close($false)
    $doc = $null

    Write-Log "Open local copy..."
    $doc = $word.Documents.Open($LocalDoc, $false, $false, $false)

    Write-Log "Export local copy to PDF via SaveAs wdFormatPDF=17..."
    $report.exportMethod = "local_copy_then_SaveAs_PDF"
    $doc.SaveAs($PdfPath, 17)

    if (-not (Test-Path -LiteralPath $PdfPath)) { throw "PDF was not created" }
    $report.pdfExportSucceeded = $true
    $report.pdfByteSize = (Get-Item -LiteralPath $PdfPath).Length
    Write-Log "PDF bytes=$($report.pdfByteSize)"

    Write-Log "Close local document without saving..."
    $doc.Close($false)
    $doc = $null
    Write-Log "POC complete."
}
catch {
    $report.error = $_.Exception.Message
    Write-Log ("ERROR: " + $_.Exception.Message)
}
finally {
    if ($null -ne $doc) { try { $doc.Close($false) } catch { }; $doc = $null }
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
