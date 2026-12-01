"""Full End-to-End Folder Scan Pipeline Integration Test."""

import json
from pathlib import Path
from c2.controller.coordinator import ExecutionController


def test_full_folder_scan(tmp_path: Path, settings: dict, approved_targets: list[dict], corpus_root: Path):
    output_dir = tmp_path / "out"
    controller = ExecutionController(
        settings=settings,
        approved_targets=approved_targets,
        output_dir=output_dir,
        job_id="JOB-E2E-TEST",
    )

    result = controller.run_folder_scan(corpus_root)

    # 1. Verify counts
    counts = result["counts"]
    assert counts["resources"] >= 19, f"Expected at least 19 discovered files, got {counts['resources']}"
    assert counts["findings"] > 0, "Expected positive PII findings"
    assert counts["failures"] >= 2, "Expected at least corrupt_document.docx and unsupported_binary.bin failures"

    # 2. Only the clean reports are written (no machine/ records, manifest or handoffs)
    for art_path in (output_dir / "summary.json", output_dir / "pdm_report.xlsx"):
        assert art_path.exists() and art_path.stat().st_size > 0, f"Missing/empty: {art_path.name}"
    assert not (output_dir / "machine").exists()
    assert not list(output_dir.rglob("*.jsonl"))

    # 3. Summary + one clean report per file, consistent with each other
    summary = json.loads((output_dir / "summary.json").read_text(encoding="utf-8"))
    assert summary == result["summary"]
    assert summary["status"] == "PII_DETECTED"
    assert summary["totals"]["files_scanned"] == counts["resources"]
    reports = []
    for entry in summary["files"]:
        report = json.loads((output_dir / entry["report"]).read_text(encoding="utf-8"))
        assert report["status"] == entry["status"]
        reports.append(report)

    # 4. Unsupported / corrupt files are reported, never silently claimed as "no PII"
    assert any(r["status"] in ("NOT_SUPPORTED", "SCAN_FAILED") for r in reports)

    # 5. No raw PII fields in the per-file reports
    for r in reports:
        for p in r["pii_found"]:
            assert set(p) - {"pages"} == {"type", "category", "count", "confidence", "detected_by"}
