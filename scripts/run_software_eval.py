"""
Run a lightweight quality eval for software note parsing.

Measures:
- statement count floor (did we split enough to capture ideas?)
- topic coverage from line classification
- topic coverage from final sections
"""
import argparse
import json
from pathlib import Path
import sys

from flask import Flask

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config import Config
from services.ai.software_processor import _classify_lines, _extract_note_lines, process_software_note


def load_cases(path: Path):
    with path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, list):
        raise ValueError("Eval set must be a JSON array")
    return data


def evaluate_case(case):
    text = case.get("text", "")
    required_topics = list(case.get("required_topics", []))
    min_statements = int(case.get("min_statements", 1))

    line_items = _extract_note_lines(text)
    line_classification = _classify_lines(line_items)
    parsed = process_software_note(text)

    line_topics = {item.get("topic") for item in line_classification if item.get("topic") and item.get("topic") != "other"}
    section_topics = {section.get("type") for section in parsed.get("sections", []) if section.get("type")}

    statement_pass = len(line_items) >= min_statements
    line_topic_pass = all(topic in line_topics for topic in required_topics)
    section_topic_pass = all(topic in section_topics for topic in required_topics)

    return {
        "id": case.get("id"),
        "statement_count": len(line_items),
        "required_topics": required_topics,
        "line_topics": sorted(line_topics),
        "section_topics": sorted(section_topics),
        "statement_pass": statement_pass,
        "line_topic_pass": line_topic_pass,
        "section_topic_pass": section_topic_pass,
        "overall_pass": statement_pass and line_topic_pass and section_topic_pass,
    }


def main():
    parser = argparse.ArgumentParser(description="Run software-note quality evals")
    parser.add_argument(
        "--dataset",
        default="evals/software_note_eval_set.json",
        help="Path to eval dataset JSON",
    )
    parser.add_argument(
        "--report",
        default="evals/software_note_eval_report.json",
        help="Output report JSON path",
    )
    parser.add_argument(
        "--no-ai",
        action="store_true",
        help="Disable OpenAI calls for deterministic local-only eval",
    )
    args = parser.parse_args()

    dataset_path = Path(args.dataset)
    report_path = Path(args.report)
    cases = load_cases(dataset_path)

    app = Flask(__name__)
    app.config.from_object(Config)
    if args.no_ai:
        app.config["OPENAI_API_KEY"] = None

    with app.app_context():
        results = [evaluate_case(case) for case in cases]

    total = len(results)
    statement_score = sum(1 for r in results if r["statement_pass"])
    line_topic_score = sum(1 for r in results if r["line_topic_pass"])
    section_topic_score = sum(1 for r in results if r["section_topic_pass"])
    overall_score = sum(1 for r in results if r["overall_pass"])

    summary = {
        "dataset": str(dataset_path),
        "total_cases": total,
        "statement_pass_rate": round(statement_score / total, 4) if total else 0.0,
        "line_topic_pass_rate": round(line_topic_score / total, 4) if total else 0.0,
        "section_topic_pass_rate": round(section_topic_score / total, 4) if total else 0.0,
        "overall_pass_rate": round(overall_score / total, 4) if total else 0.0,
        "ai_enabled": not args.no_ai,
    }

    report_path.parent.mkdir(parents=True, exist_ok=True)
    with report_path.open("w", encoding="utf-8") as f:
        json.dump({"summary": summary, "results": results}, f, indent=2)

    print(json.dumps(summary, indent=2))
    print(f"Report written to: {report_path}")


if __name__ == "__main__":
    main()
