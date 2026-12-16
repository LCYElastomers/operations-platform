# Word SharePoint SOP Export POC — Findings

**Date:** 2026-12-16  
**SOP:** 100.10.1 (SharePoint `.DOC`)  
**Word:** 16.0 Build 16.0.20625 (32-bit COM via SysWOW64)  
**Success artifact:** `v11_success/SOP-100.10.1-local.docx` (4 pages / 1320 words / 90,116 bytes)

## Verdict

**Partial pass.** SharePoint SOP can be opened into Word and saved as a local DOCX without Graph, print, or SharePoint writes. **Native Word PDF export is blocked on this workstation** by Adobe `PDFMaker.OfficeAddin` (connected, admin-locked).

## What worked

| Step | Result |
|------|--------|
| Open SharePoint SOP in Word | **Yes** via `ms-word:ofv\|u\|<url>` (~3s). Cached to `INetCache\Content.MSO\*.DOC`. |
| Local COM SaveAs DOCX | **Yes** (copy → new doc → `SaveAs` format 16). |
| Auth prompt | No obvious interactive delay on successful opens when Office session is warm. |
| Direct `Documents.Open(url)` | Worked earlier same day (~2s, 4 pages); after mid-POC Word exit became **0x800A1066** or hung. |

## What failed / blocked

| Step | Result |
|------|--------|
| `ExportAsFixedFormat` / `SaveAs` PDF | **Hang** when Adobe PDFMaker is connected (prior runs). Not re-attempted in final pass. |
| `Invoke-WebRequest -UseDefaultCredentials` | Downloads **AAD sign-in HTML**, not the `.DOC`. |
| WebDAV UNC | Path not available. |
| LibreOffice | Not installed. |

## Companion suitability

**Usable for DOCX capture; not ready for unattended PDF on this PC.**

1. Prefer `ms-word:ofv|u|` (or warm-session `Documents.Open`) over raw HTTP download.
2. Save via new-document copy + `SaveAs` DOCX (avoid SaveAs on the SharePoint/cache handle if brittle).
3. For PDF: disable/remove Adobe PDFMaker, use Microsoft built-in PDF only, or convert DOCX→PDF outside Word.
4. Expect fragility if Word is force-closed mid-open; Office/SharePoint sign-in state matters.
5. Automation must use **32-bit** PowerShell/Office COM on this machine.

## Scripts

- `word_sop_export_poc_v11.ps1` — successful path (protocol open → DOCX)
- `word_sop_export_poc_v7/v9.ps1` — COM URL / local probe experiments
- `word_sop_export_poc_v10.ps1` — web download (got login HTML; not valid source)
