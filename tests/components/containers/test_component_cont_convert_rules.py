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
