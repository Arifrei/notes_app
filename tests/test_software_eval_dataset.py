import json
from pathlib import Path


def test_software_eval_dataset_has_enough_cases():
    dataset_path = Path("evals/software_note_eval_set.json")
    assert dataset_path.exists()

    data = json.loads(dataset_path.read_text(encoding="utf-8"))
    assert isinstance(data, list)
    assert len(data) >= 50

    for case in data:
        assert isinstance(case.get("id"), str) and case["id"].strip()
        assert isinstance(case.get("text"), str) and case["text"].strip()
        assert isinstance(case.get("required_topics"), list)
        assert isinstance(case.get("min_statements"), int)
