"""Unit tests for the doc-steward heuristic recommending `jejune convert run`."""

from __future__ import annotations

from pathlib import Path

import pytest

from jejune_cli.roles.heuristic_step_registry import HeuristicStepRegistry
from jejune_cli.roles.heuristics_doc_steward import register_heuristics

CONVERT_RUN_COMMAND = "jejune convert run"


class StubRoleRegistry:
    def detect_role_name(self) -> str | None:
        return "doc-steward"

    def detect_role(self) -> None:
        return None

    def active_components(self, role) -> list:
        return []


class StubComponent:
    def __init__(self, available: bool = True, built: bool = True) -> None:
        self.available = available
        self.built = built

    def is_available(self) -> bool:
        return self.available

    def is_built(self) -> bool:
        return self.built

    def packages_installed(self) -> bool:
        return True


class StubComponentRegistry:
    def __init__(self, convert: StubComponent) -> None:
        self.convert = convert

    def get(self, name: str) -> StubComponent:
        return self.convert if name == "convert" else StubComponent(available=False)


class TestConvertRunHeuristic:
    @staticmethod
    def recommended_commands(convert: StubComponent) -> list[str | None]:
        role_registry = StubRoleRegistry()
        registry = HeuristicStepRegistry(role_registry)  # type: ignore[arg-type]
        register_heuristics(
            registry,
            StubComponentRegistry(convert),  # type: ignore[arg-type]
            role_registry,  # type: ignore[arg-type]
        )
        return [step.resolved_command() for step in registry.evaluate()]

    @pytest.fixture(autouse=True)
    def run_in_empty_directory(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(tmp_path)

    def test_recommended_when_convert_is_available_and_built(self) -> None:
        assert CONVERT_RUN_COMMAND in self.recommended_commands(StubComponent())

    def test_not_recommended_when_convert_image_is_not_built(self) -> None:
        commands = self.recommended_commands(StubComponent(built=False))

        assert CONVERT_RUN_COMMAND not in commands

    def test_not_recommended_when_convert_is_not_available(self) -> None:
        commands = self.recommended_commands(StubComponent(available=False))

        assert CONVERT_RUN_COMMAND not in commands

    def test_not_recommended_once_converted_directory_exists(self) -> None:
        Path("converted").mkdir()

        assert CONVERT_RUN_COMMAND not in self.recommended_commands(StubComponent())
