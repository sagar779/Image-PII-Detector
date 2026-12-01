"""Development Test Harness for C2 Privacy Data Mapper.
Standalone folder / single-file scanning without the full platform daemon.

Layout per run:
  <output-root>/<customer-slug>_<CUSTOMER-ID>/<RUN-ID>/   summary.json, files/*.json, pdm_report.xlsx
  <logs-root>/<customer-slug>_<CUSTOMER-ID>/<RUN-ID>.log  full run log (warnings, timings, errors; never raw PII)
"""

from __future__ import annotations

import argparse
import logging
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path

import yaml

# Ensure package is imported
SRC_DIR = Path(__file__).resolve().parent.parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from c2.controller.coordinator import ExecutionController

log = logging.getLogger("c2.run")

_COLORS = {"PII_DETECTED": "\033[91m", "NO_PII_DETECTED": "\033[92m", "INCOMPLETE": "\033[93m",
           "INCONCLUSIVE": "\033[93m", "SCAN_FAILED": "\033[91m", "NOT_SUPPORTED": "\033[90m"}


class _ConsoleFormatter(logging.Formatter):
    def __init__(self, color: bool):
        super().__init__("%(message)s")
        self.color = color

    def format(self, record: logging.LogRecord) -> str:
        msg = super().format(record)
        if self.color:
            for word, code in _COLORS.items():
                msg = re.sub(rf"\b{word}\b", f"{code}{word}\033[0m", msg)
        return msg


def slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug[:40] or "customer"


def new_run_id(customer_dir: Path) -> str:
    run_id = datetime.now().strftime("RUN-%Y%m%d-%H%M%S")
    candidate, n = run_id, 1
    while (customer_dir / candidate).exists():  # two runs in the same second
        n += 1
        candidate = f"{run_id}-{n}"
    return candidate


def setup_logging(log_file: Path) -> None:
    log_file.parent.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger()
    root.setLevel(logging.DEBUG)
    for h in list(root.handlers):
        root.removeHandler(h)
    fh = logging.FileHandler(log_file, encoding="utf-8")
    fh.setLevel(logging.DEBUG)
    fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s"))
    root.addHandler(fh)

    # Console shows only this run's status lines; third-party noise goes to the log file.
    if os.name == "nt":
        os.system("")  # enable ANSI colors in the Windows console
    ch = logging.StreamHandler(sys.stdout)
    ch.setLevel(logging.INFO)
    ch.setFormatter(_ConsoleFormatter(color=sys.stdout.isatty()))
    ch.addFilter(lambda r: r.name == "c2.run")
    root.addHandler(ch)

    logging.captureWarnings(True)
    for noisy in ("PIL", "pytesseract", "urllib3", "httpx", "httpcore", "filelock", "fsspec"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    try:  # transformers prints to stderr through its own handler; route it into the log file
        from transformers.utils import logging as tf_logging

        tf_logging.disable_default_handler()
        tf_logging.enable_propagation()
    except Exception:
        pass


def main():
    parser = argparse.ArgumentParser(description="Privacy Data Mapper (C2) - Standalone Scan")
    parser.add_argument("--scan-root", required=True, help="Customer-approved folder or single file to scan")
    parser.add_argument("--customer", default="Default Customer", help="Customer name (used in folder names)")
    parser.add_argument("--customer-id", default="CUST000", help="Customer ID: letters, digits, '-' or '_'")
    parser.add_argument("--output-root", default="./output_reports", help="Root folder for all reports")
    parser.add_argument("--logs-root", default="./logs", help="Root folder for all run logs")
    parser.add_argument("--config", default="config/components/C2/settings.yaml", help="Path to settings.yaml")
    args = parser.parse_args()

    if not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", args.customer_id):
        parser.error("--customer-id may only contain letters, digits, '-' or '_' (max 32 chars)")

    scan_root = Path(args.scan_root).resolve()
    config_path = Path(args.config).resolve()
    if not scan_root.exists():
        print(f"Error: Scan root path does not exist: {scan_root}", file=sys.stderr)
        sys.exit(1)
    if not config_path.exists():
        print(f"Error: Settings config file does not exist: {config_path}", file=sys.stderr)
        sys.exit(1)

    customer_folder = f"{slugify(args.customer)}_{args.customer_id}"
    customer_dir = Path(args.output_root).resolve() / customer_folder
    run_id = new_run_id(customer_dir)
    output_dir = customer_dir / run_id
    log_file = Path(args.logs_root).resolve() / customer_folder / f"{run_id}.log"
    setup_logging(log_file)

    with open(config_path, "r", encoding="utf-8") as f:
        settings = yaml.safe_load(f)

    approved_targets = [{
        "id": "approved-folder-target",
        "type": "path",
        "path": str(scan_root),
        "description": "Customer approved scan target",
    }]
    started = datetime.now().astimezone()
    run_info = {
        "run_id": run_id,
        "customer": {"name": args.customer, "id": args.customer_id},
        "scan_target": scan_root.name,
        "started_at": started.isoformat(timespec="seconds"),
    }

    line = "=" * 64
    log.info(line)
    log.info("  Privacy Data Mapper (C2) - Image / Document PII Scan")
    log.info(line)
    log.info("Customer:  %s (%s)", args.customer, args.customer_id)
    log.info("Run ID:    %s", run_id)
    log.info("Target:    %s", scan_root.name)
    log.info("-" * 64)

    t0 = time.monotonic()
    try:
        controller = ExecutionController(
            settings=settings, approved_targets=approved_targets, output_dir=output_dir, job_id=run_id
        )
        result = controller.run_folder_scan(scan_root, run_info=run_info)
    except Exception:
        logging.getLogger("c2.harness").exception("Scan aborted")
        log.error("SCAN ABORTED - see log: %s", log_file)
        sys.exit(2)

    s = result["summary"]
    t = s["totals"]
    log.info("-" * 64)
    log.info("RESULT:    %s", s["status"])
    log.info(
        "Files:     %d scanned | %d PII_DETECTED | %d NO_PII_DETECTED | %d INCONCLUSIVE | %d SCAN_FAILED",
        t["files_scanned"], t["pii_detected"], t["no_pii_detected"], t["inconclusive"], t["scan_failed"],
    )
    if s["pii_by_type"]:
        log.info("PII types: %s", ", ".join(f"{k} x{v}" for k, v in s["pii_by_type"].items()))
    log.info("Duration:  %.1fs", time.monotonic() - t0)
    log.info("Report:    %s", output_dir / "summary.json")
    log.info("Log:       %s", log_file)
    log.info(line)


if __name__ == "__main__":
    main()
