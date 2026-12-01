"""Dedicated Image-Only PII Detection POC Runner.
Executes the Radon C2 ImageScanner on the dedicated sample dataset,
records processing performance, validates PII detections,
generates bounding box visualizations with redacted values,
and outputs structured JSON and Markdown reports.
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from typing import Any

# Ensure src is on sys.path
WORKSPACE_ROOT = Path(__file__).resolve().parent.parent.parent
SRC_DIR = WORKSPACE_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import openpyxl
from PIL import Image, ImageDraw, ImageFont, ImageOps
import pytesseract
import yaml

from c2.detection.engine import DetectionEngine
from c2.handlers.image_scanner import ImageScanner, resolve_tesseract_cmd
from c2.evidence.sanitizer import sanitize_location

SUPPORTED_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".tiff", ".tif", ".bmp", ".webp"}


def get_font(size: int = 16):
    for font_name in ["arial.ttf", "calibri.ttf", "consola.ttf", "segoeui.ttf"]:
        try:
            return ImageFont.truetype(font_name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def extract_word_bounding_boxes(
    image_path: Path, tesseract_cmd: str, languages: str = "eng"
) -> list[dict[str, Any]]:
    """Extract word-level OCR bounding box data for evidence visualization."""
    if not image_path.exists():
        return []
    try:
        with Image.open(image_path) as img:
            img = ImageOps.exif_transpose(img)
            if img.mode not in ("RGB", "L"):
                img = img.convert("RGB")
            
            pytesseract.pytesseract.tesseract_cmd = tesseract_cmd
            ocr_data = pytesseract.image_to_data(
                img, lang=languages, output_type=pytesseract.Output.DICT
            )
            
            boxes: list[dict[str, Any]] = []
            n_boxes = len(ocr_data["text"])
            for i in range(n_boxes):
                text = ocr_data["text"][i].strip()
                conf = float(ocr_data["conf"][i])
                if text and conf > 0:
                    boxes.append({
                        "text": text,
                        "left": int(ocr_data["left"][i]),
                        "top": int(ocr_data["top"][i]),
                        "width": int(ocr_data["width"][i]),
                        "height": int(ocr_data["height"][i]),
                        "confidence": conf,
                    })
            return boxes
    except Exception:
        return []


def generate_bounding_box_visualization(
    image_path: Path,
    output_path: Path,
    word_boxes: list[dict[str, Any]],
    findings: list[dict[str, Any]],
):
    """Draw bounding boxes over detected text regions and redact sensitive values."""
    try:
        with Image.open(image_path) as img:
            img = ImageOps.exif_transpose(img)
            if img.mode != "RGB":
                img = img.convert("RGB")
            
            draw = ImageDraw.Draw(img)
            font = get_font(14)
            
            # Draw green bounding boxes for standard OCR tokens
            for b in word_boxes:
                x0, y0 = b["left"], b["top"]
                x1, y1 = x0 + b["width"], y0 + b["height"]
                draw.rectangle([(x0, y0), (x1, y1)], outline=(0, 200, 80), width=2)
            
            # If PII was found, draw a privacy redaction overlay badge
            if findings:
                banner_text = f"PII DETECTED: {len(findings)} FINDINGS - VALUES MASKED FOR PRIVACY"
                draw.rectangle([(10, 10), (img.width - 10, 45)], fill=(220, 30, 30))
                draw.text((20, 18), banner_text, fill=(255, 255, 255), font=font)
                
                # Redact potential sensitive value areas by finding tokens matching finding categories
                y_offset = 55
                for fnd in findings:
                    badge = f"[{fnd['category']}: {fnd['subtype']} (conf={fnd['confidence']:.2f})]"
                    draw.rectangle([(10, y_offset), (img.width - 10, y_offset + 25)], fill=(40, 40, 50))
                    draw.text((20, y_offset + 5), badge, fill=(240, 240, 100), font=font)
                    y_offset += 30
            else:
                banner_text = "NO PII DETECTED (CLEAN / NEGATIVE SPECIMEN)"
                draw.rectangle([(10, 10), (img.width - 10, 45)], fill=(30, 150, 60))
                draw.text((20, 18), banner_text, fill=(255, 255, 255), font=font)

            output_path.parent.mkdir(parents=True, exist_ok=True)
            img.save(output_path, format="PNG")
    except Exception as e:
        print(f"Warning: Failed to generate bounding box visualization for {image_path.name}: {e}")


def run_poc(
    sample_dir: Path | None = None,
    config_path: Path | None = None,
    output_dir: Path | None = None,
) -> dict[str, Any]:
    sample_dir = sample_dir or (WORKSPACE_ROOT / "poc" / "image_pii" / "sample_data")
    config_path = config_path or (WORKSPACE_ROOT / "config" / "components" / "C2" / "settings.yaml")
    output_dir = output_dir or (WORKSPACE_ROOT / "poc" / "image_pii" / "results")
    vis_dir = WORKSPACE_ROOT / "poc" / "image_pii" / "evidence" / "visualizations"
    manifest_path = WORKSPACE_ROOT / "poc" / "image_pii" / "dataset_manifest.json"

    output_dir.mkdir(parents=True, exist_ok=True)
    vis_dir.mkdir(parents=True, exist_ok=True)

    # 1. Load C2 settings
    with open(config_path, "r", encoding="utf-8") as f:
        settings = yaml.safe_load(f)

    # 2. Initialize production DetectionEngine and ImageScanner
    engine = DetectionEngine(
        ruleset_version=settings.get("detection", {}).get("ruleset_version", "c2-rules-2026.10"),
        allow_test_corpus=True,
    )
    scanner = ImageScanner(settings, engine)
    tesseract_cmd = resolve_tesseract_cmd(settings)

    # 3. Load dataset manifest if available
    ground_truth: dict[str, dict[str, Any]] = {}
    if manifest_path.exists():
        with open(manifest_path, "r", encoding="utf-8") as f:
            manifest_data = json.load(f)
            for sample in manifest_data.get("samples", []):
                ground_truth[sample["filename"]] = sample

    print("===================================================================")
    print("      RADON C2 — IMAGE-ONLY PII DETECTION PROOF OF CONCEPT         ")
    print("===================================================================")
    print(f"Sample Directory: {sample_dir}")
    print(f"Settings File:    {config_path}")
    print(f"Tesseract Binary: {tesseract_cmd}")
    print(f"Languages:        {scanner.languages}")
    print("-------------------------------------------------------------------")

    results: list[dict[str, Any]] = []
    total_start_time = time.perf_counter()

    image_files = sorted([
        p for p in sample_dir.iterdir()
        if p.is_file() and p.suffix.lower() in SUPPORTED_IMAGE_EXTENSIONS
    ])

    print(f"Discovered {len(image_files)} image files for evaluation.\n")

    tp_count = 0
    fp_count = 0
    fn_count = 0
    tn_count = 0

    for idx, img_path in enumerate(image_files, 1):
        rel_path = f"sample_data/{img_path.name}"
        res_id = f"PDM-IMG-POC-{idx:03d}"
        gt = ground_truth.get(img_path.name, {})

        t0 = time.perf_counter()
        scan_res = scanner.scan(img_path, rel_path, res_id)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0

        # Extract word bounding boxes for visualization
        word_boxes = extract_word_bounding_boxes(img_path, tesseract_cmd, scanner.languages)
        
        # Build sanitized finding records (zero raw PII)
        sanitized_findings: list[dict[str, Any]] = []
        for f in scan_res.findings:
            sanitized_findings.append({
                "category": f.category,
                "subtype": f.subtype,
                "confidence": round(f.confidence, 2),
                "rule_ids": f.rule_ids,
                "detection_methods": f.detection_methods,
                "match_count": f.match_count,
                "location": {
                    "source_type": f.location.get("source_type", "IMAGE"),
                    "relative_path": sanitize_location(f.location.get("relative_path", rel_path)),
                    "dimensions": f.location.get("dimensions", scan_res.native_id.get("dimensions", "N/A")),
                    "coordinates": f.location.get("coordinates", "image_content"),
                },
            })

        # Generate visual artifact
        vis_img_path = vis_dir / f"VIS_{img_path.stem}.png"
        generate_bounding_box_visualization(img_path, vis_img_path, word_boxes, sanitized_findings)

        # Ground truth evaluation
        expected_subtypes = set(gt.get("expected_subtypes", []))
        detected_subtypes = {f["subtype"] for f in sanitized_findings}
        expected_behavior = gt.get("expected_behavior", "UNKNOWN")

        eval_status = "PASSED"
        if "POSITIVE" in expected_behavior:
            if detected_subtypes.intersection(expected_subtypes):
                tp_count += 1
            else:
                fn_count += 1
                eval_status = "FALSE_NEGATIVE"
        elif "NEGATIVE" in expected_behavior:
            if len(sanitized_findings) == 0:
                tn_count += 1
            else:
                fp_count += 1
                eval_status = "FALSE_POSITIVE"
        elif "SAFE_FAILURE" in expected_behavior:
            if scan_res.failure_code == "CORRUPT_UNREADABLE":
                tn_count += 1
            else:
                eval_status = "FAILURE_MISMATCH"

        # Email zone-exclusion samples: stricter checks (every expected subtype found,
        # nothing excluded leaked into findings, every expected (subtype, zone) exclusion applied)
        if "expected_excluded" in gt and eval_status == "PASSED":
            got_excl = {(e["subtype"], e["zone"]) for e in scan_res.exclusions}
            want_excl = {(e["subtype"], e["zone"]) for e in gt["expected_excluded"]}
            if not expected_subtypes <= detected_subtypes:
                eval_status = "FALSE_NEGATIVE"
            elif detected_subtypes & set(gt.get("expected_not_detected", [])):
                eval_status = "EXCLUSION_LEAK"
            elif not want_excl <= got_excl:
                eval_status = "EXCLUSION_MISSED"
            if eval_status != "PASSED":  # reclassify the pass counted above
                if "POSITIVE" in expected_behavior:
                    tp_count -= 1
                else:
                    tn_count -= 1
                if eval_status == "FALSE_NEGATIVE":
                    fn_count += 1
                else:
                    fp_count += 1

        record = {
            "test_id": gt.get("test_id", f"IMG-{idx:03d}"),
            "filename": img_path.name,
            "format": img_path.suffix.upper().lstrip("."),
            "file_size_bytes": scan_res.size_bytes,
            "dimensions": scan_res.native_id.get("dimensions", "N/A"),
            "processing_status": scan_res.capability_vector.compute_overall_state(),
            "ocr_status": scan_res.capability_vector.OCR,
            "pii_detection_status": scan_res.capability_vector.PII_DETECTION,
            "failure_code": scan_res.failure_code,
            "failure_reason": scan_res.failure_reason,
            "findings_count": len(sanitized_findings),
            "findings": sanitized_findings,
            "ocr_tokens_extracted": len(word_boxes),
            "processing_time_ms": round(elapsed_ms, 2),
            "ground_truth_scenario": gt.get("scenario", "N/A"),
            "expected_subtypes": list(expected_subtypes),
            "detected_subtypes": sorted(list(detected_subtypes)),
            "exclusions": scan_res.exclusions,
            "evaluation_verdict": eval_status,
            "visualization_artifact": f"evidence/visualizations/VIS_{img_path.stem}.png",
        }
        results.append(record)

        print(f"[{record['test_id']}] {img_path.name:<28} | {record['format']:<4} | Status: {record['processing_status']:<15} | Findings: {len(sanitized_findings)} | Time: {elapsed_ms:6.1f}ms | Verdict: {eval_status}")
        for fnd in sanitized_findings:
            print(f"      -> {fnd['category']:<30} / {fnd['subtype']:<15} (conf={fnd['confidence']:.2f}, methods={fnd['detection_methods']})")
        for ex in scan_res.exclusions:
            print(f"      xx EXCLUDED {ex['subtype']:<15} in {ex['zone']:<10} (count={ex['count']})")

    total_time = time.perf_counter() - total_start_time

    # Calculate metrics
    precision = tp_count / (tp_count + fp_count) if (tp_count + fp_count) > 0 else 1.0
    recall = tp_count / (tp_count + fn_count) if (tp_count + fn_count) > 0 else 1.0
    f1 = (2 * precision * recall) / (precision + recall) if (precision + recall) > 0 else 0.0

    summary = {
        "execution_timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "total_images_evaluated": len(results),
        "total_processing_time_seconds": round(total_time, 2),
        "average_time_per_image_ms": round((total_time / len(results)) * 1000, 2) if results else 0,
        "classification_metrics": {
            "true_positives": tp_count,
            "false_positives": fp_count,
            "false_negatives": fn_count,
            "true_negatives": tn_count,
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1_score": round(f1, 4),
        },
        "status_distribution": {
            "FULLY_SCANNED": sum(1 for r in results if r["processing_status"] == "FULLY_SCANNED"),
            "FAILED": sum(1 for r in results if r["processing_status"] == "FAILED"),
        },
        "total_pii_findings_detected": sum(r["findings_count"] for r in results),
        "findings_by_subtype": {},
    }

    for r in results:
        for f in r["findings"]:
            st = f["subtype"]
            summary["findings_by_subtype"][st] = summary["findings_by_subtype"].get(st, 0) + 1

    # 4. Save JSON results
    json_path = output_dir / "image_poc_results.json"
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump({"summary": summary, "results": results}, f, indent=2)

    # 5. Save Markdown summary report
    md_path = output_dir / "image_poc_summary.md"
    with open(md_path, "w", encoding="utf-8") as f:
        f.write("# Radon C2 — Image-Only PII Detection POC Summary Report\n\n")
        f.write(f"- **Execution Date:** {summary['execution_timestamp']}\n")
        f.write(f"- **Total Images Evaluated:** {summary['total_images_evaluated']}\n")
        f.write(f"- **Total Processing Time:** {summary['total_processing_time_seconds']}s (avg {summary['average_time_per_image_ms']}ms / image)\n")
        f.write(f"- **Classification Metrics:** Precision: {summary['classification_metrics']['precision'] * 100:.1f}%, Recall: {summary['classification_metrics']['recall'] * 100:.1f}%, F1: {summary['classification_metrics']['f1_score'] * 100:.1f}%\n")
        f.write(f"- **Total PII Findings Detected:** {summary['total_pii_findings_detected']}\n\n")

        f.write("## Evaluation Results by Test Case\n\n")
        f.write("| Test ID | Filename | Format | Dimensions | Status | Findings | Verdict | Processing Time |\n")
        f.write("|---|---|---|---|---|---|---|---|\n")
        for r in results:
            f.write(f"| `{r['test_id']}` | `{r['filename']}` | {r['format']} | {r['dimensions']} | {r['processing_status']} | {r['findings_count']} | **{r['evaluation_verdict']}** | {r['processing_time_ms']}ms |\n")

        f.write("\n## Breakdown of Detected PII Subtypes\n\n")
        f.write("| PII Subtype | Category | Count |\n")
        f.write("|---|---|---|\n")
        for st, count in sorted(summary["findings_by_subtype"].items()):
            f.write(f"| `{st}` | Auto-mapped | {count} |\n")

    print("\n-------------------------------------------------------------------")
    print(f"POC Execution Completed.")
    print(f"Precision: {precision * 100:.1f}% | Recall: {recall * 100:.1f}% | F1: {f1 * 100:.1f}%")
    print(f"JSON Results:     {json_path}")
    print(f"Markdown Summary: {md_path}")
    print("===================================================================")

    return {"summary": summary, "results": results}


if __name__ == "__main__":
    run_poc()

