# POC v5: Word COM + SharePoint URL. Disable Adobe PDFMaker (hangs automation PDF export).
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
    exportMethod         = "copy_new_doc_SaveAs_PDF_pdfmaker_disabled"
    disabledAddins       = @()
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
    Write-Log "Creating Word.Application Visible=true..."
    $word = New-Object -ComObject Word.Application
    $word.Visible = $true
    $word.DisplayAlerts = 0
    Write-Log "Word version=$($word.Version)"

    Write-Log "COM add-ins:"
    $disabled = New-Object System.Collections.Generic.List[string]
    foreach ($addin in @($word.COMAddIns)) {
        $desc = "$($addin.ProgId) connected=$($addin.Connect)"
        Write-Log "  $desc"
        if ($addin.ProgId -like "*PDFMaker*" -or $addin.ProgId -like "*Acrobat*") {
            try {
                $addin.Connect = $false
                $disabled.Add([string]$addin.ProgId)
                Write-Log "  Disabled $($addin.ProgId) for this session"
            } catch {
                Write-Log ("  Could not disable $($addin.ProgId): " + $_.Exception.Message)
            }
        }
    }
    $report.disabledAddins = @($disabled)

    Write-Log "Opening SharePoint URL read-only..."
    $t0 = Get-Date
    $src = $word.Documents.Open($SharePointUrl, $false, $true, $false)
    $elapsed = ((Get-Date) - $t0).TotalSeconds
    $report.wordOpenedUrl = $true
    $report.authenticationPrompt = if ($elapsed -gt 25) { "possible_interactive_delay" } else { "no_obvious_interactive_delay" }
    $report.wordPageCount = [int]$src.ComputeStatistics(2)
    $report.wordWordCount = [int]$src.ComputeStatistics(0)
    Write-Log ("Open ok in {0:N1}s pages={1} words={2}" -f $elapsed, $report.wordPageCount, $report.wordWordCount)

    Write-Log "Copy into new document..."
    $dst = $word.Documents.Add()
    $src.Activate() | Out-Null
    $src.Content.Copy()
    $dst.Activate() | Out-Null
    $dst.Range(0, 0).Paste()
    Start-Sleep -Milliseconds 800
    $dstPages = [int]$dst.ComputeStatistics(2)
    Write-Log "New doc pages after paste=$dstPages"

    Write-Log "SaveAs PDF -> $PdfPath"
    $dst.SaveAs($PdfPath, 17)
    if (-not (Test-Path -LiteralPath $PdfPath)) { throw "PDF missing" }
    $report.pdfExportSucceeded = $true
    $report.pdfByteSize = (Get-Item -LiteralPath $PdfPath).Length
    Write-Log "PDF bytes=$($report.pdfByteSize)"

    $dst.Close($false); $dst = $null
    $src.Close($false); $src = $null
    Write-Log "POC complete."
}
catch {
    $report.error = $_.Exception.Message
    Write-Log ("ERROR: " + $_.Exception.Message)
    # If PasteAndFormat failed, retry once with plain Paste then SaveAs
    if ($null -ne $word -and $null -ne $src -and $report.pdfExportSucceeded -eq $false -and $_.Exception.Message -match "PasteAndFormat|SaveAs") {
        try {
            Write-Log "Retry with plain Paste..."
            if ($null -ne $dst) { try { $dst.Close($false) } catch {} }
            $dst = $word.Documents.Add()
            $src.Content.Copy()
            $dst.Range(0, 0).Paste()
            Start-Sleep -Milliseconds 800
            $dst.SaveAs($PdfPath, 17)
            if (Test-Path -LiteralPath $PdfPath) {
                $report.pdfExportSucceeded = $true
                $report.pdfByteSize = (Get-Item -LiteralPath $PdfPath).Length
                $report.error = $null
                $report.exportMethod = "copy_new_doc_plain_paste_SaveAs_PDF_pdfmaker_disabled"
                Write-Log "Retry PDF bytes=$($report.pdfByteSize)"
                $dst.Close($false); $dst = $null
                $src.Close($false); $src = $null
                Write-Log "POC complete after retry."
            }
        } catch {
            $report.error = $_.Exception.Message
            Write-Log ("RETRY ERROR: " + $_.Exception.Message)
        }
    }
}
finally {
    if ($null -ne $dst) { try { $dst.Close($false) } catch {} ; $dst = $null }
    if ($null -ne $src) { try { $src.Close($false) } catch {} ; $src = $null }
    if ($null -ne $word) {
        try {
            while ($word.Documents.Count -gt 0) { try { $word.Documents.Item(1).Close($false) } catch { break } }
            $word.Quit($false)
        } catch { Write-Log ("quit warn: " + $_.Exception.Message) }
        try { [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($word) } catch {}
        $word = $null
    }
    [GC]::Collect(); [GC]::WaitForPendingFinalizers()
}

($report | ConvertTo-Json -Depth 5) | Set-Content -Path $ReportPath -Encoding UTF8
Write-Host "REPORT_JSON=$ReportPath"
Write-Host "LOG=$LogPath"
Write-Host "PDF=$PdfPath"
Write-Host "WORKDIR=$WorkDir"
