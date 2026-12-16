# POC v9: prove local SaveAs, then attempt SharePoint open + DOCX (no Word PDF).
$ErrorActionPreference = "Stop"

$SharePointUrl = "https://lcygroup365.sharepoint.com/sites/Procedures/procedure/Documents/Production/SBS and SIS Operations Procedures/Standard Operating Procedures/100 Area/SOP 100.10.1.DOC"
$WorkDir = Join-Path $env:TEMP ("word-sop-poc-" + [guid]::NewGuid().ToString("N").Substring(0, 8))
New-Item -ItemType Directory -Path $WorkDir | Out-Null
$LocalProbe = Join-Path $WorkDir "local-probe.docx"
$DocxPath = Join-Path $WorkDir "SOP-100.10.1-local.docx"
$LogPath = Join-Path $WorkDir "poc-log.txt"
$ReportPath = Join-Path $WorkDir "poc-report.json"

function Write-Log([string]$Message) {
    $line = "{0:u}  {1}" -f (Get-Date).ToUniversalTime(), $Message
    [System.IO.File]::AppendAllText($LogPath, $line + [Environment]::NewLine)
    Write-Host $line
}

$report = [ordered]@{
    sopNumber              = "100.10.1"
    sharePointUrl          = $SharePointUrl
    localComSaveAsOk       = $false
    wordOpenedUrl          = $false
    authenticationPrompt   = "unknown"
    docxSaved              = $false
    pdfExportSucceeded     = $false
    pdfExportAttempted     = $false
    exportMethod           = $null
    docxPath               = $DocxPath
    docxByteSize           = $null
    wordPageCount          = $null
    wordWordCount          = $null
    pdfMakerPresent        = $false
    pdfMakerConnected      = $false
    formattingNotes        = $null
    companionSuitability   = $null
    error                  = $null
    workDir                = $WorkDir
}

$word = $null
$src = $null
$dst = $null
$probe = $null

try {
    Write-Log "WorkDir=$WorkDir"
    $word = New-Object -ComObject Word.Application
    $word.Visible = $true
    $word.DisplayAlerts = 0
    Write-Log "Word $($word.Version) Build $($word.Build)"

    foreach ($addin in @($word.COMAddIns)) {
        Write-Log ("Addin $($addin.ProgId) connected=$($addin.Connect)")
        if ($addin.ProgId -like "*PDFMaker*") {
            $report.pdfMakerPresent = $true
            $report.pdfMakerConnected = [bool]$addin.Connect
        }
    }

    # 1) Local COM probe: new doc -> SaveAs DOCX
    Write-Log "Local COM probe SaveAs..."
    $probe = $word.Documents.Add()
    $probe.Content.Text = "Word COM local probe $($word.Version)"
    $probe.SaveAs([string]$LocalProbe, 16)
    if (-not (Test-Path $LocalProbe)) { $probe.SaveAs([string]$LocalProbe, 12) }
    if (-not (Test-Path $LocalProbe)) { throw "Local probe DOCX missing" }
    $report.localComSaveAsOk = $true
    Write-Log ("Local probe bytes=" + (Get-Item $LocalProbe).Length)
    $probe.Close($false); $probe = $null

    # 2) SharePoint open (alerts off; prior hang with alerts on)
    Write-Log "Opening SharePoint URL..."
    $t0 = Get-Date
    $src = $word.Documents.Open($SharePointUrl, $false, $true, $false)
    $elapsed = ((Get-Date) - $t0).TotalSeconds
    $report.wordOpenedUrl = $true
    $report.authenticationPrompt = if ($elapsed -gt 25) { "possible_interactive_delay" } else { "no_obvious_interactive_delay" }
    $report.wordPageCount = [int]$src.ComputeStatistics(2)
    $report.wordWordCount = [int]$src.ComputeStatistics(0)
    Write-Log ("Opened SharePoint SOP in {0:N1}s pages={1} words={2}" -f $elapsed, $report.wordPageCount, $report.wordWordCount)

    $dst = $word.Documents.Add()
    $src.Content.Copy()
    $dst.Range(0, 0).Paste()
    Start-Sleep -Milliseconds 700

    Write-Log "SaveAs DOCX -> $DocxPath"
    $dst.SaveAs([string]$DocxPath, 16)
    if (-not (Test-Path $DocxPath)) { $dst.SaveAs([string]$DocxPath, 12) }
    if (-not (Test-Path $DocxPath)) { throw "DOCX was not created" }

    $report.docxSaved = $true
    $report.docxByteSize = (Get-Item $DocxPath).Length
    $report.exportMethod = "sharepoint_open_copy_paste_SaveAs_DOCX"
    Write-Log "DOCX bytes=$($report.docxByteSize)"

    $dst.Close($false); $dst = $null
    $src.Close($false); $src = $null

    $report.pdfExportAttempted = $false
    $report.formattingNotes = "Local COM SaveAs OK. SharePoint .DOC opened (~$([math]::Round($elapsed,1))s, $($report.wordPageCount) pages) and saved as local DOCX. Word PDF skipped due to Adobe PDFMaker hang on this machine."
    $report.companionSuitability = "Partial: Word COM opens SharePoint SOP URLs and can SaveAs DOCX. Native Word PDF blocked by Adobe PDFMaker.OfficeAddin (connected, admin-locked). Companion needs PDFMaker disabled or DOCX->PDF outside Word."
    Write-Log "POC finished."
}
catch {
    $detail = $_.Exception.Message
    try { $detail += (" | hr=0x{0:X8}" -f ($_.Exception.HResult -band 0xFFFFFFFF)) } catch {}
    $report.error = $detail
    Write-Log ("ERROR: " + $detail)
    if ($report.localComSaveAsOk -and -not $report.wordOpenedUrl) {
        $report.formattingNotes = "Local Word COM SaveAs works. SharePoint Documents.Open failed/hung after prior interactive Word exit; likely auth/dialog or session state. Earlier same-day Open succeeded (~2s, 4 pages) before Word was closed mid-POC."
        $report.companionSuitability = "Partial/fragile: COM automation works for local files; SharePoint URL open depends on interactive Office/SharePoint sign-in state and can fail (0x800A1066) or hang when dialogs are suppressed or Word was force-closed. PDF export blocked by Adobe PDFMaker."
    }
}
finally {
    if ($probe) { try { $probe.Close($false) } catch {} }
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
