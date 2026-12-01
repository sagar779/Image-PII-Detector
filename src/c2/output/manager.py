"""Output Manager for C2.
Run folder layout:
  summary.json          run status + one line per file
  files/<file>.json     clean, self-contained result per scanned file
  pdm_report.xlsx       spreadsheet report (ART-001)
Enforces:
1. Formula conversion and injection defense in pdm_report.xlsx.
2. 'No PII' is only reported for fully scanned files (otherwise INCONCLUSIVE / SCAN_FAILED).
3. Universal sanitization across all reports.
4. Strict pre-publication verification by SanitizationGuard.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import openpyxl
from openpyxl.styles import Font, PatternFill

from c2.evidence.sanitizer import sanitize_location, sanitize_structure
from c2.output.guard import SanitizationGuard


def escape_excel_value(val: Any) -> Any:
    """Escape potential spreadsheet formula injection triggers."""
    if isinstance(val, str):
        if val.startswith(("=", "+", "@", "\t", "\r")):
            return "'" + val
        if val.startswith("-") and len(val) > 1 and val[1].isalpha():
            return "'" + val
    return val


def file_status(has_pii: bool, state: str) -> str:
    """Human-facing per-file verdict. 'No PII' is only claimed when the file was fully scanned."""
    if has_pii:
        return "PII_DETECTED"
    return {"FULLY_SCANNED": "NO_PII_DETECTED", "FAILED": "SCAN_FAILED", "UNSUPPORTED": "NOT_SUPPORTED"}.get(
        state, "INCONCLUSIVE"
    )


def run_status(statuses: list[str]) -> str:
    if "PII_DETECTED" in statuses:
        return "PII_DETECTED"
    if all(s == "NO_PII_DETECTED" for s in statuses):
        return "NO_PII_DETECTED"
    return "INCOMPLETE"  # nothing found, but some files could not be fully scanned


def _report_name(rel_path: str) -> str:
    return re.sub(r'[\\/:*?"<>|]', "_", rel_path.replace("/", "__")) + ".json"


def _merge_by_type(fnds: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One entry per PII type (a multi-page PDF yields one finding per page)."""
    merged: dict[str, dict[str, Any]] = {}
    for f in sorted(fnds, key=lambda x: x["subtype"]):
        m = merged.setdefault(f["subtype"], {"type": f["subtype"], "category": f["category"], "count": 0,
                                             "confidence": 0, "detected_by": [], "pages": []})
        m["count"] += f.get("match_count", 1)
        m["confidence"] = max(m["confidence"], f["confidence"])
        m["detected_by"] += [d for d in f["detection_methods"] if d not in m["detected_by"]]
        page = f.get("location", {}).get("page")
        if page is not None and page not in m["pages"]:
            m["pages"].append(page)
    for m in merged.values():
        if not m["pages"]:
            del m["pages"]
    return list(merged.values())


def _merge_exclusions(excl: list[dict[str, Any]]) -> list[dict[str, Any]]:
    merged: dict[tuple[str, str], int] = {}
    for e in excl:
        merged[(e["subtype"], e["zone"])] = merged.get((e["subtype"], e["zone"]), 0) + e["count"]
    return [{"type": t, "zone": z, "count": n} for (t, z), n in sorted(merged.items())]


