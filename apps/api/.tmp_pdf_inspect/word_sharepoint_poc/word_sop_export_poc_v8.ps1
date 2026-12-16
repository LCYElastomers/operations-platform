# POC v8: SharePoint open via Word COM + SaveAs local DOCX.
# DisplayAlerts left on during Open (DisplayAlerts=0 caused 0x800A1066 on .DOC).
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
    authenticationPrompt = "unknown"
    docxSaved            = $false
    pdfExportSucceeded   = $false
    pdfExportAttempted   = $false
    exportMethod         = $null
    pdfPath              = $null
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

    # Reuse existing Word if present, else create.
    try {
        $word = [Runtime.InteropServices.Marshal]::GetActiveObject("Word.Application")
        Write-Log "Attached to existing Word"
    } catch {
        $word = New-Object -ComObject Word.Application
        Write-Log "Created new Word"
    }
    $word.Visible = $true
    # Keep alerts on for Open so conversion/auth dialogs are not suppressed into 0x800A1066
    $word.DisplayAlerts = -1
    Write-Log "Word $($word.Version) Build $($word.Build)"

    foreach ($addin in @($word.COMAddIns)) {
        Write-Log ("Addin $($addin.ProgId) connected=$($addin.Connect)")
        if ($addin.ProgId -like "*PDFMaker*") {
            $report.pdfMakerPresent = $true
            $report.pdfMakerConnected = [bool]$addin.Connect
        }
    }

    Write-Log "Opening SharePoint URL..."
    $t0 = Get-Date
    # ConfirmConversions=false, ReadOnly=true, AddToRecentFiles=false
    $src = $word.Documents.Open($SharePointUrl, $false, $true, $false)
    $elapsed = ((Get-Date) - $t0).TotalSeconds
    $report.wordOpenedUrl = $true
    $report.authenticationPrompt = if ($elapsed -gt 25) { "possible_interactive_delay" } else { "no_obvious_interactive_delay" }
    $report.wordPageCount = [int]$src.ComputeStatistics(2)
    $report.wordWordCount = [int]$src.ComputeStatistics(0)
    Write-Log ("Opened SharePoint SOP in {0:N1}s pages={1} words={2} name={3}" -f $elapsed, $report.wordPageCount, $report.wordWordCount, $src.Name)

    $word.DisplayAlerts = 0

    $dst = $word.Documents.Add()
    $src.Content.Copy()
    $dst.Range(0, 0).Paste()
    Start-Sleep -Milliseconds 800

    Write-Log "SaveAs DOCX -> $DocxPath"
    $dst.SaveAs([string]$DocxPath, 16)
    if (-not (Test-Path $DocxPath)) {
        Write-Log "Format 16 missing; retry format 12"
        $dst.SaveAs([string]$DocxPath, 12)
    }
    if (-not (Test-Path $DocxPath)) { throw "DOCX was not created" }

    $report.docxSaved = $true
    $report.docxByteSize = (Get-Item $DocxPath).Length
    $report.exportMethod = "sharepoint_open_copy_paste_SaveAs_DOCX"
    Write-Log "DOCX bytes=$($report.docxByteSize)"

    $dst.Close($false); $dst = $null
    $src.Close($false); $src = $null

    $report.pdfExportAttempted = $false
    $report.formattingNotes = "SharePoint .DOC opened in signed-in Word session (~$([math]::Round($elapsed,1))s, $($report.wordPageCount) pages). Content copied to new document and saved as local DOCX ($($report.docxByteSize) bytes). Word PDF export skipped: Adobe PDFMaker previously caused indefinite hang on ExportAsFixedFormat/SaveAs PDF and cannot be disabled without admin."
    $report.companionSuitability = "Partial: Word COM can open SharePoint SOP URLs and produce a local DOCX without Graph/print/SP writes. Native Word PDF export is blocked on this workstation by Adobe PDFMaker. Companion path needs PDFMaker disabled, a non-Adobe PDF printer/export path, or DOCX->PDF outside Word."
    Write-Log "POC finished (DOCX only; PDF skipped)."
}
catch {
    $detail = $_.Exception.Message
    if ($_.Exception.InnerException) { $detail += " | inner=" + $_.Exception.InnerException.Message }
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
Write-Host "LOG=$LogPath"
Write-Host "DOCX=$DocxPath"
Write-Host "WORKDIR=$WorkDir"
