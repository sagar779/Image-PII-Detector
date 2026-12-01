"""Execution Controller (Coordinator) for C2.
Orchestrates file discovery, bounded execution across handlers, safe error recovery,
coverage tracking, evidence accumulation, and artifact generation.
"""

from __future__ import annotations

import logging
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from c2.detection.engine import DetectionEngine
from c2.discovery.dispatcher import FileDispatcher
from c2.evidence.coverage_tracker import CapabilityVector, CoverageRecord
from c2.evidence.evidence_manager import EvidenceRecord
from c2.evidence.sanitizer import sanitize_location, sanitize_structure
from c2.output.guard import DEFAULT_SEEDED_TEST_VALUES
from c2.output.manager import OutputManager, file_status
from c2.scope.manager import ScopeManager

log = logging.getLogger("c2.run")


class ExecutionController:
    def __init__(
        self,
        settings: dict[str, Any],
        approved_targets: list[dict[str, Any]],
        output_dir: Path,
        job_id: str = "JOB-PDM-001",
        seeded_test_values: set[str] | None = None,
    ):
        self.settings = settings
        self.approved_targets = approved_targets
        self.output_dir = output_dir
        self.job_id = job_id

        self.ruleset_version = settings.get("detection", {}).get("ruleset_version", "c2-rules-2026.10")
        self.scope = ScopeManager(approved_targets)
        self.engine = DetectionEngine(ruleset_version=self.ruleset_version, allow_test_corpus=True)
        self.dispatcher = FileDispatcher(settings, self.scope, self.engine)

        all_seeded = set(DEFAULT_SEEDED_TEST_VALUES)
        if seeded_test_values:
            all_seeded.update(seeded_test_values)

        self.output_mgr = OutputManager(
            output_dir,
            job_id=job_id,
            ruleset_version=self.ruleset_version,
            seeded_test_values=all_seeded,
        )

        self._fnd_counter = 0
        self._ev_counter = 0
        self._cov_counter = 0
        self._fail_counter = 0

    def run_folder_scan(self, scan_root: Path, run_info: dict[str, Any] | None = None) -> dict[str, Any]:
        """Execute end-to-end multi-modal folder scan (scan_root may also be a single file)."""
        resources_list: list[dict[str, Any]] = []
        findings_list: list[dict[str, Any]] = []
        evidence_list: list[dict[str, Any]] = []
        coverage_list: list[dict[str, Any]] = []
        failures_list: list[dict[str, Any]] = []

        # 1. Discover files
        discovered_files = self.dispatcher.discover_files(scan_root)
        log.info("Discovered %d file(s)", len(discovered_files))

        # 2. Process each file
        for n, (file_path, rel_path) in enumerate(discovered_files, 1):
            t0 = time.monotonic()
            n_fnd_before = len(findings_list)
            res_id = self.scope.next_resource_id()
            self._cov_counter += 1
            cov_ref = f"PDM-COV-{self._cov_counter:06d}"
            sanitized_rel_path = sanitize_location(rel_path)

            # Dispatch to appropriate handler with failure isolation
            try:
                handler_res = self.dispatcher.dispatch(file_path, rel_path, res_id)
            except Exception as e:
                # Isolate unexpected crash in one file
                self._fail_counter += 1
                fail_id = f"PDM-FAIL-{self._fail_counter:06d}"
                fail_rec = {
                    "schema": "c2.failure/1.0",
                    "failure_id": fail_id,
                    "job_id": self.job_id,
                    "stage": "INSPECTION",
                    "resource_id": res_id,
                    "error_code": "PARSER_FAILED",
                    "retryable": False,
                    "attempt": 1,
                    "sanitized_reason": f"Unhandled exception: {type(e).__name__}",
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                }
                failures_list.append(fail_rec)

                cov_rec = CoverageRecord(
                    coverage_ref=cov_ref,
                    resource_id=res_id,
                    state="FAILED",
                    vector=CapabilityVector(CONTENT_ACCESS="FAILED").to_dict(),
                    inspected_count=0,
                    estimated_total=1,
                    reason="PARSER_FAILED",
                    sanitized_reason="Unhandled exception during file inspection",
                )
                coverage_list.append(cov_rec.to_dict())
                log.error("[%d/%d] %s -> SCAN_FAILED (%s)", n, len(discovered_files), sanitized_rel_path, type(e).__name__)

                resources_list.append({
                    "schema": "c2.resource/1.0",
                    "resource_id": res_id,
                    "resource_type": "FILE",
                    "location": sanitized_rel_path,
                    "storage_type": "LOCAL_PATH",
                    "native_type": "UNKNOWN",
                    "size_bytes": file_path.stat().st_size if file_path.exists() else 0,
                    "reconnect_basis": "LOCATION",
                    "native_id": {"path": sanitized_rel_path},
                })
                continue

            # Record Resource
            resources_list.append({
                "schema": "c2.resource/1.0",
                "resource_id": res_id,
                "resource_type": "FILE",
                "location": sanitized_rel_path,
                "storage_type": handler_res.storage_type,
                "native_type": handler_res.native_type,
                "size_bytes": handler_res.size_bytes,
                "reconnect_basis": handler_res.reconnect_basis,
                "native_id": sanitize_structure(handler_res.native_id),
            })

            # Record Failure if reported by handler
            if handler_res.failure_code:
                self._fail_counter += 1
                fail_id = f"PDM-FAIL-{self._fail_counter:06d}"
                failures_list.append({
                    "schema": "c2.failure/1.0",
                    "failure_id": fail_id,
                    "job_id": self.job_id,
                    "stage": "INSPECTION",
                    "resource_id": res_id,
                    "error_code": handler_res.failure_code,
                    "retryable": False,
                    "attempt": 1,
                    "sanitized_reason": sanitize_location(handler_res.failure_reason or ""),
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                })

            # Record Findings and Evidence
            file_findings = handler_res.findings
            overall_state = handler_res.capability_vector.compute_overall_state()

            if file_findings:
                for fnd in file_findings:
                    self._fnd_counter += 1
                    fnd_id = f"PDM-FND-{self._fnd_counter:06d}"
                    self._ev_counter += 1
                    ev_ref = f"PDM-EV-{self._ev_counter:06d}"

                    sanitized_loc = sanitize_structure(fnd.location)

                    # Finding record
                    fnd_rec = {
                        "schema": "c2.finding/1.0",
                        "finding_id": fnd_id,
                        "resource_id": res_id,
                        "category": fnd.category,
                        "subtype": fnd.subtype,
                        "confidence": fnd.confidence,
                        "rule_ids": fnd.rule_ids,
                        "ruleset_version": self.ruleset_version,
                        "detection_methods": fnd.detection_methods,
                        "match_count": fnd.match_count,
                        "coverage_ref": cov_ref,
                        "evidence_ref": ev_ref,
                        "location": sanitized_loc,
                    }
                    findings_list.append(fnd_rec)

                    # Evidence record
                    ev_rec = EvidenceRecord(
                        evidence_ref=ev_ref,
                        job_id=self.job_id,
                        resource_id=res_id,
                        category=fnd.category,
                        subtype=fnd.subtype,
                        detection_methods=fnd.detection_methods,
                        rule_ids=fnd.rule_ids,
                        ruleset_version=self.ruleset_version,
                        inspection_status="COMPLETE",
                        sample_count=1,
                        match_count=fnd.match_count,
                        total_estimate=1,
                        sanitized_summary=f"Detected {fnd.subtype} via {', '.join(fnd.detection_methods)}",
                        location_chain=sanitized_loc,
                    )
                    evidence_list.append(ev_rec.to_dict())

            # Record Coverage
            cov_rec = CoverageRecord(
                coverage_ref=cov_ref,
                resource_id=res_id,
                state=overall_state,
                vector=handler_res.capability_vector.to_dict(),
                inspected_count=handler_res.inspected_count,
                estimated_total=handler_res.estimated_total,
                reason=handler_res.failure_code,
                sanitized_reason=sanitize_location(handler_res.failure_reason or ""),
                uninspected_ranges=handler_res.uninspected_ranges,
                exclusions=handler_res.exclusions,
            )
            coverage_list.append(cov_rec.to_dict())

            new_types = sorted({f["subtype"] for f in findings_list[n_fnd_before:]})
            status = file_status(bool(new_types), overall_state)
            detail = ", ".join(new_types) or handler_res.failure_code or ""
            log.log(
                logging.WARNING if status in ("SCAN_FAILED", "INCONCLUSIVE") else logging.INFO,
                "[%d/%d] %s -> %s%s (%.1fs)", n, len(discovered_files), sanitized_rel_path, status,
                f" [{detail}]" if detail else "", time.monotonic() - t0,
            )
            if handler_res.exclusions:
                log.debug("    excluded by policy: %s", handler_res.exclusions)

        # 3. Build canonical outputs in output_dir
        summary = self.output_mgr.build_outputs(
            resources=resources_list,
            findings=findings_list,
            evidence=evidence_list,
            coverage=coverage_list,
            failures=failures_list,
            targets=self.approved_targets,
            write_xlsx=True,
            run_info=run_info,
        )

        return {
            "job_id": self.job_id,
            "summary": summary,
            "counts": {
                "resources": len(resources_list),
                "findings": len(findings_list),
                "coverage": len(coverage_list),
                "failures": len(failures_list),
            },
        }