def build_file_reports(
    resources: list[dict[str, Any]],
    findings: list[dict[str, Any]],
    coverage: list[dict[str, Any]],
    failures: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """One clean, self-contained record per scanned file (no IDs to cross-reference)."""
    cov_by_res = {c["resource_id"]: c for c in coverage}
    reports = []
    for r in resources:
        rid = r["resource_id"]
        cov = cov_by_res.get(rid, {})
        state = cov.get("state", "UNKNOWN")
        fnds = [f for f in findings if f["resource_id"] == rid]
        engines = sorted({f.get("location", {}).get("extraction_method") for f in fnds} - {None})
        status = file_status(bool(fnds), state)
        reason = cov.get("sanitized_reason") or cov.get("reason")
        reports.append({
            "file": r["location"],
            "status": status,
            "scan_state": state,
            "note": reason if status != "PII_DETECTED" and reason else None,
            "file_info": {
                "type": r.get("native_type"),
                "size_bytes": r.get("size_bytes"),
                **{k: v for k, v in (r.get("native_id") or {}).items() if k in ("dimensions", "pages")},
                "text_extraction": engines[0] if len(engines) == 1 else (engines or None),
            },
            "pii_found": _merge_by_type(fnds),
            "excluded_by_policy": _merge_exclusions(cov.get("exclusions", [])),
            "errors": [
                {"code": f["error_code"], "reason": f.get("sanitized_reason")}
                for f in failures if f.get("resource_id") == rid
            ],
            "report": f"files/{_report_name(r['location'])}",
        })
    return reports


class OutputManager:
    def __init__(
        self,
        output_dir: Path,
        job_id: str = "JOB-PDM-001",
        ruleset_version: str = "c2-rules-2026.10",
        seeded_test_values: set[str] | None = None,
    ):
        self.output_dir = output_dir
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.job_id = job_id
        self.ruleset_version = ruleset_version
        self.guard = SanitizationGuard(seeded_test_values=seeded_test_values)

    def build_outputs(
        self,
        resources: list[dict[str, Any]],
        findings: list[dict[str, Any]],
        evidence: list[dict[str, Any]],
        coverage: list[dict[str, Any]],
        failures: list[dict[str, Any]],
        targets: list[dict[str, Any]],
        write_xlsx: bool = True,
        run_info: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Write summary.json, files/*.json and pdm_report.xlsx to output_dir; returns the summary.
        evidence is accepted for API compatibility but not written."""
        artifacts_meta: list[dict[str, Any]] = []

        # Clean, human-readable reports: one summary per run + one self-contained JSON per file.
        file_reports = build_file_reports(resources, findings, coverage, failures)
        files_dir = self.output_dir / "files"
        files_dir.mkdir(exist_ok=True)
        for i, rep in enumerate(file_reports, 1):
            path = self.output_dir / rep["report"]
            body = {k: v for k, v in rep.items() if k != "report"}
            path.write_text(json.dumps(sanitize_structure(body), indent=2, ensure_ascii=False), encoding="utf-8")
            artifacts_meta.append({"artifact_id": f"RPT-{i:04d}", "name": rep["report"], "path": path})

        statuses = [r["status"] for r in file_reports]
        pii_totals: dict[str, int] = {}
        for f in findings:
            pii_totals[f["subtype"]] = pii_totals.get(f["subtype"], 0) + f.get("match_count", 1)
        summary = {
            **(run_info or {"run_id": self.job_id}),
            "completed_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "status": run_status(statuses),
            "totals": {
                "files_scanned": len(file_reports),
                **{s.lower(): statuses.count(s) for s in
                   ("PII_DETECTED", "NO_PII_DETECTED", "INCONCLUSIVE", "SCAN_FAILED", "NOT_SUPPORTED")},
            },
            "pii_by_type": dict(sorted(pii_totals.items())),
            "files": [
                {
                    "file": r["file"],
                    "status": r["status"],
                    "pii_types": [p["type"] for p in r["pii_found"]],
                    "report": r["report"],
                }
                for r in file_reports
            ],
        }
        summary_file = self.output_dir / "summary.json"
        summary_file.write_text(json.dumps(sanitize_structure(summary), indent=2, ensure_ascii=False), encoding="utf-8")
        artifacts_meta.append({"artifact_id": "RPT-0000", "name": "summary.json", "path": summary_file})

        cov_summary: dict[str, int] = {}
        for c in coverage:
            st = c.get("state", "UNKNOWN")
            cov_summary[st] = cov_summary.get(st, 0) + 1

        if write_xlsx:
            report_file = self.output_dir / "pdm_report.xlsx"
            self._write_excel_report(report_file, resources, findings, coverage, failures,
                                     sanitize_structure(targets), cov_summary)
            artifacts_meta.append({"artifact_id": "ART-001", "name": "pdm_report.xlsx", "path": report_file})

        # Sanitization Guard checks every written file; never leave an unchecked report behind.
        for art in artifacts_meta:
            passed, err = self.guard.check_artifact(art["path"])
            if not passed:
                raise RuntimeError(f"Sanitization Guard failed on {art['name']}: {err}")

        return summary

    def _write_excel_report(
        self,
        report_path: Path,
        resources: list[dict[str, Any]],
        findings: list[dict[str, Any]],
        coverage: list[dict[str, Any]],
        failures: list[dict[str, Any]],
        targets: list[dict[str, Any]],
        cov_summary: dict[str, int],
    ):
        wb = openpyxl.Workbook()
        wb.remove(wb.active)  # Remove default sheet

        header_font = Font(name="Segoe UI", bold=True, color="FFFFFF")
        header_fill = PatternFill(start_color="1F497D", end_color="1F497D", fill_type="solid")

        # 1. Summary Sheet
        ws_sum = wb.create_sheet(title="Summary")
        sum_rows = [
            ["Privacy Data Mapper (C2) - Scan Summary"],
            ["Job ID", self.job_id],
            ["Ruleset Version", self.ruleset_version],
            ["Generated At", datetime.now(timezone.utc).isoformat()],
            [],
            ["Metric", "Count"],
            ["Total Resources Discovered", len(resources)],
            ["Total PII Findings", len(findings)],
            ["Total Failures / Gaps", len(failures)],
        ]
        for st, count in cov_summary.items():
            sum_rows.append([f"Coverage State: {st}", count])

        for row in sum_rows:
            ws_sum.append([escape_excel_value(c) for c in row])

        # 2. PII Locations Sheet
        ws_loc = wb.create_sheet(title="PII Locations")
        headers_loc = [
            "Finding ID", "Resource ID", "Category", "Subtype", "Confidence",
            "Location Path (Sanitized)", "Element / Coordinates", "Detection Methods",
            "Rule IDs", "Coverage Ref", "Evidence Ref"
        ]
        ws_loc.append(headers_loc)
        for h_cell in ws_loc[1]:
            h_cell.font = header_font
            h_cell.fill = header_fill

        for item in findings:
            loc = item.get("location", {})
            rel_p = loc.get("relative_path", "")
            elem = loc.get("element") or loc.get("cell") or loc.get("time_range") or loc.get("timestamp") or "CONTENT"
            row = [
                item.get("finding_id"),
                item.get("resource_id"),
                item.get("category"),
                item.get("subtype"),
                item.get("confidence"),
                sanitize_location(rel_p),
                sanitize_location(str(elem)),
                ", ".join(item.get("detection_methods", [])),
                ", ".join(item.get("rule_ids", [])),
                item.get("coverage_ref"),
                item.get("evidence_ref"),
            ]
            ws_loc.append([escape_excel_value(c) for c in row])

        # 3. Resource Inventory Sheet
        ws_res = wb.create_sheet(title="Resource Inventory")
        headers_res = ["Resource ID", "Location Path (Sanitized)", "Storage Type", "Native Type", "Size (Bytes)"]
        ws_res.append(headers_res)
        for h_cell in ws_res[1]:
            h_cell.font = header_font
            h_cell.fill = header_fill

        for r in resources:
            row = [
                r.get("resource_id"),
                sanitize_location(r.get("location", "")),
                r.get("storage_type"),
                r.get("native_type"),
                r.get("size_bytes", 0),
            ]
            ws_res.append([escape_excel_value(c) for c in row])

        # 4. Coverage Sheet
        ws_cov = wb.create_sheet(title="Coverage")
        headers_cov = ["Coverage Ref", "Resource ID", "Overall State", "Inspected Count", "Estimated Total", "Reason", "Uninspected Ranges"]
        ws_cov.append(headers_cov)
        for h_cell in ws_cov[1]:
            h_cell.font = header_font
            h_cell.fill = header_fill

        for c in coverage:
            uninspected_str = ", ".join(c.get("uninspected_ranges", [])) if c.get("uninspected_ranges") else "N/A"
            row = [
                c.get("coverage_ref"),
                c.get("resource_id"),
                c.get("state"),
                c.get("inspected_count", 0),
                c.get("estimated_total", 0),
                c.get("sanitized_reason") or c.get("reason") or "N/A",
                uninspected_str,
            ]
            ws_cov.append([escape_excel_value(c_val) for c_val in row])

        # 5. Failures Sheet
        ws_fail = wb.create_sheet(title="Failures")
        headers_fail = ["Failure ID", "Resource ID", "Error Code", "Retryable", "Sanitized Reason", "Timestamp"]
        ws_fail.append(headers_fail)
        for h_cell in ws_fail[1]:
            h_cell.font = header_font
            h_cell.fill = header_fill

        for f in failures:
            row = [
                f.get("failure_id"),
                f.get("resource_id"),
                f.get("error_code"),
                f.get("retryable", False),
                sanitize_location(f.get("sanitized_reason", "")),
                f.get("timestamp"),
            ]
            ws_fail.append([escape_excel_value(c_val) for c_val in row])

        # 6. Legend Sheet
        ws_leg = wb.create_sheet(title="Legend")
        ws_leg.append(["Term / Column", "Description"])
        ws_leg.append(["Zero Raw PII", "Under no circumstances are raw customer values persisted in reports."])
        ws_leg.append(["Sanitized Path", "All directory segments containing identifiers are replaced with tokens."])
        ws_leg.append(["Coverage States", "FULLY_SCANNED, SAMPLED, PARTIALLY_SCANNED, METADATA_ONLY, FAILED, UNSUPPORTED."])

        wb.save(report_path)
