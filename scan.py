"""One-command entry point: `py scan.py` scans the default folder with default settings.

  py scan.py --customer "Acme Bank" --customer-id CUST001 --scan-root some/folder
  py scan.py --customer "Acme Bank" --customer-id CUST001 --scan-root some/image.png

Reports: output_reports/<customer>_<ID>/<RUN-ID>/   Logs: logs/<customer>_<ID>/<RUN-ID>.log
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCAN_ROOT = ROOT / "poc" / "image_pii" / "sample_data"   # folder (or single file) to scan
CONFIG = ROOT / "config" / "components" / "C2" / "settings.yaml"

sys.path.insert(0, str(ROOT / "src"))

from c2.harness import main  # noqa: E402

if __name__ == "__main__":
    defaults = {
        "--scan-root": SCAN_ROOT,
        "--config": CONFIG,
        "--output-root": ROOT / "output_reports",
        "--logs-root": ROOT / "logs",
    }
    for flag, value in defaults.items():
        if flag not in sys.argv:
            sys.argv += [flag, str(value)]
    main()
