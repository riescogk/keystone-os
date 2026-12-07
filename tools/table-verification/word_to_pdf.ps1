param(
    [Parameter(Mandatory=$true)][string]$InputFile,
    [Parameter(Mandatory=$true)][string]$OutputFile
)
$ErrorActionPreference = 'Stop'
$word = $null
$doc = $null
$stage = 'initializing Microsoft Word'
try {
    if (-not (Test-Path -LiteralPath $InputFile -PathType Leaf)) {
        throw "Word file not found: $InputFile"
    }
    $word = New-Object -ComObject Word.Application -ErrorAction Stop
    $word.Visible = $false
    $word.DisplayAlerts = 0
    # Force-disable macros before opening third-party Word documents.
    $word.AutomationSecurity = 3
    $word.Options.UpdateLinksAtOpen = $false
    $stage = 'opening Word report read-only'
    $doc = $word.Documents.Open($InputFile, $false, $true, $false)
    $stage = 'exporting temporary PDF'
    $doc.ExportAsFixedFormat($OutputFile, 17)  # wdExportFormatPDF
    if (-not (Test-Path -LiteralPath $OutputFile -PathType Leaf)) {
        throw 'Microsoft Word returned without creating a PDF.'
    }
    [Console]::Out.WriteLine('WORD_PDF_EXPORT_OK')
} catch {
    # A single actionable error, not a many-line PowerShell code-frame.
    $reason = ($_.Exception.Message -replace '[\r\n]+', ' ')
    [Console]::Error.WriteLine("WORD_PDF_EXPORT_FAILED at ${stage}: $reason")
    exit 11
} finally {
    try { if ($null -ne $doc) { $doc.Close(0) | Out-Null } } catch {}
    try { if ($null -ne $word) { $word.Quit(0) | Out-Null } } catch {}
    try { if ($null -ne $doc) { [System.Runtime.InteropServices.Marshal]::FinalReleaseComObject($doc) | Out-Null } } catch {}
    try { if ($null -ne $word) { [System.Runtime.InteropServices.Marshal]::FinalReleaseComObject($word) | Out-Null } } catch {}
}
