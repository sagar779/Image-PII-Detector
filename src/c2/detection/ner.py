"""GLiNER person-name detection (local model, CPU, offline).

Adds PERSON_NAME for unlabelled names -- e.g. "Ankit Joshi" under "Best regards," in an email
signature -- that the label-based regex ("Name: ...") cannot see. Returns counts/scores only;
matched text is never retained. The model must be pre-downloaded (see SETUP.md); it is loaded
with local_files_only so a scan never touches the network.
"""

from __future__ import annotations

import logging
from typing import Any

log = logging.getLogger(__name__)
_models: dict[str, Any] = {}  # model name -> loaded model, or None if loading failed

# Group mailboxes / roles that GLiNER may score as people ("All Staff" scored 0.94 in a short
# header). Any entity containing one of these words is dropped.
# ponytail: fixed word list; make it configurable if customers have other mailbox naming.
_GROUP_WORDS = {
    "all", "everyone", "team", "staff", "desk", "admin", "administrator", "office", "department",
    "dept", "support", "helpdesk", "hr", "it", "procurement", "facilities", "logistics", "accounts",
    "payable", "receivable", "finance", "compliance", "security", "sales", "service", "services",
    "customer", "operations", "management", "group", "committee", "board", "noreply", "info",
}


def _load(name: str) -> Any:
    if name not in _models:
        try:
            from gliner import GLiNER

            _models[name] = GLiNER.from_pretrained(name, local_files_only=True)
        except Exception as exc:  # missing package/weights: keep scanning with regex only
            log.warning("GLiNER model %s unavailable, NER disabled: %s", name, exc)
            _models[name] = None
    return _models[name]


def person_names(text: str, cfg: dict[str, Any]) -> tuple[int, float]:
    """Return (distinct person names found, best score). (0, 0.0) if the model is unavailable."""
    model = _load(cfg.get("model", "urchade/gliner_multi_pii-v1"))
    if model is None or not text.strip():
        return 0, 0.0
    ents = model.predict_entities(text, cfg.get("labels", ["person"]), threshold=cfg.get("threshold", 0.80))
    ents = [e for e in ents if not set(e["text"].lower().replace(".", " ").split()) & _GROUP_WORDS]
    names = {" ".join(e["text"].lower().split()) for e in ents}
    # Round + cap to the 0.00-0.99 scale: a raw float like 0.9996408224105835 trips the guard's card check.
    return len(names), min(0.99, round(max((e["score"] for e in ents), default=0.0), 2))
