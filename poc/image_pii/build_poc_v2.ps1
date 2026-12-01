# Office automation for generate_poc_v2.py (needs PowerPoint + Word installed).
#   powershell -File build_poc_v2.ps1 ppt [previewDir]   -> diagram PNGs, legacy .ppt, optional slide previews
#   powershell -File build_poc_v2.ps1 doc                -> fill TOC/fields, save .docx, export .pdf, print page count
param([string]$Stage, [string]$Preview = "")
$ErrorActionPreference = "Stop"
$docs = Join-Path $PSScriptRoot "documentation"
$figs = Join-Path $docs "v2_figures"

if ($Stage -eq "ppt") {
    $app = New-Object -ComObject PowerPoint.Application
    try {
        $d = $app.Presentations.Open((Join-Path $figs "_diagrams.pptx"), $true, $false, $false)
        foreach ($s in $d.Slides) { $s.Export((Join-Path $figs ("Slide{0}.png" -f $s.SlideIndex)), "PNG", 2667, 1500) }
        $d.Close()
        $p = $app.Presentations.Open((Join-Path $docs "C2_Image_PDF_PII_POC_Deck.pptx"), $false, $false, $false)
        if ($Preview) { foreach ($s in $p.Slides) { $s.Export((Join-Path $Preview ("s{0:D2}.png" -f $s.SlideIndex)), "PNG", 1600, 900) } }
        $p.SaveAs((Join-Path $docs "C2_Image_PDF_PII_POC_Deck.ppt"), 1)   # 1 = ppSaveAsPresentation (97-2003)
        "slides: " + $p.Slides.Count
        $p.Close()
    } finally { $app.Quit() }
}
elseif ($Stage -eq "doc") {
    $app = New-Object -ComObject Word.Application
    $app.Visible = $false
    try {
        $path = Join-Path $docs "C2_Image_PDF_PII_POC_Report.docx"
        $d = $app.Documents.Open($path)
        $d.TablesOfContents.Item(1).Update()
        $d.Fields.Update() | Out-Null
        foreach ($sec in $d.Sections) { foreach ($f in $sec.Footers) { $f.Range.Fields.Update() | Out-Null } }
        $d.TablesOfContents.Item(1).Update()
        $d.Save()
        $d.ExportAsFixedFormat(($path -replace "\.docx$", ".pdf"), 17)   # 17 = wdExportFormatPDF
        "pages: " + $d.ComputeStatistics(2)
        $d.Close()
    } finally { $app.Quit() }
}
