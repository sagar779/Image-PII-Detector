"""Method 1 — Image Scanner (OCR Pipeline).
Inspects PNG, JPG, JPEG, TIFF, BMP, WebP images using Pillow and Tesseract OCR.
Extracts transient text and bounding coordinates, executes detection, and discards text.
Enforces pixel and size limits, path sanitization, and clean process security.
"""

from __future__ import annotations

import base64
import io
import json
import os
import shutil
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import pytesseract
from PIL import Image, ImageOps

from c2.detection.email_zones import detect_with_exclusions
from c2.detection.engine import DetectionEngine, PiiDetectionResult
from c2.detection.ner import person_names
from c2.evidence.coverage_tracker import CapabilityVector
from c2.evidence.sanitizer import sanitize_location
from c2.handlers.base import BaseScanner, HandlerResult

_SUPPORTED_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".tiff", ".tif", ".bmp", ".webp"}
_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
_VLM_PROMPT = (
    "Transcribe all text visible in this image exactly as written, line by line. "
    "Output only the text. If there is no text, output nothing."
)


def _alnum(text: str) -> int:
    return sum(c.isalnum() for c in text)


def ocr_confidence(ocr_data: dict[str, list]) -> tuple[int, float]:
    """(words with conf >= 80, mean conf) over Tesseract words of 3+ alnum chars."""
    confs = [float(c) for w, c in zip(ocr_data["text"], ocr_data["conf"])
             if _alnum(str(w)) >= 3 and float(c) >= 0]
    return sum(c >= 80 for c in confs), (sum(confs) / len(confs) if confs else 0.0)


