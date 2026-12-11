import json
from pathlib import Path

from jejune_cli.components.containers.converter_report import (
    ConverterReport,
    DocumentVerdict,
)

PYTEST_OUTPUT = """collected 2 items
FAILED tests/test_reference.py::test_page_3 - AssertionError
FAILED tests/test_reference.py::test_page_7 - AssertionError
2 failed"""


def make_report(*verdicts, catalog_entries=None):
    report = ConverterReport(
        options={"no_cache": True},
        ecosystem={"root_dir": "/root", "repositories": []},
        catalog_entries=catalog_entries or [verdict.name for verdict in verdicts],
    )
    report.documents.extend(verdicts)
    return report


def verdict(name, outcome, detail="", output=""):
    return DocumentVerdict(name, outcome, detail, location="local", output=output)


def test_counts_have_one_key_per_outcome():
    report = make_report(
        verdict("a", "unchanged"), verdict("b", "unchanged"), verdict("c", "skipped")
    )
    assert report.counts() == {
        "unchanged": 2,
        "changed": 0,
        "build_failed": 0,
        "image_not_found": 0,
        "skipped": 1,
    }


def test_exit_status_is_1_on_any_failing_outcome_and_0_otherwise():
    assert (
        make_report(verdict("a", "unchanged"), verdict("b", "skipped")).exit_status()
        == 0
    )
    for outcome in ("changed", "build_failed", "image_not_found"):
        assert make_report(verdict("a", outcome)).exit_status() == 1


def test_a_refused_report_has_exit_status_2():
    report = make_report(catalog_entries=["a"])
    report.refuse([{"kind": "behind", "refusal": True}])
    assert report.exit_status() == 2
    assert report.to_dict(Path("verdict.json"))["result"] == "refused"


def test_outcomes_are_written_as_they_are_displayed(tmp_path):
    report = make_report(verdict("a", "build_failed"), verdict("b", "image_not_found"))
    written = report.to_dict(tmp_path / "verdict.json")
    assert [document["outcome"] for document in written["documents"]] == [
        "build-failed",
        "image-not-found",
    ]
    assert written["counts"]["build-failed"] == 1
    assert written["counts"]["image-not-found"] == 1


def test_a_skipped_document_carries_its_reason():
    skipped = verdict("a", "skipped", "no DockerContext")
    assert ConverterReport.skipped_reason(skipped) == "no DockerContext"
    assert ConverterReport.skipped_reason(verdict("b", "unchanged", "ok")) is None


def test_entries_without_verdict_are_the_lost_coverage():
    report = make_report(verdict("a", "unchanged"), catalog_entries=["a", "b"])
    assert report.entries_without_verdict() == ["b"]


def test_failed_tests_come_from_the_pytest_summary_best_effort():
    assert ConverterReport.failed_tests(PYTEST_OUTPUT) == [
        "tests/test_reference.py::test_page_3",
        "tests/test_reference.py::test_page_7",
    ]
    assert ConverterReport.failed_tests("something else entirely") == []


def test_write_keeps_the_output_of_a_changed_document_next_to_the_file(tmp_path):
    report = make_report(
        verdict("a", "unchanged"),
        verdict("b", "changed", "tests failed", output=PYTEST_OUTPUT),
    )
    json_file = tmp_path / "scratch" / "verdict.json"
    report.write(json_file)
    written = json.loads(json_file.read_text())
    unchanged, changed = written["documents"]
    assert unchanged["output_file"] is None
    output_file = tmp_path / "scratch" / "verdict.output" / "b.txt"
    assert changed["output_file"] == str(output_file)
    assert output_file.read_text().startswith("collected 2 items")
    assert changed["failed_tests"][0] == "tests/test_reference.py::test_page_3"
    assert changed["output_tail"][-1] == "2 failed"
    assert written["exit_status"] == 1
    assert written["schema_version"] == 1
    assert written["coverage"] == {"entries_without_verdict": []}
