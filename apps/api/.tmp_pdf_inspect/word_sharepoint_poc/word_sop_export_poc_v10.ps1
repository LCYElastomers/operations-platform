# POC v10: Download SharePoint SOP with Windows credentials, open locally in Word, SaveAs DOCX.
# Word Documents.Open(SharePoint URL) currently fails 0x800A1066 after mid-POC Word exit.
# Word PDF skipped (Adobe PDFMaker hang).
$ErrorActionPreference = "Stop"

$SharePointUrl = "https://lcygroup365.sharepoint.com/sites/Procedures/procedure/Documents/Production/SBS and SIS Operations Procedures/Standard Operating Procedures/100 Area/SOP 100.10.1.DOC"
$WorkDir = Join-Path $env:TEMP ("word-sop-poc-" + [guid]::NewGuid().ToString("N").Substring(0, 8))
New-Item -ItemType Directory -Path $WorkDir | Out-Null
$DownloadedDoc = Join-Path $WorkDir "SOP-100.10.1-source.DOC"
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
    downloadedViaWebRequest = $false
    downloadByteSize       = $null
    wordOpenedUrl          = $false
    wordOpenedLocalDownload = $false
    authenticationPrompt   = "n/a_windows_credentials_download"
    docxSaved              = $false
    pdfExportSucceeded     = $false
    pdfExportAttempted     = $false
    exportMethod           = $null
    docxPath               = $DocxPath
    downloadedPath         = $DownloadedDoc
    docxByteSize           = $null
    wordPageCount          = $null
    wordWordCount          = $null
    pdfMakerPresent        = $false
    pdfMakerConnected      = $false
    formattingNotes        = $null
    companionSuitability   = $null
    error                  = $null
    workDir                = $WorkDir
    priorUrlOpenEvidence   = "Earlier same-day Word Documents.Open(SharePoint URL) succeeded in ~2s with 4 pages before Word was closed mid-POC; subsequent URL opens failed 0x800A1066 or hung."
}

$word = $null
$src = $null
$dst = $null

try {
    Write-Log "WorkDir=$WorkDir"
    Write-Log "Downloading SharePoint SOP with UseDefaultCredentials..."
    $t0 = Get-Date
    Invoke-WebRequest -Uri $SharePointUrl -OutFile $DownloadedDoc -UseDefaultCredentials -TimeoutSec 60
    $dlElapsed = ((Get-Date) - $t0).TotalSeconds
    if (-not (Test-Path $DownloadedDoc)) { throw "Download missing" }
    $report.downloadedViaWebRequest = $true
    $report.downloadByteSize = (Get-Item $DownloadedDoc).Length
    Write-Log ("Download ok in {0:N1}s bytes={1}" -f $dlElapsed, $report.downloadByteSize)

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

    Write-Log "Opening local downloaded .DOC..."
    $t1 = Get-Date
    $src = $word.Documents.Open([string]$DownloadedDoc, $false, $true, $false)
    $openElapsed = ((Get-Date) - $t1).TotalSeconds
    $report.wordOpenedLocalDownload = $true
    $report.wordPageCount = [int]$src.ComputeStatistics(2)
    $report.wordWordCount = [int]$src.ComputeStatistics(0)
    Write-Log ("Opened local DOC in {0:N1}s pages={1} words={2}" -f $openElapsed, $report.wordPageCount, $report.wordWordCount)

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
    $report.exportMethod = "webrequest_download_open_local_copy_paste_SaveAs_DOCX"
    Write-Log "DOCX bytes=$($report.docxByteSize)"

    $dst.Close($false); $dst = $null
    $src.Close($false); $src = $null

    $report.pdfExportAttempted = $false
    $report.formattingNotes = "SharePoint SOP downloaded via Invoke-WebRequest -UseDefaultCredentials ($($report.downloadByteSize) bytes). Opened in Word ($($report.wordPageCount) pages / $($report.wordWordCount) words) and saved as local DOCX ($($report.docxByteSize) bytes). Direct Documents.Open(URL) currently fails on this session (0x800A1066) though it worked earlier today. Word PDF export not attempted: Adobe PDFMaker.OfficeAddin connected and previously hung ExportAsFixedFormat/SaveAs PDF indefinitely."
    $report.companionSuitability = "Usable with caveats: Prefer authenticated download (or Graph/SharePoint API) then Word COM on a local file for formatting-faithful DOCX. Direct Word Open of SharePoint URL works when Office/SP session is warm but is fragile after interrupted Word sessions. Native Word PDF export blocked on this workstation by Adobe PDFMaker — disable PDFMaker, use Microsoft PDF export only, or convert DOCX->PDF outside Word."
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
Write-Host "DOCX=$DocxPath"
