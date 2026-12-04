"""The converter image is asked for the typographic rules of its document."""

import json
import subprocess
from types import SimpleNamespace

import pytest

from jejune_cli.components.containers.component_cont_convert import CompConvert

ENTRIES = [
    {
        "slug": "LowercaseTailContinues",
        "origin": "package",
        "kind": "merge",
        "implicit": False,
        "status": "holds",
        "statement": "A tail starting with a lowercase letter continues the head.",
    }
]


def fake_run(monkeypatch, returncode=0, stdout="", stderr=""):
    commands = []

    def run(command, **options):
        commands.append((command, options))
        return SimpleNamespace(returncode=returncode, stdout=stdout, stderr=stderr)

    monkeypatch.setattr(subprocess, "run", run)
    return commands


def test_the_rules_command_runs_the_image_with_the_rules_option():
    assert CompConvert.rules_arguments("image") == [
        "docker",
        "run",
        "--rm",
        "image",
        "--rules",
    ]


def test_the_rules_are_read_from_the_json_of_the_converter(monkeypatch):
    commands = fake_run(monkeypatch, stdout=json.dumps(ENTRIES))
    assert CompConvert.read_rules("image") == ENTRIES
    command, options = commands[0]
    assert command == CompConvert.rules_arguments("image")
    assert options["capture_output"] and options["text"]


def test_a_converter_that_fails_is_reported_with_the_hint_to_bump_the_lock(
    monkeypatch,
):
    fake_run(monkeypatch, returncode=2, stderr="unrecognized arguments: --rules")
    with pytest.raises(ValueError, match="bump the lock") as error:
        CompConvert.read_rules("image")
    assert "unrecognized arguments: --rules" in str(error.value)


def test_an_answer_that_is_no_json_is_reported(monkeypatch):
    fake_run(monkeypatch, stdout="Converting...")
    with pytest.raises(ValueError, match="did not answer with a list"):
        CompConvert.read_rules("image")


class TestSourcesNewerThanImage:
    """The files of the document that changed since the image was built."""

    @staticmethod
    def document_with_converter(monkeypatch, tmp_path):
        document = tmp_path / "jejune_doc_Sample"
        (document / "Convert").mkdir(parents=True)
        for name in ("main.py", "StructuralInfo.py", "uv.lock", "notes.md"):
            (document / "Convert" / name).write_text("x")
        monkeypatch.setenv("CONVERT_DOC_DIR", str(document))
        return document

    @staticmethod
    def image_built_at(monkeypatch, created):
        from jejune_cli.components.containers import component_cont_convert

        monkeypatch.setattr(
            component_cont_convert.ConverterCommits,
            "image_created",
            staticmethod(lambda image: created),
        )

    @staticmethod
    def convert():
        return CompConvert(
            pypi_server=SimpleNamespace(),
            git_access=SimpleNamespace(),
            ecosystem=SimpleNamespace(register_repository=lambda *a, **k: None),
            context=SimpleNamespace(docker=None, docker_daemon=None),
        )

    def test_the_files_changed_after_the_build_are_listed(self, monkeypatch, tmp_path):
        import os
        from datetime import datetime, timezone

        document = self.document_with_converter(monkeypatch, tmp_path)
        built = datetime(2026, 12, 1, tzinfo=timezone.utc)
        os.utime(document / "Convert" / "main.py", (built.timestamp() + 60,) * 2)
        os.utime(
            document / "Convert" / "StructuralInfo.py", (built.timestamp() - 60,) * 2
        )
        os.utime(document / "Convert" / "uv.lock", (built.timestamp() - 60,) * 2)
        os.utime(document / "Convert" / "notes.md", (built.timestamp() + 60,) * 2)
        self.image_built_at(monkeypatch, built)
        stale = self.convert().sources_newer_than_image("image")
        assert [source.name for source in stale] == ["main.py"]

    def test_nothing_is_stale_when_the_image_is_newer(self, monkeypatch, tmp_path):
        from datetime import datetime, timezone

        self.document_with_converter(monkeypatch, tmp_path)
        self.image_built_at(monkeypatch, datetime(2100, 1, 1, tzinfo=timezone.utc))
        assert self.convert().sources_newer_than_image("image") == []

    def test_an_image_that_cannot_be_inspected_says_nothing(
        self, monkeypatch, tmp_path
    ):
        self.document_with_converter(monkeypatch, tmp_path)
        self.image_built_at(monkeypatch, None)
        assert self.convert().sources_newer_than_image("image") == []

    def test_a_document_without_converter_directory_says_nothing(
        self, monkeypatch, tmp_path
    ):
        from datetime import datetime, timezone

        document = tmp_path / "jejune_doc_Sample"
        document.mkdir()
        monkeypatch.setenv("CONVERT_DOC_DIR", str(document))
        self.image_built_at(monkeypatch, datetime(2020, 1, 1, tzinfo=timezone.utc))
        assert self.convert().sources_newer_than_image("image") == []


