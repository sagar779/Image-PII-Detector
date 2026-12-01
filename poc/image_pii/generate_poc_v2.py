"""Builds the v2 POC deliverables (17 Nov 2026) for image + PDF PII detection.

    py poc/image_pii/generate_poc_v2.py deck   -> deck .pptx + diagrams .pptx (for figure export)
    (PowerShell COM step exports diagram PNGs and saves the legacy .ppt; see build_poc_v2.ps1)
    py poc/image_pii/generate_poc_v2.py doc    -> Word report (.docx), TOC filled by Word afterwards

All numbers come from the runs in out_test_data / out_test_data_vlm and the 16 Nov synthetic benchmark.
No personal values from the test images appear in either document.
"""

from __future__ import annotations

import sys
from pathlib import Path

from lxml import etree

HERE = Path(__file__).resolve().parent
OUT = HERE / "documentation"
FIG = OUT / "v2_figures"
DECK = OUT / "C2_Image_PDF_PII_POC_Deck.pptx"
DIAG = FIG / "_diagrams.pptx"
DOCX = OUT / "C2_Image_PDF_PII_POC_Report.docx"

# ---------------------------------------------------------------- shared data
REAL = [  # short label, file, mean conf, confident words, findings tesseract-only, findings with VLM, read by, PII found, primary ID ok
    ("Aadhaar 1", "Addhar card.png", 52.2, 2, 0, 3, "VLM", "Aadhaar (checksum-valid), name, email", "Yes"),
    ("Aadhaar 2", "addhar card 2.png", 75.0, 1, 0, 1, "VLM", "Aadhaar (checksum-valid)", "Yes"),
    ("Passbook 2", "bank pass book 2.png", 43.1, 17, 1, 4, "VLM", "IFSC, mobile, name, email", "Yes (IFSC)"),
    ("Passbook 1", "bank pass book.png", 31.0, 1, 0, 3, "VLM", "IFSC, mobile, name", "Yes (IFSC)"),
    ("Bank stmt", "bank statement.png", 47.4, 3, 0, 3, "VLM", "IFSC, mobile, name", "Yes (IFSC)"),
    ("Driving lic.", "driving licence.png", 88.8, 49, 1, 1, "Tesseract", "Name", "No rule for DL number"),
    ("Credit card", "image_9.png", 31.7, 1, 0, 0, "VLM", "None (card number fails Luhn: dummy)", "Correctly rejected"),
    ("PAN card", "pan card.png", 69.2, 6, 0, 3, "VLM", "PAN (validated), name, email", "Yes"),
    ("Passport", "passport.png", 0.0, 0, 0, 0, "VLM", "None (text read, no passport rule)", "No rule for passport"),
    ("Voter ID", "voter id card.png", 19.6, 1, 0, 1, "VLM", "Name", "No rule for EPIC number"),
]
PDFS = [
    ("01_personal_bank_statement.pdf", "Email, mobile, name, IFSC"),
    ("02_employee_onboarding_record.pdf", "Email, PAN, mobile, name, IFSC"),
    ("03_patient_intake_summary.pdf", "Email, mobile, name, postal address"),
    ("04_mobile_service_invoice.pdf", "Email, mobile, name"),
    ("05_rental_application_summary.pdf", "Email, mobile, name"),
]

# palette (hex)
NAVY, TEAL, INK, GREY, LIGHT = "1F3A5F", "0F766E", "1E293B", "64748B", "F1F5F9"
TEAL_L, AMBER, AMBER_L, RED, RED_L, GREEN, GREEN_L, WHITE = (
    "CCFBF1", "B45309", "FEF3C7", "B91C1C", "FEE2E2", "15803D", "DCFCE7", "FFFFFF")