def vlm_transcribe(img: Image.Image, cfg: dict[str, Any]) -> str:
    """Fallback OCR via a local Ollama vision model. Returns raw text (caller discards it).
    The model only transcribes; PII decisions stay with the regex/checksum engine."""
    url = cfg.get("ollama_url", "http://127.0.0.1:11434")
    if urlparse(url).hostname not in _LOCAL_HOSTS:
        raise ValueError("vlm.ollama_url must be localhost; images may not leave this machine")
    small = img.convert("RGB")
    side = cfg.get("max_side_px", 1024)
    small.thumbnail((side, side))  # fewer vision tokens -> much faster on CPU
    buf = io.BytesIO()
    small.save(buf, format="JPEG", quality=90)
    body = {
        "model": cfg.get("model", "qwen3-vl:2b-instruct"),
        "messages": [{"role": "user", "content": _VLM_PROMPT,
                      "images": [base64.b64encode(buf.getvalue()).decode()]}],
        "stream": False,
        "think": False,
        "keep_alive": cfg.get("keep_alive", "5m"),
        # num_predict caps runaway repetition loops (seen: 15 min generations on photo IDs)
        "options": {"temperature": 0, "num_ctx": cfg.get("num_ctx", 4096),
                    "num_predict": cfg.get("num_predict", 768)},
    }
    req = urllib.request.Request(url.rstrip("/") + "/api/chat", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # never route via a proxy
    with opener.open(req, timeout=cfg.get("timeout_s", 180)) as resp:
        return json.loads(resp.read())["message"]["content"]


def detect_text(engine: DetectionEngine, text: str, base_loc: dict[str, Any],
                exclusion_policy: dict[str, Any], ner_cfg: dict[str, Any]
                ) -> tuple[list[PiiDetectionResult], list[dict[str, Any]]]:
    """Shared image/PDF detection: regex engine with email-zone exclusions, plus GLiNER names."""
    findings, exclusions = detect_with_exclusions(engine, text, base_loc, exclusion_policy)
    # NER for unlabelled names (names are never excluded, so scan the whole text)
    # ponytail: GLiNER truncates long inputs (~384 tokens); chunk the text if dense PDF pages miss names.
    if ner_cfg.get("enabled"):
        n_names, score = person_names(text, ner_cfg)
        if n_names:
            existing = next((f for f in findings if f.subtype == "PERSON_NAME"), None)
            if existing:
                existing.match_count = max(existing.match_count, n_names)
                existing.confidence = max(existing.confidence, score)
                existing.detection_methods.append("NER")
            else:
                findings.append(PiiDetectionResult(
                    category="IDENTITY_PERSONAL_DETAILS",
                    subtype="PERSON_NAME",
                    confidence=round(score, 2),
                    rule_ids=["PII.NAME.NER.001"],
                    detection_methods=["NER"],
                    match_count=n_names,
                    location=dict(base_loc),
                ))
    return findings, exclusions


def resolve_tesseract_cmd(settings: dict[str, Any]) -> str:
    if os.environ.get("C2_TESSERACT_CMD"):
        return os.environ["C2_TESSERACT_CMD"]
    cfg_cmd = settings.get("ocr", {}).get("tesseract_cmd")
    if cfg_cmd and os.path.exists(cfg_cmd):
        return cfg_cmd
    which_cmd = shutil.which("tesseract")
    if which_cmd:
        return which_cmd
    return cfg_cmd or r"C:\Program Files\Tesseract-OCR\tesseract.exe"


class ImageScanner(BaseScanner):
    def __init__(self, settings: dict[str, Any], detection_engine: DetectionEngine):
        super().__init__(settings, detection_engine)
        ocr_cfg = settings.get("ocr", {})
        self.tesseract_cmd = resolve_tesseract_cmd(settings)
        if os.path.exists(self.tesseract_cmd):
            pytesseract.pytesseract.tesseract_cmd = self.tesseract_cmd
        self.languages = "+".join(ocr_cfg.get("languages", ["eng"]))
        self.max_image_mb = ocr_cfg.get("max_image_mb", 10)
        self.max_pixels = ocr_cfg.get("max_pixels", 25_000_000)
        self.ocr_allowed = ocr_cfg.get("allowed", True)
        # Below either bar the OCR read is untrustworthy (phone photos of cards): never report it clean.
        self.min_confident_words = ocr_cfg.get("min_confident_words", 5)
        self.min_mean_conf = ocr_cfg.get("min_mean_conf", 70)
        self.vlm_cfg = settings.get("vlm", {})
        self.exclusion_policy = settings.get("email_exclusions", {})
        self.ner_cfg = settings.get("ner", {})

    def can_handle(self, file_path: Path, mime_or_sniff: str) -> bool:
        ext = file_path.suffix.lower()
        if ext in _SUPPORTED_IMAGE_EXTS:
            return True
        if mime_or_sniff in ("png", "jpeg", "tiff", "bmp", "webp"):
            return True
        return False

    def scan(self, file_path: Path, relative_path: str, resource_id: str) -> HandlerResult:
        size_bytes = file_path.stat().st_size if file_path.exists() else 0
        vector = CapabilityVector(
            RESOURCE_ENUMERATION="FULLY_SCANNED",
            METADATA_ANALYSIS="FULLY_SCANNED",
            CONTENT_ACCESS="FULLY_SCANNED",
            TEXT_EXTRACTION="NOT_APPLICABLE",
            OCR="NOT_APPLICABLE",
            PII_DETECTION="NOT_APPLICABLE",
        )

        sanitized_rel_path = sanitize_location(relative_path)

        # 1. Size limits check
        if size_bytes > (self.max_image_mb * 1024 * 1024):
            vector.OCR = "OCR_LIMIT_EXCEEDED"
            return HandlerResult(
                resource_id=resource_id,
                relative_path=relative_path,
                storage_type="LOCAL_PATH",
                native_type="IMAGE",
                size_bytes=size_bytes,
                capability_vector=vector,
                failure_code="OCR_LIMIT_EXCEEDED",
                failure_reason=f"Image size {size_bytes} exceeds limit of {self.max_image_mb}MB",
                native_id={"path": sanitized_rel_path},
            )

        if not self.ocr_allowed:
            vector.OCR = "NOT_APPLICABLE"
            return HandlerResult(
                resource_id=resource_id,
                relative_path=relative_path,
                storage_type="LOCAL_PATH",
                native_type="IMAGE",
                size_bytes=size_bytes,
                capability_vector=vector,
                failure_code="OCR_DISABLED",
                failure_reason="OCR is disabled by policy",
                native_id={"path": sanitized_rel_path},
            )

        # 2. Open image and validate pixels
        try:
            with Image.open(file_path) as img:
                width, height = img.size
                if width * height > self.max_pixels:
                    vector.OCR = "OCR_LIMIT_EXCEEDED"
                    return HandlerResult(
                        resource_id=resource_id,
                        relative_path=relative_path,
                        storage_type="LOCAL_PATH",
                        native_type="IMAGE",
                        size_bytes=size_bytes,
                        capability_vector=vector,
                        failure_code="OCR_LIMIT_EXCEEDED",
                        failure_reason=f"Pixel count {width * height} exceeds limit {self.max_pixels}",
                        native_id={"path": sanitized_rel_path},
                    )

                # Preprocessing: orientation correction & convert to RGB
                img = ImageOps.exif_transpose(img)
                if img.mode not in ("RGB", "L"):
                    img = img.convert("RGB")

                # 3. Tesseract OCR execution
                try:
                    ocr_data = pytesseract.image_to_data(
                        img,
                        lang=self.languages,
                        output_type=pytesseract.Output.DICT,
                    )
                    ocr_text = pytesseract.image_to_string(img, lang=self.languages)
                except Exception as ocr_err:
                    vector.OCR = "OCR_FAILED"
                    return HandlerResult(
                        resource_id=resource_id,
                        relative_path=relative_path,
                        storage_type="LOCAL_PATH",
                        native_type="IMAGE",
                        size_bytes=size_bytes,
                        capability_vector=vector,
                        failure_code="OCR_FAILED",
                        failure_reason=f"Tesseract OCR failure: {str(ocr_err)}",
                        native_id={"path": sanitized_rel_path},
                    )

                # 3b. VLM fallback when Tesseract found (almost) nothing or read it with low confidence
                ocr_engine, vlm_error = "TESSERACT", None
                good_words, mean_conf = ocr_confidence(ocr_data)
                weak_read = good_words < self.min_confident_words or mean_conf < self.min_mean_conf
                if self.vlm_cfg.get("enabled") and (weak_read or _alnum(ocr_text) < self.vlm_cfg.get("min_ocr_chars", 10)):
                    try:
                        vlm_text = vlm_transcribe(img, self.vlm_cfg)
                        if _alnum(vlm_text) >= self.vlm_cfg.get("min_ocr_chars", 10):
                            ocr_text, ocr_engine = vlm_text, "VLM_OCR"
                        del vlm_text
                    except Exception as vlm_err:
                        vlm_error = f"VLM fallback failed: {vlm_err}"

        except Exception as img_err:
            vector.CONTENT_ACCESS = "FAILED"
            vector.OCR = "FAILED"
            return HandlerResult(
                resource_id=resource_id,
                relative_path=relative_path,
                storage_type="LOCAL_PATH",
                native_type="IMAGE",
                size_bytes=size_bytes,
                capability_vector=vector,
                failure_code="CORRUPT_UNREADABLE",
                failure_reason=f"Failed to open image: {str(img_err)}",
                native_id={"path": sanitized_rel_path},
            )

        # 4. Check extracted text quality
        stripped_text = ocr_text.strip()
        if not stripped_text:
            vector.OCR = "OCR_NO_USABLE_TEXT"
            vector.PII_DETECTION = "NOT_APPLICABLE"
            return HandlerResult(
                resource_id=resource_id,
                relative_path=relative_path,
                storage_type="LOCAL_PATH",
                native_type="IMAGE",
                size_bytes=size_bytes,
                capability_vector=vector,
                findings=[],
                failure_code="OCR_NO_USABLE_TEXT",
                failure_reason="No readable or usable text extracted via OCR"
                + (f" ({vlm_error})" if vlm_error else ""),
                metadata={"width": width, "height": height, "ocr_status": "NO_USABLE_TEXT", "ocr_engine": ocr_engine},
                native_id={"path": sanitized_rel_path, "dimensions": f"{width}x{height}"},
            )

        # 5. Run common PII Detection against extracted text (even a weak read may yield real findings)
        vector.OCR = "FULLY_SCANNED"
        vector.PII_DETECTION = "FULLY_SCANNED"
        failure_code = failure_reason = None
        if ocr_engine == "TESSERACT" and weak_read:  # no VLM, or VLM failed: don't claim a clean read
            vector.OCR = "PARTIALLY_SCANNED"
            failure_code = "OCR_LOW_CONFIDENCE"
            failure_reason = (f"Low OCR confidence ({good_words} confident words, mean {mean_conf:.0f}); "
                              "text may be missed" + (f" ({vlm_error})" if vlm_error else ""))

        base_loc = {
            "source_type": "IMAGE",
            "relative_path": sanitized_rel_path,
            "dimensions": f"{width}x{height}",
            "coordinates": "image_content",
            "extraction_method": ocr_engine,
        }
        findings, exclusions = detect_text(self.engine, stripped_text, base_loc, self.exclusion_policy, self.ner_cfg)

        # 6. Discard transient extracted text
        del ocr_text
        del ocr_data

        return HandlerResult(
            resource_id=resource_id,
            relative_path=relative_path,
            storage_type="LOCAL_PATH",
            native_type="IMAGE",
            size_bytes=size_bytes,
            capability_vector=vector,
            findings=findings,
            exclusions=exclusions,
            inspected_count=1,
            estimated_total=1,
            failure_code=failure_code,
            failure_reason=failure_reason,
            native_id={"path": sanitized_rel_path, "dimensions": f"{width}x{height}"},
            metadata={"width": width, "height": height, "ocr_engine": ocr_engine,
                      "ocr_confident_words": good_words, "ocr_mean_conf": round(mean_conf, 1)},
        )
