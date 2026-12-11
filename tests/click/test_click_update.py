import json
import subprocess
from types import SimpleNamespace

import click
import pytest
from click.testing import CliRunner

from jejune_cli.click import click_update
from jejune_cli.click.click_update import JejuneUpdater, update_cmd

GIT_DIRECT_URL = {
    "url": "https://github.com/EricBoix/jejune_cli",
    "vcs_info": {"vcs": "git", "commit_id": "abc"},
}


def _patch_direct_url(monkeypatch, content):
    distribution = SimpleNamespace(read_text=lambda name: content)
    monkeypatch.setattr(
        click_update.importlib.metadata, "distribution", lambda name: distribution
    )


def _record_runs(monkeypatch, return_codes):
    recorded_commands = []

    def fake_run(command):
        recorded_commands.append(command)
        return SimpleNamespace(returncode=return_codes[len(recorded_commands) - 1])

    monkeypatch.setattr(subprocess, "run", fake_run)
    return recorded_commands


def test_git_install_specification(monkeypatch):
    _patch_direct_url(monkeypatch, json.dumps(GIT_DIRECT_URL))
    assert (
        JejuneUpdater().install_specification()
        == "git+https://github.com/EricBoix/jejune_cli"
    )


def test_git_install_specification_keeps_requested_revision(monkeypatch):
    direct_url = {
        "url": GIT_DIRECT_URL["url"],
        "vcs_info": {"vcs": "git", "requested_revision": "dev", "commit_id": "abc"},
    }
    _patch_direct_url(monkeypatch, json.dumps(direct_url))
    assert JejuneUpdater().install_specification().endswith("@dev")


def test_editable_install_is_refused(monkeypatch):
    direct_url = {"url": "file:///src", "dir_info": {"editable": True}}
    _patch_direct_url(monkeypatch, json.dumps(direct_url))
    with pytest.raises(click.ClickException, match="Editable"):
        JejuneUpdater().install_specification()


def test_missing_direct_url_is_refused(monkeypatch):
    _patch_direct_url(monkeypatch, None)
    with pytest.raises(click.ClickException, match="direct_url.json"):
        JejuneUpdater().install_specification()


def test_update_reinstalls_then_installs_plugins(monkeypatch):
    _patch_direct_url(monkeypatch, json.dumps(GIT_DIRECT_URL))
    recorded_commands = _record_runs(monkeypatch, [0, 0])
    result = CliRunner().invoke(update_cmd)
    assert result.exit_code == 0
    assert recorded_commands == [
        [
            "uv",
            "tool",
            "install",
            "--reinstall",
            "--refresh",
            "git+https://github.com/EricBoix/jejune_cli",
        ],
        ["jejune", "plugin-packages", "install"],
    ]


def test_no_plugins_skips_plugin_install(monkeypatch):
    _patch_direct_url(monkeypatch, json.dumps(GIT_DIRECT_URL))
    recorded_commands = _record_runs(monkeypatch, [0])
    result = CliRunner().invoke(update_cmd, ["--no-plugins"])
    assert result.exit_code == 0
    assert len(recorded_commands) == 1


def test_reinstall_failure_aborts_before_plugins(monkeypatch):
    _patch_direct_url(monkeypatch, json.dumps(GIT_DIRECT_URL))
    recorded_commands = _record_runs(monkeypatch, [1])
    result = CliRunner().invoke(update_cmd)
    assert result.exit_code != 0
    assert len(recorded_commands) == 1


def _update_with_registry(monkeypatch, registry):
    """Run `update` with an application holding *registry*; the commands run."""
    _patch_direct_url(monkeypatch, json.dumps(GIT_DIRECT_URL))
    recorded_commands = _record_runs(monkeypatch, [0, 0])
    monkeypatch.setattr(click_update, "AppContext", SimpleNamespace)
    application = SimpleNamespace(heuristic_step_registry=registry)
    result = CliRunner().invoke(update_cmd, obj=application)
    assert result.exit_code == 0, result.output
    return recorded_commands[1]


class FakeRegistry:
    def __init__(self, next_steps_suppressed):
        self.next_steps_suppressed = next_steps_suppressed

    def suppress_next_steps(self):
        self.next_steps_suppressed = True


def test_plugin_install_is_told_not_to_print_next_steps_when_update_was(monkeypatch):
    command = _update_with_registry(monkeypatch, FakeRegistry(True))
    assert command == ["jejune", "--no-next-steps", "plugin-packages", "install"]


def test_plugin_install_prints_next_steps_when_update_does(monkeypatch):
    command = _update_with_registry(monkeypatch, FakeRegistry(False))
    assert command == ["jejune", "plugin-packages", "install"]