# =================================================================== DECK
def build_deck() -> None:
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.dml.color import RGBColor
    from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION
    from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
    from pptx.oxml.ns import qn
    from pptx.util import Inches, Pt

    def rgb(h): return RGBColor.from_string(h)

    def runs(para, txt, size, color, bold, font="Calibri"):
        """'**x**' toggles bold inside a line."""
        for i, part in enumerate(txt.split("**")):
            if not part:
                continue
            r = para.add_run()
            r.text = part
            f = r.font
            f.size, f.name, f.bold = Pt(size), font, (bold or i % 2 == 1)
            f.color.rgb = rgb(color)

    def bulletize(para, level):
        pPr = para._p.get_or_add_pPr()
        pPr.set("marL", str(int(Inches(0.28 + 0.3 * level))))
        pPr.set("indent", str(int(-Inches(0.22))))
        bf = etree.SubElement(pPr, qn("a:buFont")); bf.set("typeface", "Arial")
        bc = etree.SubElement(pPr, qn("a:buChar")); bc.set("char", "•" if level == 0 else "–")

    def text(slide, x, y, w, h, paras, size=16, color=INK, bold=False, align=PP_ALIGN.LEFT,
             anchor=MSO_ANCHOR.TOP, space=6):
        tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
        tf = tb.text_frame
        tf.word_wrap, tf.vertical_anchor = True, anchor
        tf.margin_left = tf.margin_right = Inches(0.05)
        tf.margin_top = tf.margin_bottom = Inches(0.03)
        for i, p in enumerate([paras] if isinstance(paras, (str, dict)) else paras):
            p = {"t": p} if isinstance(p, str) else p
            para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            para.alignment = p.get("align", align)
            para.space_after = Pt(p.get("space", space))
            runs(para, p["t"], p.get("size", size), p.get("color", color), p.get("bold", bold))
            if "bullet" in p:
                bulletize(para, p["bullet"])
        return tb

    def B(t, level=0, **kw):  # bullet paragraph
        return {"t": t, "bullet": level, **kw}

    def box(slide, x, y, w, h, txt, fill=LIGHT, fg=INK, size=13, bold=False, line=None,
            shape=MSO_SHAPE.ROUNDED_RECTANGLE, align=PP_ALIGN.CENTER):
        s = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
        if shape == MSO_SHAPE.ROUNDED_RECTANGLE:
            s.adjustments[0] = 0.12
        s.fill.solid(); s.fill.fore_color.rgb = rgb(fill)
        if line:
            s.line.color.rgb = rgb(line); s.line.width = Pt(1.25)
        else:
            s.line.fill.background()
        s.shadow.inherit = False
        tf = s.text_frame
        tf.word_wrap, tf.vertical_anchor = True, MSO_ANCHOR.MIDDLE
        for m in ("margin_left", "margin_right"):
            setattr(tf, m, Inches(0.06))
        tf.margin_top = tf.margin_bottom = Inches(0.03)
        for i, ln in enumerate(txt.split("\n")):
            para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            para.alignment = align
            first = i == 0
            runs(para, ln, size if first else size - 2, fg, bold and first)
        return s

    def arrow(slide, x1, y1, x2, y2, color=GREY, width=1.75, head=True):
        c = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
        c.line.color.rgb = rgb(color); c.line.width = Pt(width)
        if head:
            ln = c.line._get_or_add_ln()
            t = etree.SubElement(ln, qn("a:tailEnd")); t.set("type", "triangle"); t.set("w", "med"); t.set("len", "med")
        return c

    def label(slide, x, y, t, color=GREY, size=11, bold=True, w=0.6):
        return text(slide, x, y, w, 0.3, {"t": t, "size": size, "color": color, "bold": bold})

    def table(slide, x, y, rows, widths, size=11, row_h=0.34, head=NAVY, fills=None):
        shp = slide.shapes.add_table(len(rows), len(rows[0]), Inches(x), Inches(y),
                                     Inches(sum(widths)), Inches(row_h * len(rows)))
        tbl = shp.table
        for c, w in enumerate(widths):
            tbl.columns[c].width = Inches(w)
        for r, row in enumerate(rows):
            tbl.rows[r].height = Inches(row_h)
            for c, val in enumerate(row):
                cell = tbl.cell(r, c)
                cell.margin_left = cell.margin_right = Inches(0.07)
                cell.margin_top = cell.margin_bottom = Inches(0.03)
                cell.vertical_anchor = MSO_ANCHOR.MIDDLE
                cell.fill.solid()
                fill = head if r == 0 else (fills or {}).get((r, c)) or (fills or {}).get(r) or (WHITE if r % 2 else LIGHT)
                cell.fill.fore_color.rgb = rgb(fill)
                tf = cell.text_frame; tf.word_wrap = True
                para = tf.paragraphs[0]
                runs(para, str(val), size, WHITE if r == 0 else INK, r == 0)
        return tbl

    def chart_cols(slide, x, y, w, h, cats, series, colors, point_colors=None, maxv=None, legend=True, fmt="0"):
        cd = CategoryChartData(); cd.categories = cats
        for name, vals in series:
            cd.add_series(name, vals)
        gf = slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(x), Inches(y), Inches(w), Inches(h), cd)
        ch = gf.chart
        ch.font.size, ch.font.name = Pt(11), "Calibri"
        ch.has_legend = legend and len(series) > 1
        if ch.has_legend:
            ch.legend.position, ch.legend.include_in_layout = XL_LEGEND_POSITION.TOP, False
        plot = ch.plots[0]
        plot.gap_width, plot.overlap = 60, -10
        plot.has_data_labels = True
        dl = plot.data_labels
        dl.font.size, dl.number_format, dl.number_format_is_linked = Pt(10), fmt, False
        dl.position = XL_LABEL_POSITION.OUTSIDE_END
        for s, col in zip(plot.series, colors):
            s.format.fill.solid(); s.format.fill.fore_color.rgb = rgb(col)
        if point_colors:
            for i, col in enumerate(point_colors):
                pt = plot.series[0].points[i]
                pt.format.fill.solid(); pt.format.fill.fore_color.rgb = rgb(col)
        va = ch.value_axis
        if maxv:
            va.maximum_scale = maxv
        va.minimum_scale = 0
        if maxv and maxv <= 10:
            va.major_unit = 1
        va.has_major_gridlines = True
        va.major_gridlines.format.line.color.rgb = rgb("E2E8F0")
        va.format.line.fill.background()
        va.tick_labels.font.size = Pt(10)
        ch.category_axis.tick_labels.font.size = Pt(10)
        return ch

    # ------------------------------------------------------------ diagrams
    def d_architecture(s, oy):
        box(s, 0.35, oy + 1.55, 1.75, 1.1, "Target folder\nimages · PDFs", fill=LIGHT, line="CBD5E1", size=14, bold=True)
        box(s, 2.55, oy + 1.55, 1.85, 1.1, "Discovery &\nDispatcher\nscope gate, type sniffing", fill=LIGHT, line="CBD5E1", size=14, bold=True)
        box(s, 4.85, oy + 0.45, 2.75, 1.25, "Image scanner\nTesseract → confidence gate\n→ local VLM fallback", fill=TEAL_L, line=TEAL, size=14, bold=True)
        box(s, 4.85, oy + 2.5, 2.75, 1.25, "Document scanner (PDF)\nnative text or page OCR\nper-page coverage", fill=TEAL_L, line=TEAL, size=14, bold=True)
        box(s, 8.05, oy + 0.95, 2.35, 2.3, "Shared detection\ndetect_text()\nregex + context words\nchecksum validators\nemail-zone exclusions\nGLiNER person names",
            fill=NAVY, fg=WHITE, size=15, bold=True)
        box(s, 10.85, oy + 0.6, 2.15, 1.1, "Coverage tracker\n+ Sanitization guard", fill=LIGHT, line="CBD5E1", size=14, bold=True)
        box(s, 10.85, oy + 2.45, 2.15, 1.1, "Reports\nXLSX · JSONL · handoffs", fill=LIGHT, line="CBD5E1", size=14, bold=True)
        arrow(s, 2.1, oy + 2.1, 2.55, oy + 2.1)
        arrow(s, 4.4, oy + 1.9, 4.85, oy + 1.15); arrow(s, 4.4, oy + 2.3, 4.85, oy + 3.0)
        arrow(s, 7.6, oy + 1.1, 8.05, oy + 1.6); arrow(s, 7.6, oy + 3.1, 8.05, oy + 2.6)
        arrow(s, 10.4, oy + 1.6, 10.85, oy + 1.15); arrow(s, 10.4, oy + 2.6, 10.85, oy + 3.0)
        box(s, 0.35, oy + 4.25, 12.65, 0.6,
            "Runs fully offline on the laptop  ·  raw PII stays in memory and is never written  ·  every file gets an honest coverage state",
            fill=TEAL_L, fg=TEAL, size=14, bold=True)

    def d_baseline(s, oy):
        steps = [("1  Scope gate", "type + size checks\n(10 MB, 25 MP cap)"),
                 ("2  Normalise", "EXIF rotation,\nRGB conversion"),
                 ("3  Tesseract OCR", "eng + hin,\ntext + word boxes"),
                 ("4  Rule engine", "regex patterns +\ncontext keywords"),
                 ("5  Validators", "Verhoeff (Aadhaar)\nLuhn (cards), PAN"),
                 ("6  Sanitised finding", "type, confidence,\nlocation, no value")]
        w, gap, x = 1.85, 0.27, 0.4
        for i, (t, sub) in enumerate(steps):
            fill, fg = (NAVY, WHITE) if i in (2, 4) else (TEAL_L, INK)
            box(s, x, oy + 0.6, w, 0.95, t, fill=fill, fg=fg, size=14, bold=True)
            text(s, x, oy + 1.65, w, 0.9, {"t": sub, "size": 12, "color": GREY, "align": PP_ALIGN.CENTER})
            if i < len(steps) - 1:
                arrow(s, x + w, oy + 1.07, x + w + gap, oy + 1.07)
            x += w + gap

    def d_zones(s, oy):
        x, w = 0.5, 6.0
        zones = [("HEADER", "From: Sender Name <sender@company.com>\nTo / Cc: colleague addresses", 0.95, "DBEAFE", "1D4ED8"),
                 ("BODY", "Hi team, please call the vendor on +91 9XXXX XXXXX\nand share the PAN on file …", 1.25, WHITE, GREY),
                 ("SIGNATURE", "Regards, Sender Name · Senior Manager\nM: +91 9XXXX XXXXX · E: sender@company.com", 1.05, AMBER_L, AMBER),
                 ("DISCLAIMER", "This e-mail is confidential … contact\nhelpdesk@company.com / 1800-XXX-XXXX", 0.85, AMBER_L, AMBER)]
        rules = [("Email addresses excluded", "1D4ED8"),
                 ("Everything reported", GREEN),
                 ("Phone + email excluded\nname, PAN, address still reported", AMBER),
                 ("Phone + email excluded", AMBER)]
        y = oy + 0.2
        for (name, body, h, fill, col), (rule, rcol) in zip(zones, rules):
            box(s, x, y, w, h, f"{name}\n{body}", fill=fill, fg=INK, size=13, bold=True, line=col,
                shape=MSO_SHAPE.RECTANGLE, align=PP_ALIGN.LEFT)
            arrow(s, x + w + 0.05, y + h / 2, x + w + 0.75, y + h / 2, color=rcol)
            box(s, x + w + 0.8, y + h / 2 - 0.36, 3.7, 0.72, rule, fill=WHITE, fg=rcol, line=rcol, size=13, bold=True)
            y += h + 0.12
        text(s, 11.2, oy + 0.3, 1.9, 4.2, [
            {"t": "Rules", "size": 14, "bold": True, "color": NAVY},
            {"t": "Zones apply only when the text looks like an e-mail.", "size": 12},
            {"t": "Exclusions are logged as sanitised audit records with counts, never silently dropped.", "size": 12},
            {"t": "Same logic for images and PDFs.", "size": 12}])

    def d_final_flow(s, oy):
        yA, yB, yC = oy + 0.95, oy + 3.0, oy + 4.8
        box(s, 0.3, yA - 0.45, 1.3, 0.9, "Image", fill=LIGHT, line="CBD5E1", size=15, bold=True)
        box(s, 1.95, yA - 0.5, 1.95, 1.0, "Tesseract OCR\nwords + confidence", fill=TEAL_L, line=TEAL, size=14, bold=True)
        box(s, 4.1, yA - 0.85, 2.6, 1.7, "Confident read?\n5+ words ≥ 80\nmean ≥ 70", fill=WHITE, line=NAVY,
            size=13, bold=True, shape=MSO_SHAPE.DIAMOND)
        box(s, 7.05, yA - 0.5, 2.7, 1.0, "Detect\nrules · validators · zones · GLiNER", fill=NAVY, fg=WHITE, size=14, bold=True)
        box(s, 10.15, yA - 0.45, 2.85, 0.9, "FULLY_SCANNED", fill=GREEN_L, fg=GREEN, line=GREEN, size=15, bold=True)
        box(s, 4.2, yB - 0.55, 2.4, 1.1, "Local VLM\nqwen3-vl:2b-instruct\nOllama · localhost only", fill=TEAL_L, line=TEAL, size=14, bold=True)
        box(s, 7.25, yB - 0.75, 2.3, 1.5, "Usable text?\n≥ 10 letters/digits", fill=WHITE, line=NAVY, size=13, bold=True,
            shape=MSO_SHAPE.DIAMOND)
        box(s, 10.15, yB - 0.5, 2.85, 1.0, "Detect on VLM text\nFULLY_SCANNED · engine = VLM_OCR", fill=GREEN_L, fg=GREEN, line=GREEN, size=14, bold=True)
        box(s, 6.95, yC - 0.5, 2.9, 1.0, "Detect on Tesseract text\nPARTIALLY_SCANNED\nOCR_LOW_CONFIDENCE", fill=AMBER_L, fg=AMBER, line=AMBER, size=14, bold=True)
        arrow(s, 1.6, yA, 1.95, yA); arrow(s, 3.9, yA, 4.2, yA)
        arrow(s, 6.6, yA, 7.05, yA); label(s, 6.6, yA - 0.35, "Yes", GREEN)
        arrow(s, 9.75, yA, 10.15, yA)
        arrow(s, 5.4, yA + 0.8, 5.4, yB - 0.55); label(s, 5.5, yA + 0.95, "No", RED)
        arrow(s, 6.6, yB, 7.25, yB)
        arrow(s, 9.55, yB, 10.15, yB); label(s, 9.6, yB - 0.35, "Yes", GREEN)
        arrow(s, 8.4, yB + 0.75, 8.4, yC - 0.5); label(s, 8.5, yB + 0.85, "No", RED)
        text(s, 0.3, yB - 0.4, 3.7, 2.6, [
            {"t": "Why two stages?", "size": 14, "bold": True, "color": NAVY},
            {"t": "Tesseract takes ~1–5 s and reads clean scans well.", "size": 12},
            {"t": "The VLM takes minutes, so it only runs when Tesseract’s own confidence says the read is weak.", "size": 12},
            {"t": "If both fail, the file is never reported clean.", "size": 12, "bold": True}])

    def d_pdf_flow(s, oy):
        yA, yU, yD = oy + 2.0, oy + 0.35, oy + 3.65
        box(s, 0.25, yA - 0.45, 1.15, 0.9, "PDF page", fill=LIGHT, line="CBD5E1", size=14, bold=True)
        box(s, 1.7, yA - 0.75, 2.0, 1.5, "Native text\n> 30 chars?", fill=WHITE, line=NAVY, size=13, bold=True, shape=MSO_SHAPE.DIAMOND)
        box(s, 4.0, yA - 0.75, 2.0, 1.5, "OCR enabled &\nTesseract found?", fill=WHITE, line=NAVY, size=12, bold=True, shape=MSO_SHAPE.DIAMOND)
        box(s, 6.3, yA - 0.5, 1.75, 1.0, "Render ×2\nskip if truly blank", fill=TEAL_L, line=TEAL, size=13, bold=True)
        box(s, 8.35, yA - 0.5, 1.55, 1.0, "Tesseract\nOCR", fill=TEAL_L, line=TEAL, size=13, bold=True)
        box(s, 10.2, yA - 0.75, 2.2, 1.5, "≥ 10 letters\n/ digits?", fill=WHITE, line=NAVY, size=13, bold=True, shape=MSO_SHAPE.DIAMOND)
        box(s, 1.55, yU - 0.3, 2.3, 0.75, "Detect  (NATIVE_TEXT)", fill=NAVY, fg=WHITE, size=13, bold=True)
        box(s, 10.15, yU - 0.3, 2.3, 0.75, "Detect  (OCR)", fill=NAVY, fg=WHITE, size=13, bold=True)
        box(s, 3.85, yD - 0.35, 2.3, 0.8, "Page unread\nOCR disabled / missing / error", fill=RED_L, fg=RED, line=RED, size=13, bold=True)
        box(s, 10.15, yD - 0.35, 2.3, 0.8, "Page unread\nno usable OCR text", fill=RED_L, fg=RED, line=RED, size=13, bold=True)
        arrow(s, 1.4, yA, 1.7, yA); arrow(s, 3.7, yA, 4.0, yA); arrow(s, 6.0, yA, 6.3, yA)
        arrow(s, 8.05, yA, 8.35, yA); arrow(s, 9.9, yA, 10.2, yA)
        label(s, 3.65, yA - 0.35, "No", RED); label(s, 5.95, yA - 0.35, "Yes", GREEN)
        arrow(s, 2.7, yA - 0.75, 2.7, yU + 0.45); label(s, 2.8, yA - 1.05, "Yes", GREEN)
        arrow(s, 5.0, yA + 0.75, 5.0, yD - 0.35); label(s, 5.1, yA + 0.8, "No", RED)
        arrow(s, 11.3, yA - 0.75, 11.3, yU + 0.45); label(s, 11.4, yA - 1.05, "Yes", GREEN)
        arrow(s, 11.3, yA + 0.75, 11.3, yD - 0.35); label(s, 11.4, yA + 0.8, "No", RED)
        box(s, 0.25, oy + 4.55, 12.2, 0.75,
            "Coverage: unread pages → uninspected_ranges · OCR = PARTIALLY_SCANNED (FAILED if no page could be read) · code OCR_PAGES_UNREAD"
            "\nPages beyond the 200-page cap → listed as uninspected · PARSER_LIMIT_EXCEEDED",
            fill=TEAL_L, fg=TEAL, size=13, bold=True)

    def d_vlm_journey(s, oy):
        cards = [("Attempt 1", "qwen3-vl:2b, no output cap", "Some images loop until the 15-min timeout", RED, RED_L),
                 ("Attempt 2", "Cap output at 512 tokens", "Model spends all 512 on hidden “thinking”: empty answer", RED, RED_L),
                 ("Attempt 3", "Cap at 2048 tokens", "Still only thinking after 10 min: empty answer", RED, RED_L),
                 ("Fix", "qwen3-vl:2b-instruct (no thinking)", "PAN and Aadhaar card: 3/3 key fields read in ~4–5 min", GREEN, GREEN_L)]
        x, w = 0.4, 2.95
        for i, (h, what, res, col, fill) in enumerate(cards):
            box(s, x, oy + 0.3, w, 0.55, h, fill=col, fg=WHITE, size=15, bold=True)
            box(s, x, oy + 0.95, w, 0.9, what, fill=LIGHT, line="CBD5E1", size=14, bold=True)
            box(s, x, oy + 1.95, w, 1.2, res, fill=fill, fg=col, line=col, size=14, bold=True)
            if i < 3:
                arrow(s, x + w + 0.02, oy + 1.4, x + w + 0.18, oy + 1.4)
            x += w + 0.2
        text(s, 0.4, oy + 3.45, 12.4, 1.2, [
            {"t": "Root cause: the installed model is the “thinking” build (Ollama renderer qwen3-vl-thinking). It ignores think:false and /no_think, "
                  "so the token budget is used up before any answer is written.", "size": 14},
            {"t": "Lesson: check a model’s template and capabilities (ollama show) before tuning timeouts.", "size": 14, "bold": True, "color": NAVY}])

    def c_confidence(s, x, y, w, h):
        cats = [r[0] for r in REAL] + ["Synthetic set\n(lowest of 19)"]
        vals = [r[2] for r in REAL] + [79.0]
        cols = [GREEN if (r[2] >= 70 and r[3] >= 5) else RED for r in REAL] + [GREEN]
        chart_cols(s, x, y, w, h, cats, [("Mean Tesseract confidence", vals)], [RED], point_colors=cols, maxv=100, legend=False)

    def c_findings(s, x, y, w, h):
        cats = [r[0] for r in REAL]
        chart_cols(s, x, y, w, h, cats, [("Tesseract only", [r[4] for r in REAL]),
                                         ("With VLM fallback", [r[5] for r in REAL])], ["94A3B8", TEAL], maxv=5)

    # ------------------------------------------------------------ deck
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    blank = prs.slide_layouts[6]
    total = 20
    state = {"n": 0}

    def new(title, sub=None, notes=None):
        s = prs.slides.add_slide(blank)
        state["n"] += 1
        bar = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, Inches(0.18), Inches(7.5))
        bar.fill.solid(); bar.fill.fore_color.rgb = rgb(TEAL); bar.line.fill.background()
        text(s, 0.45, 0.3, 12.4, 0.7, {"t": title, "size": 28, "bold": True, "color": NAVY})
        if sub:
            text(s, 0.47, 0.95, 12.4, 0.45, {"t": sub, "size": 15, "color": GREY})
        text(s, 0.45, 7.02, 8, 0.3, {"t": "Radon C2 · Image & PDF PII Detection POC · 17 Nov 2026", "size": 10, "color": GREY})
        text(s, 11.9, 7.02, 1.0, 0.3, {"t": f"{state['n']} / {total}", "size": 10, "color": GREY, "align": PP_ALIGN.RIGHT})
        if notes:
            s.notes_slide.notes_text_frame.text = notes
        return s

    # 1 title
    s = prs.slides.add_slide(blank); state["n"] += 1
    bg = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, prs.slide_width, prs.slide_height)
    bg.fill.solid(); bg.fill.fore_color.rgb = rgb(NAVY); bg.line.fill.background()
    band = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, Inches(5.2), prs.slide_width, Inches(0.08))
    band.fill.solid(); band.fill.fore_color.rgb = rgb("5EEAD4"); band.line.fill.background()
    text(s, 0.8, 1.6, 11.5, 0.6, {"t": "RADON C2 · PRIVACY DATA MAPPER", "size": 16, "bold": True, "color": "5EEAD4"})
    text(s, 0.8, 2.2, 11.5, 1.6, {"t": "Finding Personal Data in Images and PDFs", "size": 44, "bold": True, "color": WHITE})
    text(s, 0.8, 3.75, 11.5, 1.0, {"t": "Proof of concept: approach, failures, fixes, results and next steps", "size": 22, "color": "CBD5E1"})
    text(s, 0.8, 5.55, 11.5, 0.9, [{"t": "Engineering review · 17 November 2026", "size": 16, "color": WHITE},
                                   {"t": "Offline · CPU-only laptop · zero raw PII persisted", "size": 14, "color": "94A3B8"}])

    # 2 agenda
    s = new("Agenda")
    items = ["The problem and what we set out to prove", "Architecture at a glance", "Phase 1: the Tesseract + rules baseline",
             "Phase 2: e-mail screenshots and person names", "Phase 3: local AI model evaluation", "Phase 4: hardening the PDF path",
             "Phase 5: real phone photos break the baseline", "The fixes: confidence gate and VLM fallback",
             "Results on the real test set", "Limitations, improvements and next steps"]
    for i, t in enumerate(items):
        col, row = divmod(i, 5)
        x, y = 0.6 + col * 6.3, 1.45 + row * 1.05
        box(s, x, y, 0.65, 0.65, str(i + 1), fill=TEAL if i < 9 else NAVY, fg=WHITE, size=18, bold=True, shape=MSO_SHAPE.OVAL)
        text(s, x + 0.85, y + 0.08, 5.2, 0.6, {"t": t, "size": 18})

    # 3 problem
    s = new("The problem", "Personal data hides inside pixels, where normal text search cannot see it")
    text(s, 0.5, 1.6, 6.2, 5.0, [
        {"t": "Company file shares hold photos of ID cards, scanned forms, bank passbooks and screenshots of e-mails.", "size": 17},
        {"t": "To map personal data (DPDP Act, GDPR) we must find it inside these files, without leaking it in the process.", "size": 17},
        {"t": "What the POC had to prove", "size": 18, "bold": True, "color": NAVY},
        B("Read text from images and PDFs **reliably**", size=16),
        B("Detect Indian and common PII with **few false alarms**", size=16),
        B("Run **fully offline** on a normal laptop", size=16),
        B("**Never store raw values**; only type, confidence and location", size=16),
        B("**Never call a file clean** when it could not be read", size=16)])
    for i, (t, sub, col) in enumerate([("Aadhaar · PAN", "Government IDs, checksum-validated", NAVY),
                                       ("Mobile · E-mail", "Contact details, context-scored", TEAL),
                                       ("IFSC · Card · UPI · GSTIN", "Financial identifiers", AMBER),
                                       ("Names · Addresses", "Rules + GLiNER language model", GREEN)]):
        box(s, 7.3, 1.65 + i * 1.28, 5.5, 1.08, f"{t}\n{sub}", fill=WHITE, fg=col, line=col, size=18, bold=True)

    # 4 scope & environment
    s = new("Scope and test environment")
    table(s, 0.5, 1.5, [["In scope", "Out of scope (this POC)"],
                        ["PNG, JPG, WebP, TIFF, BMP images", "Office files (handled by the document scanner)"],
                        ["PDFs: text pages and scanned pages", "Audio and video"],
                        ["10 PII types (Aadhaar, PAN, card, mobile, …)", "Handwriting"],
                        ["E-mail screenshots (zones)", "Cloud or hosted AI services"]], [3.6, 3.6], size=13, row_h=0.55)
    table(s, 8.1, 1.5, [["Environment", "Value"],
                        ["CPU", "Intel i5-8250U, 4 cores"],
                        ["RAM", "8 GB (≈1–2 GB free)"],
                        ["GPU", "None usable (UHD 620)"],
                        ["OCR", "Tesseract 5.4 (eng+hin)"],
                        ["Models", "GLiNER · qwen3-vl:2b-instruct"],
                        ["Runtime", "Python 3.14 · Ollama 0.40"]], [1.5, 3.2], size=13, row_h=0.55)
    text(s, 0.5, 5.55, 12.4, 1.4, [
        {"t": "Two datasets", "size": 17, "bold": True, "color": NAVY},
        B("**Synthetic set**: 20 generated images (ID cards, forms, e-mail screenshots, negatives, corrupt file)", size=15),
        B("**Real test set**: 15 files: 5 PDFs + 10 phone photos/scans of Aadhaar, PAN, passport, voter ID, driving licence, passbooks, a card", size=15)])

    # 5 architecture
    s = new("Architecture at a glance", "One shared detection step serves both images and PDFs")
    d_architecture(s, 1.5)

    # 6 baseline
    s = new("Phase 1 · The baseline (13 Nov)", "Classic OCR plus a deterministic rule engine")
    d_baseline(s, 1.4)
    box(s, 0.4, 4.35, 6.1, 2.2, "Result on 10 synthetic images\n100% precision · 100% recall\n~1.7 s per image · corrupt file safely trapped",
        fill=GREEN_L, fg=GREEN, line=GREEN, size=18, bold=True)
    text(s, 6.9, 4.35, 6.0, 2.4, [
        {"t": "Why rules + checksums?", "size": 16, "bold": True, "color": NAVY},
        B("Deterministic and explainable: every finding has a rule ID", size=14),
        B("Checksums remove look-alike numbers (Verhoeff, Luhn)", size=14),
        B("Fast: no model needed for structured IDs", size=14)])

    # 7 detection engine
    s = new("How detection works", "Pattern → context → validation → sanitised record")
    table(s, 0.5, 1.5, [["PII type", "Category", "Check"],
                        ["AADHAAR", "Government ID", "12 digits + Verhoeff checksum"],
                        ["PAN", "Government ID", "AAAAA9999A + entity letter"],
                        ["PAYMENT_CARD", "Financial", "Luhn mod-10"],
                        ["IFSC · GSTIN · UPI_ID", "Financial", "Format + validator"],
                        ["MOBILE_IN · EMAIL", "Contact", "Pattern + context words"],
                        ["POSTAL_ADDRESS", "Contact", "Context + pattern"],
                        ["PERSON_NAME", "Identity", "Label rules + GLiNER"]], [2.6, 1.8, 3.1], size=13, row_h=0.5)
    text(s, 8.3, 1.5, 4.6, 5.2, [
        {"t": "Confidence scoring", "size": 16, "bold": True, "color": NAVY},
        {"t": "Nearby words like “PAN”, “Aadhaar” or “mobile” raise confidence (e.g. 0.95 → 0.99).", "size": 14},
        {"t": "What is stored", "size": 16, "bold": True, "color": NAVY},
        {"t": "Type, category, confidence, rule IDs, detection method, count and location (file, page, OCR engine). Never the value.", "size": 14},
        {"t": "Safety net", "size": 16, "bold": True, "color": NAVY},
        {"t": "A sanitisation guard scans all 10 output artifacts for leaked values, host paths and spreadsheet formula injection.", "size": 14}])

    # 8 email zones
    s = new("Phase 2 · E-mail screenshots (16 Nov)", "Signature and header contacts are not reportable PII under our policy")
    d_zones(s, 1.45)

    # 9 names
    s = new("Phase 2 · Finding names without labels", "Rules see “Name: Priya”, but not a name under “Best regards,”")
    text(s, 0.5, 1.6, 6.3, 5.0, [
        {"t": "GLiNER: a small local language model for named entities", "size": 17, "bold": True, "color": NAVY},
        B("Model: urchade/gliner_multi_pii-v1, loaded offline", size=15),
        B("Label “person”, threshold **0.80**", size=15),
        B("Group-word filter drops “All Staff”, “HR Team”, “Office Admin”", size=15),
        B("Adds PERSON_NAME or raises an existing rule hit", size=15),
        B("Names are **never** excluded by e-mail zones", size=15),
        {"t": "Cost", "size": 17, "bold": True, "color": NAVY},
        B("~25 s one-time load, then 0.5–1.5 s per image", size=15)])
    table(s, 7.3, 1.7, [["Calibration (synthetic e-mails)", "Score"],
                        ["Real names", "≥ 0.84"],
                        ["Group mailboxes / roles", "≤ 0.74"],
                        ["Chosen threshold", "0.80"]], [3.8, 1.6], size=14, row_h=0.6)
    box(s, 7.3, 4.4, 5.4, 1.6, "Synthetic benchmark after Phase 2\n20 images · 100% precision · 100% recall",
        fill=GREEN_L, fg=GREEN, line=GREEN, size=17, bold=True)

    # 10 model evaluation
    s = new("Phase 3 · Can a local AI model do better?", "Measured on the 8 GB laptop, not assumed")
    table(s, 0.5, 1.5, [["Model", "Role tried", "Speed", "Outcome"],
                        ["qwen2.5-coder:3b (text)", "Classify OCR text", "10–70 s / image", "Missed names, accepted invalid IDs: rejected"],
                        ["qwen3-vl:2b (vision, thinking)", "Read the image", "170–200 s / image", "Perfect on clean image, invented contacts on degraded: off by default"],
                        ["GLiNER multi-PII", "Find names in text", "0.5–1.5 s / image", "Reliable at 0.80 threshold: adopted"],
                        ["qwen3-vl:2b-instruct (vision)", "Read weak images", "2–7.5 min / image", "Read real ID photos correctly: adopted as fallback (Phase 5)"]],
          [3.2, 2.2, 1.9, 5.1], size=13, row_h=0.72,
          fills={(1, 3): RED_L, (2, 3): AMBER_L, (3, 3): GREEN_L, (4, 3): GREEN_L})
    box(s, 0.5, 5.4, 12.4, 1.0, "Design rule we kept: models may only read or suggest text. The deterministic engine and checksums decide what is PII.",
        fill=TEAL_L, fg=TEAL, size=16, bold=True)

    # 11 PDF hardening
    s = new("Phase 4 · Hardening the PDF path (16 Nov)", "PDFs were scanned, but not as carefully as images")
    table(s, 0.5, 1.5, [["Gap found", "Risk", "Fix"],
                        ["No e-mail-zone exclusions", "Signature contacts counted in PDF but not in PNG", "Shared detect_text() for both paths"],
                        ["No GLiNER names", "Unlabelled names missed", "Same shared function"],
                        ["OCR errors silently skipped", "Unreadable PDF reported FULLY_SCANNED", "Per-page unread list, OCR_PAGES_UNREAD"],
                        ["Tesseract missing → no error", "Whole scanned PDF reported clean", "Coverage FAILED, page listed"],
                        ["No page cap / quality check", "Huge files, garbage OCR", "200-page cap, ≥ 10 chars per page"]],
          [3.1, 4.3, 5.0], size=13, row_h=0.62, fills={(3, 1): RED_L, (4, 1): RED_L})
    text(s, 0.5, 5.45, 12.4, 1.2, [
        {"t": "Blank pages are detected from pixel range and skipped, so separator pages do not cause false “partial” results.", "size": 15},
        {"t": "Two regression tests added: scanned PDF without Tesseract must not be clean · e-mail PDF must exclude signature contacts.", "size": 15, "bold": True, "color": NAVY}])

    # 12 real photos failure
    s = new("Phase 5 · Real phone photos break the baseline", "First run on the user’s real test set (16 Nov)")
    text(s, 0.5, 1.55, 5.8, 5.2, [
        {"t": "What happened", "size": 17, "bold": True, "color": NAVY},
        B("PDFs: fine (native text)", size=15),
        B("10 photos: Tesseract read almost nothing: the PAN number came back empty, the Aadhaar number as noise", size=15),
        B("Yet **all 10 were reported FULLY_SCANNED**, with just 2 findings", size=15),
        {"t": "Why", "size": 17, "bold": True, "color": NAVY},
        B("Small text, textured card backgrounds, glare, camera blur", size=15),
        B("Upscaling ×2/×3, auto-contrast, sharpening, binarising and 3 page-segmentation modes: **none recovered the IDs**", size=15)])
    box(s, 6.8, 1.6, 6.0, 2.1, "8 of 10 photos\ncontained clear PII but were reported as clean",
        fill=RED_L, fg=RED, line=RED, size=22, bold=True)
    box(s, 6.8, 3.95, 6.0, 2.3, "This breaks our core rule:\nan unreadable scan must never come back clean",
        fill=WHITE, fg=NAVY, line=NAVY, size=20, bold=True)

    # 13 confidence gate
    s = new("Fix 1 · An OCR confidence gate", "Tesseract already tells us how sure it is, so we use it")
    c_confidence(s, 0.4, 1.45, 8.2, 5.4)
    text(s, 8.9, 1.6, 4.1, 5.2, [
        {"t": "Rule", "size": 17, "bold": True, "color": NAVY},
        {"t": "A read is weak when there are fewer than **5 words with confidence ≥ 80**, or the **mean confidence is below 70**.", "size": 14},
        {"t": "Evidence", "size": 17, "bold": True, "color": NAVY},
        {"t": "All 19 readable synthetic images average ≥ 79; the driving licence 88.8. Failing photos sit at 0–75.", "size": 14},
        {"t": "Effect", "size": 17, "bold": True, "color": NAVY},
        {"t": "Weak reads become PARTIALLY_SCANNED with code OCR_LOW_CONFIDENCE. No false-clean reports; synthetic results unchanged.", "size": 14}])

    # 14 VLM journey
    s = new("Fix 2 · A local vision model as fallback", "Getting the VLM to answer took three attempts")
    d_vlm_journey(s, 1.45)

    # 15 final flow
    s = new("The pipeline today", "Fast path for clean images, careful path for hard ones")
    d_final_flow(s, 1.3)

    # 16 results table
    s = new("Results on the real test set (17 Nov)", "15 files · 48 min end to end · all files FULLY_SCANNED")
    rows = [["File", "Read by", "PII found", "Key ID"]]
    fills = {}
    for i, r in enumerate(REAL, start=1):
        rows.append([r[0], r[6], r[7], r[8]])
        fills[(i, 3)] = GREEN_L if r[8].startswith(("Yes", "Correctly")) else AMBER_L
    rows.append(["5 PDFs", "PDF text", "Email, mobile, name in all; PAN, IFSC, address in some", "Yes"])
    fills[(len(rows) - 1, 3)] = GREEN_L
    table(s, 0.5, 1.45, rows, [1.7, 1.3, 6.1, 3.3], size=12, row_h=0.43, fills=fills)

    # 17 before/after chart
    s = new("Before and after", "Findings per photo, and how the coverage state changed")
    c_findings(s, 0.4, 1.4, 7.6, 5.4)
    table(s, 8.3, 1.6, [["Run", "Clean", "Partial", "Images with PII"],
                        ["1 · Tesseract only", "10", "0", "2 of 10"],
                        ["2 · + confidence gate", "1", "9", "2 of 10"],
                        ["3 · + VLM (instruct)", "10", "0", "8 of 10"]], [1.95, 0.75, 0.8, 1.2], size=12, row_h=0.55,
          fills={(1, 1): RED_L, (3, 3): GREEN_L})
    text(s, 8.3, 4.0, 4.6, 2.8, [
        {"t": "Run 1 was wrong in a dangerous way: clean on paper, PII in reality.", "size": 14},
        {"t": "Run 2 was honest but found little.", "size": 14},
        {"t": "Run 3 is honest and useful: findings went from 2 to 19 on the photos.", "size": 14, "bold": True, "color": GREEN}])

    # 18 limitations
    s = new("Limitations of the current system")
    lims = [("Speed", "VLM needs 2–7.5 min per weak image on this CPU: ~100 hard photos ≈ 7–8 hours."),
            ("Missing rules", "Passport, voter ID (EPIC), driving licence, date of birth, bank account: read but not detected."),
            ("VLM trust", "VLM text has no confidence score; it can invent contacts on very poor images. Checksums only guard IDs."),
            ("Coverage meaning", "FULLY_SCANNED means “text was read”, not “every PII type is covered”."),
            ("Small real test set", "10 photos + 5 text PDFs; no real scanned PDFs, no handwriting, manual ground truth only."),
            ("Other gaps", "GLiNER cuts long pages (~384 tokens); split-line names (passport) missed; DOCX images still on old path.")]
    for i, (h, t) in enumerate(lims):
        col, row = divmod(i, 3)
        x, y = 0.5 + col * 6.3, 1.45 + row * 1.8
        box(s, x, y, 6.0, 1.6, f"{h}\n{t}", fill=WHITE, fg=INK, line=AMBER if i < 3 else "CBD5E1", size=17, bold=True,
            align=PP_ALIGN.LEFT)

    # 19 improvements
    s = new("Improvements and roadmap")
    table(s, 0.5, 1.45, [["Priority", "Improvement", "Benefit"],
                         ["1", "Add rules: passport (+ MRZ check digits), EPIC, DL, DOB, bank account", "Closes the misses we already read"],
                         ["1", "Fast second OCR engine (RapidOCR / PaddleOCR on ONNX) before the VLM", "Seconds instead of minutes per photo"],
                         ["2", "Cross-check VLM text against Tesseract tokens; flag VLM-only findings for review", "Limits hallucination risk"],
                         ["2", "Labelled real dataset (incl. scanned PDFs) with precision / recall", "Measured, not anecdotal, accuracy"],
                         ["3", "16 GB RAM or GPU: larger VLM (qwen3-vl:4b), parallel workers", "Better reads, higher throughput"],
                         ["3", "Chunked NER, rotation detection (OSD), DOCX images on shared path", "Fewer silent misses"]],
          [1.1, 7.0, 4.3], size=13, row_h=0.68, fills={(1, 0): RED_L, (2, 0): RED_L, (3, 0): AMBER_L, (4, 0): AMBER_L})

    # 20 summary
    s = new("Summary and next steps")
    for i, (h, t, col, fill) in enumerate([
            ("Where we are", "Offline image + PDF PII detection that is honest about what it could read. Real ID photos now yield Aadhaar, PAN, IFSC, contacts and names.", GREEN, GREEN_L),
            ("What we learned", "Synthetic 100% scores hid real-world OCR failure. Confidence must gate “clean”. Check a model’s template before tuning it.", NAVY, LIGHT),
            ("Next two steps", "Add the five missing ID rules, then trial a fast ONNX OCR engine to cut VLM use and scan time.", TEAL, TEAL_L)]):
        box(s, 0.5 + i * 4.18, 1.6, 3.95, 3.9, f"{h}\n{t}", fill=fill, fg=col, line=col, size=20, bold=True)
    text(s, 0.5, 5.85, 12.4, 0.8, {"t": "50 automated tests passing · reports in out_test_data_vlm/ · config in config/components/C2/settings.yaml",
                                    "size": 14, "color": GREY, "align": PP_ALIGN.CENTER})

    assert state["n"] == total, state["n"]
    OUT.mkdir(parents=True, exist_ok=True)
    prs.save(DECK)

    # diagram-only deck for document figures (same drawing code, exported to PNG by PowerPoint)
    d = Presentation()
    d.slide_width, d.slide_height = Inches(13.333), Inches(7.5)
    for fn in (lambda s: d_architecture(s, 0.3), lambda s: d_baseline(s, 0.3), lambda s: d_zones(s, 0.3),
               lambda s: d_pdf_flow(s, 0.3), lambda s: d_final_flow(s, 0.2), lambda s: d_vlm_journey(s, 0.2),
               lambda s: c_confidence(s, 0.3, 0.3, 12.7, 6.0), lambda s: c_findings(s, 0.3, 0.3, 12.7, 6.0)):
        fn(d.slides.add_slide(d.slide_layouts[6]))
    FIG.mkdir(parents=True, exist_ok=True)
    d.save(DIAG)
    print("deck ->", DECK, "| diagrams ->", DIAG)


