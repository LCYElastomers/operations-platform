# Proof of concept: open a Document Control SOP SharePoint URL in Word via COM,
# export to a temporary PDF, verify pages, close without saving.
# Does NOT use Microsoft Graph. Does NOT print. Does NOT write to SharePoint.

$ErrorActionPreference = "Stop"

$SopNumber = "100.10.1"
$SopTitleHint = "TMEDA"
$SharePointUrl = "https://lcygroup365.sharepoint.com/sites/Procedures/procedure/Documents/Production/SBS and SIS Operations Procedures/Standard Operating Procedures/100 Area/SOP 100.10.1.DOC"

$WorkDir = Join-Path $env:TEMP ("word-sop-poc-" + [guid]::NewGuid().ToString("N").Substring(0, 8))
New-Item -ItemType Directory -Path $WorkDir | Out-Null
$PdfPath = Join-Path $WorkDir ("SOP-{0}-export.pdf" -f ($SopNumber -replace '[^\w\.-]', '_'))
$LogPath = Join-Path $WorkDir "poc-log.txt"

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
    pdfPath              = $PdfPath
    pdfPageCount         = $null
    pdfByteSize          = $null
    formattingNotes      = $null
    wordVisible          = $false
    error                = $null
    workDir              = $WorkDir
}

$word = $null
$doc = $null

try {
    Write-Log "WorkDir=$WorkDir"
    Write-Log "URL=$SharePointUrl"

    Write-Log "Creating Word.Application COM object..."
    $word = New-Object -ComObject Word.Application
    $word.Visible = $true
    $word.DisplayAlerts = 0  # wdAlertsNone
    $report.wordVisible = $true
    Write-Log "Word version=$($word.Version)"

    # Open read-only so we never save changes back to SharePoint.
    # ConfirmConversions=false, ReadOnly=true, AddToRecentFiles=false
    Write-Log "Opening document (ReadOnly)..."
    $openStarted = Get-Date
    $doc = $word.Documents.Open(
        $SharePointUrl,
        $false,   # ConfirmConversions
        $true,    # ReadOnly
        $false,   # AddToRecentFiles
        [Type]::Missing,
        [Type]::Missing,
        $false,   # Revert
        [Type]::Missing,
        [Type]::Missing,
        [Type]::Missing,
        [Type]::Missing,
        $true     # OpenAndRepair off path; Visibility handled by app
    )
    $openElapsed = ((Get-Date) - $openStarted).TotalSeconds
    $report.wordOpenedUrl = $true
    Write-Log ("Open succeeded in {0:N1}s; FullName={1}; Name={2}; ReadOnly={3}; PagesApprox={4}" -f `
        $openElapsed, $doc.FullName, $doc.Name, $doc.ReadOnly, $doc.ComputeStatistics(2))

    # Heuristic: if open took a long interactive pause, auth may have been involved.
    if ($openElapsed -gt 25) {
        $report.authenticationPrompt = "possible_interactive_delay"
    } else {
        $report.authenticationPrompt = "no_obvious_interactive_delay"
    }

    $pageCountApprox = [int]$doc.ComputeStatistics(2)  # wdStatisticPages
    $wordCount = [int]$doc.ComputeStatistics(0)        # wdStatisticWords
    Write-Log "Word stats pages=$pageCountApprox words=$wordCount"

    # wdExportFormatPDF = 17, wdExportOptimizeForPrint = 0, wdExportAllDocument = 0
    Write-Log "Exporting PDF to $PdfPath ..."
    $doc.ExportAsFixedFormat(
        $PdfPath,
        17,       # wdExportFormatPDF
        $false,   # OpenAfterExport
        0,        # wdExportOptimizeForPrint
        0,        # wdExportAllDocument
        1,        # From
        1,        # To (ignored when AllDocument)
        0,        # wdExportDocumentContent
        $true,    # IncludeDocProps
        $true,    # KeepIRM
        0,        # wdExportCreateWordBookmarks / none
        $true,    # DocStructureTags
        $true,    # BitmapMissingFonts
        $false    # UseISO19005_1
    )

    if (-not (Test-Path -LiteralPath $PdfPath)) {
        throw "PDF file was not created at $PdfPath"
    }
    $report.pdfExportSucceeded = $true
    $report.pdfByteSize = (Get-Item -LiteralPath $PdfPath).Length
    Write-Log "PDF bytes=$($report.pdfByteSize)"

    Write-Log "Closing document without saving..."
    $doc.Close([ref]$false)  # SaveChanges = false
    $doc = $null

    Write-Log "POC complete."
}
catch {
    $report.error = $_.Exception.Message
    Write-Log ("ERROR: " + $_.Exception.Message)
    if ($_.Exception.InnerException) {
        Write-Log ("INNER: " + $_.Exception.InnerException.Message)
    }
}
finally {
    if ($null -ne $doc) {
        try { $doc.Close([ref]$false) } catch { }
        $doc = $null
    }
    if ($null -ne $word) {
        try { $word.Quit([ref]$false) } catch { try { $word.Quit() } catch { } }
        [System.Runtime.InteropServices.Marshal]::ReleaseComObject($word) | Out-Null
        $word = $null
    }
    [GC]::Collect()
    [GC]::WaitForPendingFinalizers()
}

$reportJson = Join-Path $WorkDir "poc-report.json"
($report | ConvertTo-Json -Depth 4) | Set-Content -Path $reportJson -Encoding UTF8
Write-Host "REPORT_JSON=$reportJson"
Write-Host "LOG=$LogPath"
Write-Host "PDF=$PdfPath"
Write-Host "WORKDIR=$WorkDir"
