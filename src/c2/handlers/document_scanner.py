"""Method 2 — Document Scanner.
Parses Word (DOCX, legacy DOC), Excel (XLSX, legacy XLS), PowerPoint (PPTX),
PDF (selectable text and scanned-page OCR), CSV, TSV, and TXT files.
Extracts transient text segments with exact logical locations, executes PII detection,
inspects headers, footers, embedded images, slide notes, and returns sanitized findings.
"""

from __future__ import annotations

import csv
import io
import os
import re
from pathlib import Path
from typing import Any

from PIL import Image, ImageOps

from c2.detection.engine import DetectionEngine, PiiDetectionResult
from c2.evidence.coverage_tracker import CapabilityVector
from c2.evidence.sanitizer import sanitize_location
from c2.handlers.base import BaseScanner, HandlerResult
from c2.handlers.image_scanner import _alnum, detect_text, resolve_tesseract_cmd

_SUPPORTED_DOC_EXTS = {
    ".docx", ".doc", ".xlsx", ".xls", ".pptx", ".pdf", ".csv", ".tsv", ".txt"
}


class DocumentScanner(BaseScanner):
    def __init__(self, settings: dict[str, Any], detection_engine: DetectionEngine):
        super().__init__(settings, detection_engine)
        self.limits = settings.get("limits", {})
        self.max_doc_mb = self.limits.get("max_document_mb", 50)
        self.max_pages = self.limits.get("max_document_pages", 200)

        ocr_cfg = settings.get("ocr", {})
        self.tesseract_cmd = resolve_tesseract_cmd(settings)
        self.ocr_allowed = ocr_cfg.get("allowed", True)
        self.ocr_languages = "+".join(ocr_cfg.get("languages", ["eng"]))
        self.min_ocr_chars = ocr_cfg.get("min_page_chars", 10)  # fewer alnum chars = unreadable page
        self.exclusion_policy = settings.get("email_exclusions", {})
        self.ner_cfg = settings.get("ner", {})

    def can_handle(self, file_path: Path, mime_or_sniff: str) -> bool:
        ext = file_path.suffix.lower()
        if ext in _SUPPORTED_DOC_EXTS:
            return True
        if mime_or_sniff in ("pdf", "docx", "doc", "xlsx", "xls", "pptx", "csv", "tsv", "text"):
            return True
        return False

    def scan(self, file_path: Path, relative_path: str, resource_id: str) -> HandlerResult:
        size_bytes = file_path.stat().st_size if file_path.exists() else 0
        ext = file_path.suffix.lower()
        sanitized_rel_path = sanitize_location(relative_path)

        vector = CapabilityVector(
            RESOURCE_ENUMERATION="FULLY_SCANNED",
            METADATA_ANALYSIS="FULLY_SCANNED",
            CONTENT_ACCESS="FULLY_SCANNED",
            TEXT_EXTRACTION="FULLY_SCANNED",
            OCR="NOT_APPLICABLE",
            PII_DETECTION="FULLY_SCANNED",
        )

        if size_bytes > (self.max_doc_mb * 1024 * 1024):
            vector.CONTENT_ACCESS = "FAILED"
            vector.TEXT_EXTRACTION = "FAILED"
            return HandlerResult(
                resource_id=resource_id,
                relative_path=relative_path,
                storage_type="LOCAL_PATH",
                native_type="DOCUMENT",
                size_bytes=size_bytes,
                capability_vector=vector,
                failure_code="PARSER_LIMIT_EXCEEDED",
                failure_reason=f"File size {size_bytes} exceeds limit of {self.max_doc_mb}MB",
                native_id={"path": sanitized_rel_path},
            )

        try:
            if ext == ".docx":
                return self._scan_docx(file_path, relative_path, resource_id, size_bytes, vector)
            elif ext == ".doc":
                return self._scan_legacy_doc(file_path, relative_path, resource_id, size_bytes, vector)
            elif ext == ".xlsx":
                return self._scan_xlsx(file_path, relative_path, resource_id, size_bytes, vector)
            elif ext == ".xls":
                return self._scan_legacy_xls(file_path, relative_path, resource_id, size_bytes, vector)
            elif ext == ".pptx":
                return self._scan_pptx(file_path, relative_path, resource_id, size_bytes, vector)
            elif ext == ".pdf":
                return self._scan_pdf(file_path, relative_path, resource_id, size_bytes, vector)
            elif ext in (".csv", ".tsv"):
                return self._scan_delimited(file_path, relative_path, resource_id, size_bytes, vector, ext == ".tsv")
            elif ext == ".txt":
                return self._scan_txt(file_path, relative_path, resource_id, size_bytes, vector)
            else:
                vector.TEXT_EXTRACTION = "UNSUPPORTED"
                return HandlerResult(
                    resource_id=resource_id,
                    relative_path=relative_path,
                    storage_type="LOCAL_PATH",
                    native_type="UNKNOWN",
                    size_bytes=size_bytes,
                    capability_vector=vector,
                    failure_code="UNSUPPORTED_FORMAT",
                    failure_reason=f"Unsupported document extension: {ext}",
                    native_id={"path": sanitized_rel_path},
                )

        except Exception as exc:
            vector.TEXT_EXTRACTION = "FAILED"
            return HandlerResult(
                resource_id=resource_id,
                relative_path=relative_path,
                storage_type="LOCAL_PATH",
                native_type="DOCUMENT",
                size_bytes=size_bytes,
                capability_vector=vector,
                failure_code="PARSER_FAILED",
                failure_reason=f"Document parsing error: {str(exc)}",
                native_id={"path": sanitized_rel_path},
            )

    # --- DOCX Handler (Paragraphs, Tables, Headers, Footers, Embedded Images) ---
    def _scan_docx(self, path: Path, rel_path: str, res_id: str, size: int, vector: CapabilityVector) -> HandlerResult:
        import docx
        import pytesseract

        findings: list[PiiDetectionResult] = []
        sanitized_rel_path = sanitize_location(rel_path)

        try:
            doc = docx.Document(path)
        except Exception as e:
            vector.TEXT_EXTRACTION = "FAILED"
            return HandlerResult(
                resource_id=res_id,
                relative_path=rel_path,
                storage_type="LOCAL_PATH",
                native_type="DOCX",
                size_bytes=size,
                capability_vector=vector,
                failure_code="CORRUPT_UNREADABLE",
                failure_reason=f"Invalid or corrupted DOCX package: {str(e)}",
                native_id={"path": sanitized_rel_path},
            )

        # 1. Paragraphs
        for idx, p in enumerate(doc.paragraphs):
            txt = p.text.strip()
            if txt:
                loc = {
                    "source_type": "DOCX",
                    "relative_path": sanitized_rel_path,
                    "element": f"paragraph[{idx}]",
                }
                findings.extend(self.engine.detect(txt, base_location=loc))

        # 2. Tables
        for t_idx, table in enumerate(doc.tables):
            header_row = [cell.text.strip() for cell in table.rows[0].cells] if table.rows else []
            for r_idx, row in enumerate(table.rows[1:], start=1):
                for c_idx, cell in enumerate(row.cells):
                    cell_txt = cell.text.strip()
                    if cell_txt:
                        header = header_row[c_idx] if c_idx < len(header_row) else None
                        loc = {
                            "source_type": "DOCX",
                            "relative_path": sanitized_rel_path,
                            "element": f"table[{t_idx}].row[{r_idx}].col[{c_idx}]",
                            "field_name": header,
                        }
                        findings.extend(self.engine.detect(cell_txt, base_location=loc, field_context=header))

        # 3. Headers and Footers
        for s_idx, section in enumerate(doc.sections):
            try:
                header = section.header
                if header and not header.is_linked_to_previous:
                    for p_idx, p in enumerate(header.paragraphs):
                        txt = p.text.strip()
                        if txt:
                            loc = {"source_type": "DOCX", "relative_path": sanitized_rel_path, "element": f"section[{s_idx}].header.p[{p_idx}]"}
                            findings.extend(self.engine.detect(txt, base_location=loc))
                    for t_idx, tbl in enumerate(header.tables):
                        for r_idx, row in enumerate(tbl.rows):
                            for c_idx, cell in enumerate(row.cells):
                                txt = cell.text.strip()
                                if txt:
                                    loc = {"source_type": "DOCX", "relative_path": sanitized_rel_path, "element": f"section[{s_idx}].header.tbl[{t_idx}].r[{r_idx}].c[{c_idx}]"}
                                    findings.extend(self.engine.detect(txt, base_location=loc))
            except Exception:
                pass

            try:
                footer = section.footer
                if footer and not footer.is_linked_to_previous:
                    for p_idx, p in enumerate(footer.paragraphs):
                        txt = p.text.strip()
                        if txt:
                            loc = {"source_type": "DOCX", "relative_path": sanitized_rel_path, "element": f"section[{s_idx}].footer.p[{p_idx}]"}
                            findings.extend(self.engine.detect(txt, base_location=loc))
                    for t_idx, tbl in enumerate(footer.tables):
                        for r_idx, row in enumerate(tbl.rows):
                            for c_idx, cell in enumerate(row.cells):
                                txt = cell.text.strip()
                                if txt:
                                    loc = {"source_type": "DOCX", "relative_path": sanitized_rel_path, "element": f"section[{s_idx}].footer.tbl[{t_idx}].r[{r_idx}].c[{c_idx}]"}
                                    findings.extend(self.engine.detect(txt, base_location=loc))
            except Exception:
                pass

        # 4. Embedded Images OCR (if enabled)
        images_scanned = 0
        if self.ocr_allowed and os.path.exists(self.tesseract_cmd):
            try:
                for rel_id, part in doc.part.related_parts.items():
                    if hasattr(part, "content_type") and "image" in part.content_type:
                        images_scanned += 1
                        with Image.open(io.BytesIO(part.blob)) as img:
                            img = ImageOps.exif_transpose(img)
                            if img.mode not in ("RGB", "L"):
                                img = img.convert("RGB")
                            pytesseract.pytesseract.tesseract_cmd = self.tesseract_cmd
                            ocr_txt = pytesseract.image_to_string(img, lang=self.ocr_languages)
                            if ocr_txt.strip():
                                loc = {
                                    "source_type": "DOCX_IMAGE",
                                    "relative_path": sanitized_rel_path,
                                    "element": f"embedded_image[{part.partname}]",
                                }
                                img_fnds = self.engine.detect(ocr_txt.strip(), base_location=loc)
                                for f in img_fnds:
                                    if "OCR" not in f.detection_methods:
                                        f.detection_methods.append("OCR")
                                findings.extend(img_fnds)
            except Exception:
                pass

        if images_scanned > 0:
            vector.OCR = "FULLY_SCANNED"
        else:
            vector.OCR = "NOT_APPLICABLE"

        return HandlerResult(
            resource_id=res_id,
            relative_path=rel_path,
            storage_type="LOCAL_PATH",
            native_type="DOCX",
            size_bytes=size,
            capability_vector=vector,
            findings=findings,
            native_id={"path": sanitized_rel_path, "paragraphs": len(doc.paragraphs), "tables": len(doc.tables)},
        )

    # --- Legacy DOC (Word 97-2003) Handler ---
    def _scan_legacy_doc(self, path: Path, rel_path: str, res_id: str, size: int, vector: CapabilityVector) -> HandlerResult:
        import olefile

        findings: list[PiiDetectionResult] = []
        sanitized_rel_path = sanitize_location(rel_path)

        try:
            ole = olefile.OleFileIO(path)
            if not ole.exists("WordDocument"):
                raise ValueError("Missing WordDocument stream in OLE compound document")
            stream = ole.openstream("WordDocument").read()
            ole.close()
        except Exception as e:
            vector.TEXT_EXTRACTION = "FAILED"
            return HandlerResult(
                resource_id=res_id,
                relative_path=rel_path,
                storage_type="LOCAL_PATH",
                native_type="DOC",
                size_bytes=size,
                capability_vector=vector,
                failure_code="PARSER_FAILED",
                failure_reason=f"Failed to read legacy DOC file: {str(e)}",
                native_id={"path": sanitized_rel_path},
            )

        # Robust dual extraction: UTF-16LE lines and ASCII text blocks
        decoded_utf16 = stream.decode("utf-16le", errors="ignore")
        raw_lines = [line.strip() for line in decoded_utf16.split("\r") if len(line.strip()) > 3]

        # Also scrape printable ASCII text runs (>= 4 chars) to catch non-Unicode Word blocks
        ascii_runs = re.findall(rb"[\x20-\x7E\t\r\n]{4,}", stream)
        ascii_strings = [r.decode("latin1", errors="ignore").strip() for r in ascii_runs if len(r.strip()) > 3]

        seen_lines: set[str] = set()
        block_idx = 0

        for line in raw_lines:
            if line and line not in seen_lines:
                seen_lines.add(line)
                loc = {
                    "source_type": "DOC",
                    "relative_path": sanitized_rel_path,
                    "element": f"stream_block[{block_idx}]",
                }
                findings.extend(self.engine.detect(line, base_location=loc))
                block_idx += 1

        for line in ascii_strings:
            if line and line not in seen_lines:
                seen_lines.add(line)
                loc = {
                    "source_type": "DOC",
                    "relative_path": sanitized_rel_path,
                    "element": f"stream_block[{block_idx}]",
                }
                findings.extend(self.engine.detect(line, base_location=loc))
                block_idx += 1

        return HandlerResult(
            resource_id=res_id,
            relative_path=rel_path,
            storage_type="LOCAL_PATH",
            native_type="DOC",
            size_bytes=size,
            capability_vector=vector,
            findings=findings,
            native_id={"path": sanitized_rel_path, "format": "OLE_WordDocument"},
            metadata={"extraction_method": "OLE_STREAM_HEURISTIC"},
        )

    # --- XLSX Handler ---
    def _scan_xlsx(self, path: Path, rel_path: str, res_id: str, size: int, vector: CapabilityVector) -> HandlerResult:
        import openpyxl

        findings: list[PiiDetectionResult] = []
        sanitized_rel_path = sanitize_location(rel_path)

        try:
            wb = openpyxl.load_workbook(path, data_only=True)
        except Exception as e:
            vector.TEXT_EXTRACTION = "FAILED"
            return HandlerResult(
                resource_id=res_id,
                relative_path=rel_path,
                storage_type="LOCAL_PATH",
                native_type="XLSX",
                size_bytes=size,
                capability_vector=vector,
                failure_code="CORRUPT_UNREADABLE",
                failure_reason=f"Failed to load XLSX workbook: {str(e)}",
                native_id={"path": sanitized_rel_path},
            )

        for sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
            rows_iter = ws.iter_rows(values_only=True)
            try:
                headers = [str(c).strip() if c is not None else "" for c in next(rows_iter)]
            except StopIteration:
                continue

            for r_idx, row in enumerate(rows_iter, start=2):
                for c_idx, val in enumerate(row):
                    if val is not None:
                        val_str = str(val).strip()
                        if val_str:
                            col_letter = openpyxl.utils.get_column_letter(c_idx + 1)
                            header = headers[c_idx] if c_idx < len(headers) else None
                            loc = {
                                "source_type": "XLSX",
                                "relative_path": sanitized_rel_path,
                                "sheet": sheet_name,
                                "cell": f"{col_letter}{r_idx}",
                                "field_name": header,
                            }
                            findings.extend(self.engine.detect(val_str, base_location=loc, field_context=header))

        wb.close()
        return HandlerResult(
            resource_id=res_id,
            relative_path=rel_path,
            storage_type="LOCAL_PATH",
            native_type="XLSX",
            size_bytes=size,
            capability_vector=vector,
            findings=findings,
            native_id={"path": sanitized_rel_path, "sheets": len(wb.sheetnames)},
        )

    # --- Legacy XLS Handler (Excel 97-2003) ---
    def _scan_legacy_xls(self, path: Path, rel_path: str, res_id: str, size: int, vector: CapabilityVector) -> HandlerResult:
        import xlrd

        findings: list[PiiDetectionResult] = []
        sanitized_rel_path = sanitize_location(rel_path)

        try:
            wb = xlrd.open_workbook(path)
        except Exception as e:
            vector.TEXT_EXTRACTION = "FAILED"
            return HandlerResult(
                resource_id=res_id,
                relative_path=rel_path,
                storage_type="LOCAL_PATH",
                native_type="XLS",
                size_bytes=size,
                capability_vector=vector,
                failure_code="CORRUPT_UNREADABLE",
                failure_reason=f"Failed to read legacy XLS workbook: {str(e)}",
                native_id={"path": sanitized_rel_path},
            )

        for sheet_idx in range(wb.nsheets):
            sheet = wb.sheet_by_index(sheet_idx)
            if sheet.nrows == 0:
                continue

            headers = [str(sheet.cell_value(0, c)).strip() for c in range(sheet.ncols)]
            for r_idx in range(1, sheet.nrows):
                for c_idx in range(sheet.ncols):
                    val = sheet.cell_value(r_idx, c_idx)
                    val_str = str(val).strip()
                    if val_str:
                        col_char = chr(ord('A') + c_idx) if c_idx < 26 else f"Col{c_idx+1}"
                        header = headers[c_idx] if c_idx < len(headers) else None
                        loc = {
                            "source_type": "XLS",
                            "relative_path": sanitized_rel_path,
                            "sheet": sheet.name,
                            "cell": f"{col_char}{r_idx + 1}",
                            "field_name": header,
                        }
                        findings.extend(self.engine.detect(val_str, base_location=loc, field_context=header))

        return HandlerResult(
            resource_id=res_id,
            relative_path=rel_path,
            storage_type="LOCAL_PATH",
            native_type="XLS",
            size_bytes=size,
            capability_vector=vector,
            findings=findings,
            native_id={"path": sanitized_rel_path, "sheets": wb.nsheets},
            metadata={"extraction_method": "XLRD_LEGACY_PARSER"},
        )

    # --- PPTX Handler (Slides, Shapes, Slide Notes) ---
    def _scan_pptx(self, path: Path, rel_path: str, res_id: str, size: int, vector: CapabilityVector) -> HandlerResult:
        import pptx

        findings: list[PiiDetectionResult] = []
        sanitized_rel_path = sanitize_location(rel_path)

        try:
            prs = pptx.Presentation(path)
        except Exception as e:
            vector.TEXT_EXTRACTION = "FAILED"
            return HandlerResult(
                resource_id=res_id,
                relative_path=rel_path,
                storage_type="LOCAL_PATH",
                native_type="PPTX",
                size_bytes=size,
                capability_vector=vector,
                failure_code="CORRUPT_UNREADABLE",
                failure_reason=f"Failed to load PPTX presentation: {str(e)}",
                native_id={"path": sanitized_rel_path},
            )

        for s_idx, slide in enumerate(prs.slides, start=1):
            for shape_idx, shape in enumerate(slide.shapes):
                if shape.has_text_frame:
                    for p_idx, p in enumerate(shape.text_frame.paragraphs):
                        txt = p.text.strip()
                        if txt:
                            loc = {
                                "source_type": "PPTX",
                                "relative_path": sanitized_rel_path,
                                "slide": s_idx,
                                "shape": f"shape[{shape_idx}].p[{p_idx}]",
                            }
                            findings.extend(self.engine.detect(txt, base_location=loc))

                if shape.has_table:
                    for r_idx, row in enumerate(shape.table.rows):
                        for c_idx, cell in enumerate(row.cells):
                            cell_txt = cell.text.strip()
                            if cell_txt:
                                loc = {
                                    "source_type": "PPTX",
                                    "relative_path": sanitized_rel_path,
                                    "slide": s_idx,
                                    "table_cell": f"row[{r_idx}].col[{c_idx}]",
                                }
                                findings.extend(self.engine.detect(cell_txt, base_location=loc))

            # Slide Notes inspection
            try:
                if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
                    for p_idx, p in enumerate(slide.notes_slide.notes_text_frame.paragraphs):
                        txt = p.text.strip()
                        if txt:
                            loc = {
                                "source_type": "PPTX",
                                "relative_path": sanitized_rel_path,
                                "slide": s_idx,
                                "element": f"notes.p[{p_idx}]",
                            }
                            findings.extend(self.engine.detect(txt, base_location=loc))
            except Exception:
                pass

        return HandlerResult(
            resource_id=res_id,
            relative_path=rel_path,
            storage_type="LOCAL_PATH",
            native_type="PPTX",
            size_bytes=size,
            capability_vector=vector,
            findings=findings,
            native_id={"path": sanitized_rel_path, "slides": len(prs.slides)},
        )

    # --- PDF Handler (Selectable Text & Scanned Image OCR) ---
    def _scan_pdf(self, path: Path, rel_path: str, res_id: str, size: int, vector: CapabilityVector) -> HandlerResult:
        import pypdf
        import pypdfium2 as pdfium
        import pytesseract

        findings: list[PiiDetectionResult] = []
        sanitized_rel_path = sanitize_location(rel_path)

        try:
            reader = pypdf.PdfReader(path)
            num_pages = len(reader.pages)
        except Exception as e:
            vector.TEXT_EXTRACTION = "FAILED"
            return HandlerResult(
                resource_id=res_id,
                relative_path=rel_path,
                storage_type="LOCAL_PATH",
                native_type="PDF",
                size_bytes=size,
                capability_vector=vector,
                failure_code="CORRUPT_UNREADABLE",
                failure_reason=f"Failed to read PDF: {str(e)}",
                native_id={"path": sanitized_rel_path},
            )

        exclusions: list[dict[str, Any]] = []
        pdf_doc = None
        pages_to_scan = min(num_pages, self.max_pages)
        ocr_ready = self.ocr_allowed and os.path.exists(self.tesseract_cmd)
        ocr_pages = 0
        unread: list[tuple[int, str]] = []  # (page, reason): pages that needed OCR but gave no usable text

        def run_detection(text: str, p_idx: int, method: str) -> None:
            loc = {"source_type": "PDF", "relative_path": sanitized_rel_path, "page": p_idx, "extraction_method": method}
            fnds, excl = detect_text(self.engine, text, loc, self.exclusion_policy, self.ner_cfg)
            findings.extend(fnds)
            exclusions.extend({**e, "page": p_idx} for e in excl)

        try:
            for p_idx in range(1, pages_to_scan + 1):
                stripped_text = (reader.pages[p_idx - 1].extract_text() or "").strip()
                if len(stripped_text) > 30:
                    run_detection(stripped_text, p_idx, "NATIVE_TEXT")
                    continue

                if not ocr_ready:
                    unread.append((p_idx, "OCR disabled" if not self.ocr_allowed else "Tesseract not found"))
                    continue
                try:
                    if pdf_doc is None:
                        pdf_doc = pdfium.PdfDocument(path)
                    pil_img = pdf_doc[p_idx - 1].render(scale=2).to_pil()
                    lo, hi = pil_img.convert("L").getextrema()
                    if hi - lo < 8 and not stripped_text:  # genuinely blank page: nothing to read
                        continue
                    pytesseract.pytesseract.tesseract_cmd = self.tesseract_cmd
                    ocr_text = pytesseract.image_to_string(pil_img, lang=self.ocr_languages).strip()
                    del pil_img
                except Exception as exc:
                    unread.append((p_idx, f"OCR failed ({type(exc).__name__})"))
                    continue

                ocr_pages += 1
                if _alnum(ocr_text) >= self.min_ocr_chars:
                    run_detection(ocr_text, p_idx, "OCR")
                elif stripped_text:  # short page (e.g. just a page number): native text is all there is
                    run_detection(stripped_text, p_idx, "NATIVE_TEXT")
                else:
                    unread.append((p_idx, "no usable OCR text"))
                del ocr_text
        finally:
            if pdf_doc is not None:
                pdf_doc.close()

        # Coverage: an unreadable scanned page must never let the PDF come back clean.
        uninspected = [f"page {p}" for p, _ in unread]
        reasons = [f"page {p}: {r}" for p, r in unread]
        failure_code = None
        if unread:
            vector.OCR = "FAILED" if len(unread) == pages_to_scan else "PARTIALLY_SCANNED"
            failure_code = "OCR_PAGES_UNREAD"
        elif ocr_pages:
            vector.OCR = "FULLY_SCANNED"
        if num_pages > pages_to_scan:
            vector.TEXT_EXTRACTION = "PARTIALLY_SCANNED"
            uninspected.append(f"pages {pages_to_scan + 1}-{num_pages}")
            reasons.append(f"page cap {self.max_pages} reached")
            failure_code = failure_code or "PARSER_LIMIT_EXCEEDED"

        return HandlerResult(
            resource_id=res_id,
            relative_path=rel_path,
            storage_type="LOCAL_PATH",
            native_type="PDF",
            size_bytes=size,
            capability_vector=vector,
            findings=findings,
            exclusions=exclusions,
            inspected_count=pages_to_scan - len(unread),
            estimated_total=num_pages,
            failure_code=failure_code,
            failure_reason="; ".join(reasons) or None,
            uninspected_ranges=uninspected,
            native_id={"path": sanitized_rel_path, "pages": num_pages},
        )

    # --- CSV / TSV Handler ---
    def _scan_delimited(self, path: Path, rel_path: str, res_id: str, size: int, vector: CapabilityVector, is_tsv: bool) -> HandlerResult:
        findings: list[PiiDetectionResult] = []
        delimiter = "\t" if is_tsv else ","
        sanitized_rel_path = sanitize_location(rel_path)

        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            reader = csv.reader(f, delimiter=delimiter)
            try:
                headers = [h.strip() for h in next(reader)]
            except StopIteration:
                headers = []

            for r_idx, row in enumerate(reader, start=2):
                for c_idx, val in enumerate(row):
                    val_str = val.strip()
                    if val_str:
                        header = headers[c_idx] if c_idx < len(headers) else None
                        loc = {
                            "source_type": "DELIMITED",
                            "relative_path": sanitized_rel_path,
                            "row": r_idx,
                            "col": c_idx + 1,
                            "field_name": header,
                        }
                        findings.extend(self.engine.detect(val_str, base_location=loc, field_context=header))

        return HandlerResult(
            resource_id=res_id,
            relative_path=rel_path,
            storage_type="LOCAL_PATH",
            native_type="TSV" if is_tsv else "CSV",
            size_bytes=size,
            capability_vector=vector,
            findings=findings,
            native_id={"path": sanitized_rel_path, "format": "TSV" if is_tsv else "CSV"},
        )

    # --- TXT Handler ---
    def _scan_txt(self, path: Path, rel_path: str, res_id: str, size: int, vector: CapabilityVector) -> HandlerResult:
        findings: list[PiiDetectionResult] = []
        sanitized_rel_path = sanitize_location(rel_path)

        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            lines = f.readlines()

        for l_idx, line in enumerate(lines, start=1):
            txt = line.strip()
            if txt:
                loc = {
                    "source_type": "TEXT",
                    "relative_path": sanitized_rel_path,
                    "line": l_idx,
                }
                findings.extend(self.engine.detect(txt, base_location=loc))

        return HandlerResult(
            resource_id=res_id,
            relative_path=rel_path,
            storage_type="LOCAL_PATH",
            native_type="TEXT",
            size_bytes=size,
            capability_vector=vector,
            findings=findings,
            native_id={"path": sanitized_rel_path, "lines": len(lines)},
        )