# =================================================================== DOC
FIGS = ["fig1_architecture", "fig2_baseline", "fig3_email_zones", "fig4_pdf_flow", "fig5_final_flow",
        "fig6_vlm_journey", "fig7_confidence", "fig8_findings"]


def crop_figures() -> None:
    from PIL import Image, ImageChops
    for i, name in enumerate(FIGS, start=1):
        src = FIG / f"Slide{i}.PNG"
        if not src.exists():
            src = FIG / f"Slide{i}.png"
        im = Image.open(src).convert("RGB")
        diff = ImageChops.difference(im, Image.new("RGB", im.size, (255, 255, 255)))
        box = diff.getbbox()
        pad = 30
        box = (max(box[0] - pad, 0), max(box[1] - pad, 0), min(box[2] + pad, im.width), min(box[3] + pad, im.height))
        im.crop(box).save(FIG / f"{name}.png")


def build_doc() -> None:
    from docx import Document
    from docx.enum.section import WD_SECTION
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Inches, Mm, Pt, RGBColor

    crop_figures()
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Mm(210), Mm(297)
    sec.left_margin = sec.right_margin = Inches(0.9)
    sec.top_margin = sec.bottom_margin = Inches(0.85)

    def color(h): return RGBColor.from_string(h)

    st = doc.styles
    normal = st["Normal"]
    normal.font.name, normal.font.size = "Calibri", Pt(10.5)
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), "Calibri")
    normal.paragraph_format.space_after = Pt(5)
    normal.paragraph_format.line_spacing = 1.12
    for name, size, col, before in (("Heading 1", 16, NAVY, 16), ("Heading 2", 12.5, TEAL, 10)):
        h = st[name]
        h.font.name, h.font.size, h.font.bold = "Calibri", Pt(size), True
        h.font.color.rgb = color(col)
        rf = h.element.rPr.rFonts
        for a in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
            rf.set(qn(a), "Calibri")
        for a in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
            rf.attrib.pop(qn(a), None)
        h.paragraph_format.space_before, h.paragraph_format.space_after = Pt(before), Pt(5)
        h.paragraph_format.keep_with_next = True

    def para(t, bold=False, italic=False, size=None, col=None, align=None, after=None, style=None):
        p = doc.add_paragraph(style=style)
        for i, part in enumerate(t.split("**")):
            if part:
                r = p.add_run(part)
                r.bold, r.italic = bold or i % 2 == 1, italic
                if size: r.font.size = Pt(size)
                if col: r.font.color.rgb = color(col)
        if align is not None: p.alignment = align
        if after is not None: p.paragraph_format.space_after = Pt(after)
        return p

    def bullets(items, style="List Bullet"):
        for t in items:
            p = para(t, style=style, after=2)
            p.paragraph_format.left_indent = Inches(0.3)

    def numbered(items):
        bullets(items, "List Number")

    def shade(cell, hexcol):
        tcPr = cell._tc.get_or_add_tcPr()
        sh = OxmlElement("w:shd"); sh.set(qn("w:val"), "clear"); sh.set(qn("w:color"), "auto"); sh.set(qn("w:fill"), hexcol)
        tcPr.append(sh)

    def table(rows, widths, size=9.5, fills=None, head=NAVY):
        t = doc.add_table(rows=len(rows), cols=len(rows[0]))
        t.style = "Table Grid"
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        for r, row in enumerate(rows):
            for c, val in enumerate(row):
                cell = t.cell(r, c)
                cell.width = Inches(widths[c])
                cell.text = ""
                p = cell.paragraphs[0]
                p.paragraph_format.space_after = Pt(1)
                p.paragraph_format.line_spacing = 1.0
                for i, part in enumerate(str(val).split("**")):
                    if part:
                        run = p.add_run(part)
                        run.font.size = Pt(size)
                        run.bold = r == 0 or i % 2 == 1
                        if r == 0: run.font.color.rgb = color(WHITE)
                fill = head if r == 0 else (fills or {}).get((r, c)) or (fills or {}).get(r)
                if fill: shade(cell, fill)
        # rows never split across pages; header row repeats on page breaks
        for row in t.rows:
            cs = OxmlElement("w:cantSplit"); cs.set(qn("w:val"), "true"); row._tr.get_or_add_trPr().append(cs)
        th = OxmlElement("w:tblHeader"); th.set(qn("w:val"), "true"); t.rows[0]._tr.get_or_add_trPr().append(th)
        doc.add_paragraph().paragraph_format.space_after = Pt(2)
        return t

    def callout(title, body, fill=TEAL_L, col=TEAL):
        t = doc.add_table(rows=1, cols=1)
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        c = t.cell(0, 0); c.width = Inches(6.4); shade(c, fill)
        p = c.paragraphs[0]
        r = p.add_run(title + "  "); r.bold = True; r.font.color.rgb = color(col)
        for i, part in enumerate(body.split("**")):
            if part:
                rr = p.add_run(part); rr.bold = i % 2 == 1
        doc.add_paragraph().paragraph_format.space_after = Pt(2)

    fig_no = {"n": 0}

    def figure(name, caption, width=6.4):
        doc.add_picture(str(FIG / f"{name}.png"), width=Inches(width))
        doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
        doc.paragraphs[-1].paragraph_format.keep_with_next = True  # caption stays with its figure
        fig_no["n"] += 1
        para(f"Figure {fig_no['n']}: {caption}", italic=True, size=9, col=GREY, align=WD_ALIGN_PARAGRAPH.CENTER, after=8)

    def field(p, instr):
        r = p.add_run()
        for typ, txt in (("begin", None), (None, instr), ("separate", None), (None, "1"), ("end", None)):
            if typ:
                fc = OxmlElement("w:fldChar"); fc.set(qn("w:fldCharType"), typ); r._r.append(fc)
            elif txt == instr:
                it = OxmlElement("w:instrText"); it.set(qn("xml:space"), "preserve"); it.text = instr; r._r.append(it)
            else:
                tt = OxmlElement("w:t"); tt.text = txt; r._r.append(tt)
        return r

    def page_break():
        doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)

    # ---------- title page
    for _ in range(5):
        doc.add_paragraph()
    para("RADON C2 · PRIVACY DATA MAPPER", bold=True, size=13, col=TEAL, after=6)
    para("Finding Personal Data in Images and PDFs", bold=True, size=28, col=NAVY, after=6)
    para("Proof of Concept Report: approach, failures, fixes, results and next steps", size=14, col=GREY, after=30)
    table([["Item", "Detail"],
           ["Document", "C2 Image & PDF PII Detection: POC Report (v2.0)"],
           ["Date", "17 November 2026"],
           ["Status", "For engineering review"],
           ["Supersedes", "Image-Based PII Detection POC v1.0 (13 November 2026)"],
           ["Scope", "Static images (PNG, JPG, WebP, TIFF, BMP) and PDF files"],
           ["Classification", "Internal engineering evaluation"]], [1.6, 4.8], size=10)
    para("Privacy note: no personal values from any test image or PDF are reproduced in this report. Results are described by PII type only.",
         italic=True, size=9, col=GREY)
    page_break()

    # ---------- TOC
    para("Table of Contents", bold=True, size=16, col=NAVY, after=10)
    field(doc.add_paragraph(), 'TOC \\o "1-2" \\h \\z \\u')
    page_break()

    # footer with page numbers
    fp = sec.footer.paragraphs[0]
    fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = fp.add_run("Radon C2 · Image & PDF PII Detection POC  ·  Page "); r.font.size = Pt(8.5); r.font.color.rgb = color(GREY)
    field(fp, "PAGE").font.size = Pt(8.5)
    r = fp.add_run(" of "); r.font.size = Pt(8.5); r.font.color.rgb = color(GREY)
    field(fp, "NUMPAGES").font.size = Pt(8.5)

    H1 = lambda t: doc.add_heading(t, level=1)
    H2 = lambda t: doc.add_heading(t, level=2)

    # ---------- 1 executive summary
    H1("1. Executive Summary")
    para("This report describes the proof of concept (POC) for finding personal data (PII) inside images and PDF files with "
         "Radon C2, the Privacy Data Mapper. The system runs fully offline on a normal laptop, reports only the type and location "
         "of each finding, and never writes the personal value itself.")
    para("The work moved through five phases. Each phase was triggered by a concrete failure, and each fix was verified on data:")
    numbered([
        "**Baseline (13 Nov):** Tesseract OCR plus a rule engine with checksum validators. 100% precision and recall on 10 synthetic images.",
        "**E-mail screenshots and names (16 Nov):** policy-based exclusion of signature, header and disclaimer contacts, and person-name "
        "detection with the GLiNER model. 100% precision and recall on an extended 20-image synthetic set.",
        "**Local AI model evaluation (16 Nov):** text and vision models were measured on the laptop; only GLiNER was adopted at that point.",
        "**PDF hardening (16 Nov):** the PDF path was brought to parity with images, and silent OCR failures were made visible.",
        "**Real phone photos (16–17 Nov):** a real-world test set showed that Tesseract cannot read photographed ID cards and that the "
        "system had reported such photos as clean. This was fixed with an OCR confidence gate and a local vision-language model (VLM) fallback."])
    callout("Where we are now.",
            "On the 15-file real test set every file is read. All 5 PDFs return correct findings. In the photos, PII was found in 8 of 10 "
            "images (up from 2), including checksum-valid Aadhaar numbers, a validated PAN and IFSC codes on all bank documents. One dummy "
            "card number was correctly rejected. Passport, voter-ID and driving-licence numbers are read but not yet detected, because rules "
            "for them do not exist. 50 automated tests pass.")
    callout("Main limits.",
            "The VLM needs 2–7.5 minutes per hard image on this CPU-only laptop; five common Indian identifier types lack rules; "
            "VLM output has no confidence score of its own; and the real test set is still small.", fill=AMBER_L, col=AMBER)

    # ---------- 2 objective & scope
    H1("2. Objective and Scope")
    H2("2.1 Objective")
    para("Company file shares contain photos of ID cards, scanned forms, bank passbooks and screenshots of e-mails. Text search cannot "
         "see personal data inside pixels. The POC had to show that C2 can:")
    bullets(["read text from images and PDFs reliably;",
             "detect Indian and common PII types with few false alarms;",
             "run fully offline on standard hardware;",
             "store only sanitised findings (type, confidence, location), never raw values;",
             "never report a file as clean when its content could not actually be read."])
    H2("2.2 Scope")
    table([["In scope", "Out of scope for this POC"],
           ["Images: PNG, JPG/JPEG, WebP, TIFF, BMP", "Office files (covered by the document scanner)"],
           ["PDF: selectable-text pages and scanned pages", "Audio and video"],
           ["10 PII types (Section 3.2)", "Handwritten text"],
           ["E-mail screenshots with zone-based exclusions", "Cloud or hosted AI services"]], [3.2, 3.2])
    H2("2.3 Test environment")
    table([["Item", "Value"],
           ["Hardware", "Intel Core i5-8250U (4 cores), 8 GB RAM (typically 1–2 GB free), no usable GPU"],
           ["OS / runtime", "Windows 11 Pro · Python 3.14.4"],
           ["OCR", "Tesseract 5.4.0 (languages eng + hin) via pytesseract 0.3.13 · Pillow 12.3"],
           ["PDF", "pypdf 6.14 (text) · pypdfium2 5.12 (page rendering)"],
           ["Models", "GLiNER 0.2.30 (urchade/gliner_multi_pii-v1) · Ollama 0.40.16 with qwen3-vl:2b-instruct"],
           ["Tests", "pytest 9.1 · 50 automated tests"]], [1.4, 5.0])
    H2("2.4 Datasets")
    bullets(["**Synthetic set (20 images):** generated ID cards, tax forms, contact slips, e-mail screenshots (body vs signature, header-only, "
             "disclaimers, nested threads, Hindi signature), a clean negative, invalid checksums and a corrupt file.",
             "**Real test set (15 files):** 5 PDFs (bank statement, onboarding record, patient intake, invoice, rental application) and "
             "10 real phone photos or scans: two Aadhaar cards, PAN card, passport, voter ID, driving licence, two passbooks, a bank statement and a payment card."])

    # ---------- 3 architecture
    H1("3. System Architecture")
    para("C2 scans an approved folder, sends each file to a format-specific scanner, and runs all extracted text through one shared "
         "detection step. Extracted text exists only in memory and is deleted after detection.")
    figure("fig1_architecture", "C2 architecture for images and PDFs")
    H2("3.1 Components")
    table([["Component", "Code", "Responsibility"],
           ["Discovery & dispatcher", "src/c2/discovery/", "Scope gate, type sniffing, resource IDs"],
           ["Image scanner", "handlers/image_scanner.py", "Limits, EXIF rotation, Tesseract, confidence gate, VLM fallback"],
           ["Document scanner (PDF)", "handlers/document_scanner.py", "Native text, page rendering + OCR, per-page coverage, page cap"],
           ["Shared detection", "detect_text() in image_scanner.py", "Rule engine + e-mail zones + GLiNER for both paths"],
           ["Rule engine & validators", "detection/engine.py, validators.py", "Patterns, context scoring, Verhoeff, Luhn, PAN, IFSC, GSTIN"],
           ["E-mail zones", "detection/email_zones.py", "Header / body / signature / disclaimer split and exclusions"],
           ["Names", "detection/ner.py", "GLiNER person names, threshold, group-word filter"],
           ["Coverage & output", "evidence/, output/", "Coverage states, sanitisation guard, XLSX/JSONL/handoff reports"]],
          [1.6, 2.2, 2.6])
    H2("3.2 PII types detected")
    table([["Subtype", "Category", "How it is confirmed"],
           ["AADHAAR", "Government ID", "12 digits, Verhoeff checksum, context words"],
           ["PAN", "Government ID", "Format AAAAA9999A, entity-type letter, context"],
           ["PAYMENT_CARD", "Financial", "Card pattern + Luhn mod-10"],
           ["IFSC, GSTIN, UPI_ID", "Financial", "Format + validator"],
           ["MOBILE_IN, EMAIL_ADDRESS", "Contact", "Pattern + context words"],
           ["POSTAL_ADDRESS", "Contact", "Context + address pattern"],
           ["PERSON_NAME", "Identity", "Label rules + GLiNER model"]], [2.0, 1.4, 3.0])
    para("Each finding records type, category, confidence, rule IDs, detection methods (e.g. REGEX + VALIDATOR + CONTEXT), match count "
         "and location (file, page, extraction method such as NATIVE_TEXT, TESSERACT or VLM_OCR). A sanitisation guard checks all ten "
         "output artifacts for leaked values, host paths and spreadsheet formula injection before they are published.")

    # ---------- 4 approach
    H1("4. Approach and How It Evolved")
    H2("4.1 Phase 1: Baseline (13 November)")
    para("The first design used a classic, deterministic pipeline: check the file, normalise the image, read it with Tesseract, match "
         "patterns, confirm candidates with checksums and emit a sanitised record.")
    figure("fig2_baseline", "Phase 1 baseline pipeline")
    para("On 10 synthetic images covering all five formats, rotated and low-contrast cases, a clean negative, invalid checksums and a "
         "corrupt file, the baseline scored **100% precision and 100% recall** at about **1.7 s per image**. Rules were chosen over a "
         "model because they are explainable (every finding has a rule ID), fast, and checksums remove look-alike numbers.")
    H2("4.2 Phase 2: E-mail screenshots and person names (16 November)")
    para("Screenshots of e-mails produced noise: every signature, From/To header and disclaimer contributed phone numbers and e-mail "
         "addresses that the business does not treat as reportable PII. The agreed policy is: in **signature** and **disclaimer** zones, "
         "exclude only phone numbers and e-mail addresses; exclude e-mail addresses in the **header**; keep everything in the **body**. "
         "Names, addresses and ID numbers are always reported, wherever they appear.")
    figure("fig3_email_zones", "E-mail zones and what each zone excludes", width=6.2)
    para("Zones are applied only when the text looks like an e-mail. Every exclusion is written to the coverage record as a sanitised "
         "audit entry (type, zone, count, and page for PDFs), so nothing is silently dropped.")
    para("The rules also missed names that have no label, for example a name under “Best regards,”. GLiNER, a small local named-entity "
         "model, was added for the label “person” at threshold **0.80**. On the synthetic e-mails real names scored ≥ 0.84 and group "
         "mailboxes such as “All Staff” ≤ 0.74; a group-word filter removes role names. It costs about 25 s to load once and 0.5–1.5 s per image. "
         "With both changes the 20-image synthetic set scored **100% precision and recall**.")
    H2("4.3 Phase 3: Local AI model evaluation (16 November)")
    para("Before adding any model we measured it on the target laptop:")
    table([["Model", "Role tried", "Speed", "Outcome"],
           ["qwen2.5-coder:3b (text only)", "Classify OCR text", "10–70 s / image", "Missed names, accepted invalid Aadhaar/PAN/card. Rejected."],
           ["qwen3-vl:2b (vision, thinking)", "Read the image", "170–200 s / image", "Perfect on a clean image; invented e-mail/phone on a degraded one. Off by default."],
           ["GLiNER multi-PII", "Find names", "0.5–1.5 s / image", "Reliable at threshold 0.80. Adopted."],
           ["qwen3-vl:2b-instruct (vision)", "Read weak images", "2–7.5 min / image", "Reads real ID photos. Adopted as fallback in Phase 5."]],
          [1.8, 1.2, 1.1, 2.3], fills={(1, 3): RED_L, (2, 3): AMBER_L, (3, 3): GREEN_L, (4, 3): GREEN_L})
    para("Design rule kept from this phase: a model may only **read text** or **suggest names**. Whether something is an Aadhaar, PAN or "
         "card number is always decided by the deterministic engine and its checksums.")
    H2("4.4 Phase 4: PDF hardening (16 November)")
    para("A review of the PDF path found four gaps compared with the image path: no e-mail-zone exclusions, no GLiNER names, OCR "
         "failures swallowed silently (a scanned PDF could be marked FULLY_SCANNED even when no page was read, including when Tesseract "
         "was not installed), and no page cap or OCR quality check. The fixes route both paths through one shared detect_text() function "
         "and track every page that needed OCR but could not be read.")
    figure("fig4_pdf_flow", "How each PDF page is processed and how unread pages reach the coverage record")
    para("Truly blank pages (almost no pixel variation) are skipped so that separator pages do not create false “partial” results. "
         "A page with only a few native characters, such as a page number, is scanned using that text instead of being marked unread.")
    H2("4.5 Phase 5: Real phone photos (16–17 November)")
    para("The real test set changed the picture. The PDFs were fine, but Tesseract read almost nothing from the photos: no part of the "
         "PAN number, and only noise where the Aadhaar number was printed. Despite this, the first run reported **all 10 photos as "
         "FULLY_SCANNED with only 2 findings**. Eight photos with clearly visible PII were therefore reported as clean.")
    para("Image preprocessing was tried first: grayscale, ×2 and ×3 upscaling, auto-contrast, sharpening, binarisation and three "
         "Tesseract page-segmentation modes (3, 6 and 11). None recovered the ID numbers. The photos have small text on textured, "
         "glossy card backgrounds, which defeats classic OCR.")
    para("**Fix 1: confidence gate.** Tesseract reports a confidence per word. A read is now treated as weak when fewer than 5 words "
         "(of 3+ characters) have confidence ≥ 80, or the mean confidence is below 70. The data separates cleanly: every readable "
         "synthetic image averages ≥ 79 and the driving licence 88.8, while the failing photos sit between 0 and 75.")
    figure("fig7_confidence", "Mean Tesseract confidence per real photo (red = flagged as weak read)")
    para("**Fix 2: VLM fallback.** When the read is weak, the image is sent to a local vision-language model through Ollama "
         "(localhost only, proxy disabled, image down-scaled to 1024 px). Making this work took three attempts, summarised below.")
    figure("fig6_vlm_journey", "From an empty VLM answer to a working fallback")
    figure("fig5_final_flow", "The image pipeline today")

    # ---------- 5 failures
    H1("5. Failures Encountered and Resolutions")
    table([["#", "Failure", "Impact", "Resolution", "Verified by"],
           ["F1", "Signature/header contacts reported as PII", "Noise in e-mail screenshots", "Zone-based exclusion policy", "Synthetic e-mail set, unit tests"],
           ["F2", "Unlabelled names missed", "Names under sign-offs lost", "GLiNER at 0.80 + group-word filter", "Synthetic set, test_ner"],
           ["F3", "Text-only LLM unreliable", "Wrong IDs accepted", "Rejected; rules + checksums decide", "Measured on laptop"],
           ["F4", "PDF path lacked exclusions and names", "Same page gives different results as PDF vs PNG", "Shared detect_text()", "E-mail PDF test"],
           ["F5", "PDF OCR failures silent", "False clean report", "Per-page unread list, OCR_PAGES_UNREAD, PARTIAL / FAILED", "No-Tesseract PDF test"],
           ["F6", "No PDF page cap", "Unbounded work", "200-page cap, uninspected range", "Code review"],
           ["F7", "Tesseract cannot read real photos", "8 of 10 photos falsely clean", "Confidence gate → PARTIALLY_SCANNED", "Real set run 2, unit test"],
           ["F8", "Preprocessing did not help", "No recovery of IDs", "Moved to VLM fallback", "Experiment log"],
           ["F9", "Thinking VLM loops / returns empty", "15-min timeouts, no text", "Output cap, then qwen3-vl:2b-instruct", "Direct probes, real set run 3"],
           ["F10", "VLM timeout too short (300 s)", "Slow images dropped", "Timeout 900 s + 768-token cap", "Real set run 3"]],
          [0.35, 1.55, 1.35, 1.75, 1.4], size=8.5, fills={(5, 2): RED_L, (7, 2): RED_L})
    para("The two most important failures (F5 and F7) had the same shape: the system could not read a file but still called it clean. "
         "Both are now closed by the same principle: **a file is only FULLY_SCANNED when its text was actually read with confidence**. "
         "Every other outcome produces PARTIALLY_SCANNED or FAILED, with a reason code and the unread pages listed.")

    # ---------- 6 results
    H1("6. Current Results")
    H2("6.1 Synthetic benchmark")
    para("The 20-image synthetic set (16 Nov) scores **100% precision, 100% recall** with 38 findings (16 names, 7 e-mails, 7 mobiles, "
         "5 PANs, 2 addresses, 1 Aadhaar). Clean negatives return no findings, invalid checksums are rejected, and the corrupt file is "
         "trapped as CORRUPT_UNREADABLE. The confidence gate does not change any synthetic result (all average ≥ 79).")
    H2("6.2 Real test set")
    para("Final run on 17 November with the confidence gate and qwen3-vl:2b-instruct fallback: 15 files in 48 minutes; every file read.")
    rows = [["File", "Read by", "PII found", "Key identifier"]]
    fills = {}
    for i, r in enumerate(REAL, start=1):
        rows.append([r[1], r[6], r[7], r[8]])
        fills[(i, 3)] = GREEN_L if r[8].startswith(("Yes", "Correctly")) else AMBER_L
    for name, found in PDFS:
        rows.append([name, "PDF text", found, "Yes"])
        fills[(len(rows) - 1, 3)] = GREEN_L
    table(rows, [1.9, 0.8, 2.3, 1.4], size=8.5, fills=fills)
    figure("fig8_findings", "Findings per photo before and after the VLM fallback")
    table([["Run", "Photos clean", "Photos partial", "Photos with PII found", "Assessment"],
           ["1 · Tesseract only", "10", "0", "2 of 10", "Wrong: PII present but reported clean"],
           ["2 · + confidence gate", "1", "9", "2 of 10", "Honest, but little found"],
           ["3 · + VLM (instruct)", "10", "0", "8 of 10", "Honest and useful"]], [1.5, 0.9, 0.9, 1.2, 1.9],
          fills={(1, 4): RED_L, (2, 4): AMBER_L, (3, 4): GREEN_L})
    para("Of the two photos with no findings, the payment card is correct (its number fails the Luhn check, so it is a dummy) and the "
         "passport is a rule gap: a direct probe confirmed the VLM read the passport number, name, date of birth and machine-readable lines, "
         "but C2 has no passport rule. The same gap explains why only names were found on the driving licence and voter ID.")
    H2("6.3 Performance")
    table([["Path", "Typical time", "Notes"],
           ["PDF with native text", "< 2 s per file", "No OCR needed"],
           ["Image, confident Tesseract read", "1–5 s per image", "Plus one-time GLiNER load ~25 s"],
           ["Image, VLM fallback", "2–7.5 min per image", "CPU only; model kept warm for 5 min"],
           ["Real test set, end to end", "48 min / 15 files", "9 images used the VLM"]], [2.2, 1.6, 2.6])
    H2("6.4 Automated tests")
    para("50 automated tests pass, including new regression tests for: a scanned PDF without Tesseract (must report FAILED, never clean), "
         "an e-mail rendered as PDF (signature contacts excluded, body phone kept), and the OCR confidence calculation.")

    # ---------- 7 limitations
    H1("7. Limitations of the Current System")
    table([["Area", "Limitation", "Effect"],
           ["Speed", "VLM fallback takes 2–7.5 min per weak image on a CPU-only 8 GB laptop", "~100 hard photos ≈ 7–8 hours"],
           ["Rule coverage", "No rules for passport, voter ID (EPIC), driving licence, date of birth, bank account number", "Text is read but these IDs are not reported"],
           ["VLM trust", "VLM output has no confidence score; on very poor images it can invent text", "Checksums guard IDs, not names, phones or e-mails"],
           ["Coverage meaning", "FULLY_SCANNED means the text was read, not that every PII type is covered", "Rule gaps are invisible in coverage"],
           ["Test data", "10 real photos + 5 text PDFs; no real scanned PDFs or handwriting; manual ground truth", "Accuracy on real data is indicative, not measured"],
           ["Classic OCR", "Tesseract fails on photographed cards", "Hard photos depend on the slow VLM"],
           ["Names", "GLiNER truncates long text (~384 tokens); surname/given-name on separate lines (passport) missed", "Some names missed"],
           ["Other paths", "DOCX embedded images still use plain detection and ignore OCR errors", "Same false-clean risk there"],
           ["E-mail zones", "Heuristic, label-based (mainly English); images and PDFs only, not .eml/.msg", "Unusual layouts may not be zoned"]],
          [1.2, 3.1, 2.1], size=8.5)

    # ---------- 8 improvements
    H1("8. Recommended Improvements")
    table([["Priority", "Improvement", "Benefit", "Effort"],
           ["1", "Add rules: passport (with MRZ check digits), EPIC, driving licence, date of birth, bank account (context-gated)", "Closes misses where text is already read", "Low"],
           ["1", "Add a fast second OCR engine (RapidOCR / PaddleOCR on ONNX Runtime, already installed) before the VLM", "Seconds instead of minutes; fewer VLM calls", "Medium"],
           ["2", "Cross-check VLM text against Tesseract tokens; flag findings that only the VLM saw", "Limits hallucination risk", "Medium"],
           ["2", "Labelled real dataset including scanned PDFs; report precision and recall per type", "Measured accuracy", "Medium"],
           ["2", "Coverage flag for unsupported ID types seen (e.g. “passport detected, no rule”)", "Rule gaps become visible", "Low"],
           ["3", "16 GB RAM or a GPU: larger VLM (qwen3-vl:4b) and parallel workers", "Better reads, higher throughput", "Hardware"],
           ["3", "Chunked NER, Tesseract rotation detection (OSD), DOCX images on the shared path", "Fewer silent misses", "Low–Medium"],
           ["3", "Skip unchanged files on re-scan (content hash)", "Faster repeat scans", "Low"]],
          [0.7, 3.0, 1.8, 0.9], size=8.5, fills={(1, 0): RED_L, (2, 0): RED_L, (3, 0): AMBER_L, (4, 0): AMBER_L, (5, 0): AMBER_L})

    # ---------- 9 conclusion
    H1("9. Conclusion")
    para("The POC shows that C2 can find personal data in images and PDFs offline, on ordinary hardware, without storing raw values. "
         "The most valuable lesson came from real data: a perfect synthetic score hid the fact that classic OCR cannot read photographed "
         "ID cards, and that the system was reporting those photos as clean. The pipeline now measures its own OCR confidence, uses a "
         "local vision model only when needed, and never reports a file as clean unless it was actually read.")
    para("The two recommended next steps are (1) adding the five missing Indian identifier rules, which closes the remaining misses on "
         "the real test set, and (2) trialling a fast ONNX-based OCR engine to reduce VLM use and scan time.")

    # ---------- appendices
    H1("Appendix A. Key Configuration")
    para("File: config/components/C2/settings.yaml", italic=True, col=GREY)
    table([["Setting", "Value", "Purpose"],
           ["ocr.languages", "eng, hin", "Tesseract languages"],
           ["ocr.min_confident_words / min_mean_conf", "5 / 70", "Confidence gate for images"],
           ["ocr.min_page_chars", "10", "Usable OCR text per PDF page"],
           ["limits.max_document_pages", "200", "PDF page cap"],
           ["vlm.enabled / model", "true / qwen3-vl:2b-instruct", "Local fallback reader"],
           ["vlm.max_side_px / num_ctx", "1024 / 4096", "Image size and context sent to the VLM"],
           ["vlm.num_predict / timeout_s", "768 / 900", "Output cap and per-image timeout"],
           ["email_exclusions.zones / subtypes", "HEADER, SIGNATURE, DISCLAIMER / EMAIL_ADDRESS, MOBILE_IN", "E-mail policy"],
           ["ner.model / threshold", "urchade/gliner_multi_pii-v1 / 0.80", "Person names"]], [2.3, 2.3, 1.8], size=8.5)
    H1("Appendix B. How to Reproduce")
    for cmd in ["ollama pull qwen3-vl:2b-instruct",
                "py scan.py --scan-root poc/image_pii/Test_Data --output-dir out_test_data_vlm",
                "py -m pytest tests -q"]:
        p = para(cmd, size=9.5, after=2)
        for r in p.runs:
            r.font.name = "Consolas"
    para("Reports are written to the output folder: pdm_report.xlsx (readable report), findings.jsonl, coverage.jsonl, failures.jsonl, "
         "resources.jsonl, evidence.jsonl and the C3/C4/C5 handoff files.")

    doc.save(DOCX)
    print("doc ->", DOCX)


if __name__ == "__main__":
    {"deck": build_deck, "doc": build_doc}[sys.argv[1]]()