def test_the_creation_time_of_an_image_is_read_from_docker_inspect(monkeypatch):
    from datetime import datetime, timezone

    from jejune_cli.components.containers.converter_commits import ConverterCommits

    commands = fake_run(monkeypatch, stdout="2026-12-04T09:12:33.123456789Z\n")
    created = ConverterCommits.image_created("image")
    assert commands[0][0] == [
        "docker",
        "inspect",
        "--format",
        "{{.Created}}",
        "image",
    ]
    assert created == datetime(2026, 12, 4, 9, 12, 33, 123456, tzinfo=timezone.utc)


def test_an_image_docker_cannot_inspect_has_no_creation_time(monkeypatch):
    from jejune_cli.components.containers.converter_commits import ConverterCommits

    fake_run(monkeypatch, returncode=1)
    assert ConverterCommits.image_created("image") is None


RECOMMENDATION = {
    "slug": "LowercaseTailContinues",
    "kind": "merge",
    "implicit": False,
    "status": "holds",
    "evaluable": True,
    "page_breaks": 73,
    "applies": 69,
    "supported": 69,
    "contradicted": 0,
}


def test_the_recommendation_command_runs_the_image_with_the_rule_to_examine():
    assert CompConvert.recommendation_arguments("image", "LowercaseTailContinues") == [
        "docker",
        "run",
        "--rm",
        "image",
        "--rule-recommendation",
        "LowercaseTailContinues",
    ]


def test_the_recommendation_is_read_from_the_json_of_the_converter(monkeypatch):
    commands = fake_run(monkeypatch, stdout=json.dumps(RECOMMENDATION))
    assert CompConvert.read_recommendation("image", "LowercaseTailContinues") == (
        RECOMMENDATION
    )
    assert commands[0][0][-2:] == ["--rule-recommendation", "LowercaseTailContinues"]


def test_a_converter_that_cannot_recommend_is_reported_with_its_message(monkeypatch):
    fake_run(
        monkeypatch,
        returncode=1,
        stderr="pdf_to_markdown.Errors.ConverterError: Unknown typographic rule 'X'.",
    )
    with pytest.raises(ValueError, match="could not give the recommendation") as error:
        CompConvert.read_recommendation("image", "X")
    assert "Unknown typographic rule 'X'" in str(error.value)


def test_an_answer_that_is_no_json_is_no_recommendation(monkeypatch):
    fake_run(monkeypatch, stdout="Converting...")
    with pytest.raises(ValueError, match="did not answer with a recommendation"):
        CompConvert.read_recommendation("image", "X")


def test_only_the_exception_that_stopped_the_converter_is_shown(monkeypatch):
    fake_run(
        monkeypatch,
        returncode=1,
        stderr="Traceback (most recent call last):\n  File x\nConverterError: Unknown typographic rule 'X'.\n",
    )
    with pytest.raises(ValueError) as error:
        CompConvert.read_recommendation("image", "X")
    assert str(error.value).endswith("ConverterError: Unknown typographic rule 'X'.")
    assert "Traceback" not in str(error.value)
