"""GLiNER person-name detection. Skipped when the package or local weights are missing."""

import pytest

from c2.detection.ner import _load, person_names

CFG = {"model": "urchade/gliner_multi_pii-v1", "labels": ["person"], "threshold": 0.80}


@pytest.fixture(scope="module", autouse=True)
def _model():
    if _load(CFG["model"]) is None:
        pytest.skip("GLiNER model not available locally")


def test_unlabelled_signature_name_found():
    n, score = person_names("Best regards,\n\nAnkit Joshi\n\nSenior Engineer, Acme Corp\n", CFG)
    assert n == 1 and score >= 0.80


def test_team_and_role_names_are_not_people():
    text = "To: All Staff <all.staff@example.com>\ncc: Office Admin\nBest regards,\nCompliance Desk\nHR Department"
    assert person_names(text, CFG)[0] == 0
