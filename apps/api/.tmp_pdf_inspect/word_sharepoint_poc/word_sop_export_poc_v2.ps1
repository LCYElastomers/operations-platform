# POC v2: dedicated Word instance; SaveAs2 PDF; close only the SOP doc; do not Quit if other docs exist.
$ErrorActionPreference = "Stop"

$SopNumber = "100.10.1"
$SharePointUrl = "https://lcygroup365.sharepoint.com/sites/Procedures/procedure/Documents/Production/SBS and SIS Operations Procedures/Standard Operating Procedures/100 Area/SOP 100.10.1.DOC"
$WorkDir = Join-Path $env:TEMP ("word-sop-poc-" + [guid]::NewGuid().ToString("N").Substring(0, 8))
New-Item -ItemType Directory -Path $WorkDir | Out-Null
$PdfPath = Join-Path $WorkDir ("SOP-{0}-export.pdf" -f ($SopNumber -replace '[^\w\.-]', '_'))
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
$createdWord = $false

try {
    Write-Log "WorkDir=$WorkDir"
    Write-Log "Creating dedicated Word.Application..."
    $word = New-Object -ComObject Word.Application
    $createdWord = $true
    $word.Visible = $false
    $word.DisplayAlerts = 0
    Write-Log "Word version=$($word.Version)"

    Write-Log "Opening SharePoint URL read-only..."
    $openStarted = Get-Date
    $doc = $word.Documents.Open($SharePointUrl, $false, $true, $false)
    $openElapsed = ((Get-Date) - $openStarted).TotalSeconds
    $report.wordOpenedUrl = $true
    $report.authenticationPrompt = if ($openElapsed -gt 25) { "possible_interactive_delay" } else { "no_obvious_interactive_delay" }
    $report.wordPageCount = [int]$doc.ComputeStatistics(2)
    $report.wordWordCount = [int]$doc.ComputeStatistics(0)
    Write-Log ("Open ok in {0:N1}s Name={1} Pages={2} Words={3} ReadOnly={4}" -f `
        $openElapsed, $doc.Name, $report.wordPageCount, $report.wordWordCount, $doc.ReadOnly)

    Write-Log "Export via SaveAs2 wdFormatPDF=17 -> $PdfPath"
    $report.exportMethod = "SaveAs2_wdFormatPDF"
    $doc.SaveAs2([ref]$PdfPath, [ref]17)
    if (-not (Test-Path -LiteralPath $PdfPath)) { throw "PDF not created" }
    $report.pdfExportSucceeded = $true
    $report.pdfByteSize = (Get-Item -LiteralPath $PdfPath).Length
    Write-Log "PDF bytes=$($report.pdfByteSize)"

    Write-Log "Close SOP document without saving (leave Word if other docs)..."
    $doc.Close([ref]$false)
    $doc = $null
}
catch {
    $report.error = $_.Exception.Message
    Write-Log ("ERROR: " + $_.Exception.Message)
}
finally {
    if ($null -ne $doc) {
        try { $doc.Close([ref]$false) } catch { }
        $doc = $null
    }
    if ($createdWord -and $null -ne $word) {
        try {
            if ($word.Documents.Count -eq 0) {
                Write-Log "Quitting dedicated Word (no remaining documents)."
                $word.Quit([ref]$false)
            } else {
                Write-Log ("Leaving Word running; open docs=" + $word.Documents.Count)
            }
        } catch {
            Write-Log ("Word cleanup warning: " + $_.Exception.Message)
        }
        try { [System.Runtime.InteropServices.Marshal]::ReleaseComObject($word) | Out-Null } catch { }
        $word = $null
    }
    [GC]::Collect()
    [GC]::WaitForPendingFinalizers()
}

($report | ConvertTo-Json -Depth 5) | Set-Content -Path $ReportPath -Encoding UTF8
Write-Host "REPORT_JSON=$ReportPath"
Write-Host "LOG=$LogPath"
Write-Host "PDF=$PdfPath"
Write-Host "WORKDIR=$WorkDir"
