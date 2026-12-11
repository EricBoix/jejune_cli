"""HeuristicStepRegistry."""

from __future__ import annotations

import contextlib
import os
import sys
from pathlib import Path
import click

from jejune_cli.roles.heuristic_step import HeuristicCondition, HeuristicStep
from jejune_cli.roles.role_registry import RoleRegistry


class HeuristicStepRegistry:
    def __init__(self, role_registry: RoleRegistry) -> None:
        self._role_registry = role_registry
        self._steps: list[HeuristicStep] = []
        self._roles_with_heuristics: set[str | None] = set()
        self._command_preconditions: dict[str, HeuristicCondition] = {}
        self._named_preconditions: dict[str, HeuristicCondition] = {}
        self._role_orderings: dict[str | None, dict[str, int]] = {}
        self._next_steps_settled: bool = False
        self._next_steps_suppressed: bool = False

    @staticmethod
    @contextlib.contextmanager
    def _chdir(path: Path):
        if sys.version_info >= (3, 11):
            with contextlib.chdir(path):
                yield
        else:
            old = os.getcwd()
            try:
                os.chdir(path)
                yield
            finally:
                os.chdir(old)

    def register_command_precondition(
        self, command: str, check: HeuristicCondition
    ) -> None:
        self._command_preconditions[command] = check

    def register_precondition(self, name: str, check: HeuristicCondition) -> None:
        self._named_preconditions[name] = check

    @property
    def named_preconditions(self) -> dict[str, HeuristicCondition]:
        return self._named_preconditions

    @property
    def command_preconditions(self) -> dict[str, HeuristicCondition]:
        return self._command_preconditions

    def command_viable(self, command: str) -> bool:
        check = self._command_preconditions.get(command)
        if check is None:
            return True
        try:
            return bool(check())
        except Exception:
            return False

    def register_role_ordering(
        self, role: str | None, ordering: dict[str, int]
    ) -> None:
        self._role_orderings[role] = ordering

    def register(self, step: HeuristicStep, roles: set[str | None]) -> None:
        step.roles = frozenset(roles)
        self._steps.append(step)
        self._roles_with_heuristics.update(roles)

    def has_heuristics_for_role(self, role: str | None) -> bool:
        return (
            role in self._roles_with_heuristics or None in self._roles_with_heuristics
        )

    def _matches(self, step: HeuristicStep) -> bool:
        for fn in step.conditions:
            try:
                if not fn():
                    return False
            except Exception:
                return False
        for fn in step.anti_conditions:
            try:
                if fn():
                    return False
            except Exception:
                return False
        return True

    def _step_viable(self, step: HeuristicStep) -> bool:
        return (
            callable(step.command)
            or step.command is None
            or self.command_viable(step.command)
        )

    def _role_applies(self, step: HeuristicStep, active_role: str | None) -> bool:
        return not step.roles or active_role in step.roles or None in step.roles

    def _role_specificity(self, step: HeuristicStep, active_role: str | None) -> int:
        return len(step.roles - {None, active_role})

    def _condition_count(self, step: HeuristicStep) -> int:
        return len(step.conditions) + len(step.anti_conditions)

    def _sort_key(
        self,
        step: HeuristicStep,
        active_role: str | None,
        ordering: dict[str, int] | None,
    ) -> tuple:
        rule3 = ordering.get(step.label, 0) if ordering else 0
        return (
            rule3,
            step.order,
            self._role_specificity(step, active_role),
            -self._condition_count(step),
        )

    def _effective_ordering(
        self,
        active_role: str | None,
        ordering: dict[str, int] | None,
    ) -> dict[str, int] | None:
        return (
            ordering if ordering is not None else self._role_orderings.get(active_role)
        )

    def evaluate(
        self,
        cwd: Path | None = None,
        ordering: dict[str, int] | None = None,
    ) -> list[HeuristicStep]:
        def _sorted(active_role: str | None) -> list[HeuristicStep]:
            eff = self._effective_ordering(active_role, ordering)

            def _key(step: HeuristicStep) -> tuple:
                return self._sort_key(step, active_role, eff)

            return sorted(
                (
                    step
                    for step in self._steps
                    if self._role_applies(step, active_role)
                    and self._matches(step)
                    and self._step_viable(step)
                ),
                key=_key,
            )

        if cwd is None:
            return _sorted(self._role_registry.detect_role_name())
        with self._chdir(cwd):
            return _sorted(self._role_registry.detect_role_name())

    def suppress_next_steps(self) -> None:
        """Suppress the post-invoke print_next_steps() call for this invocation.

        The registry lives as long as its AppContext (one CLI run), so there is
        deliberately no way to undo this.
        """
        self._next_steps_settled = True
        self._next_steps_suppressed = True

    @property
    def next_steps_suppressed(self) -> bool:
        """suppress_next_steps() was called (e.g. by --no-next-steps): unlike
        having printed them, which also settles them."""
        return self._next_steps_suppressed

    def print_next_steps(
        self,
        cwd: Path | None = None,
        ordering: dict[str, int] | None = None,
        preamble: list[str] | None = None,
    ) -> None:
        """Evaluate and print heuristic next steps. Silent if none apply.

        Prints at most once per AppContext: a no-op once next steps were either
        printed or suppressed via suppress_next_steps().
        """
        if self._next_steps_settled:
            return
        steps = self.evaluate(cwd, ordering=ordering)
        if not steps and not preamble:
            return
        self._next_steps_settled = True
        click.echo()
        if cwd is not None and cwd.resolve() != Path.cwd().resolve():
            title = f"Next steps (from {cwd.name}/)"
        else:
            title = "Next steps"
        click.echo(click.style(f"  {title}", bold=True))
        click.echo("  " + "─" * len(title))
        if preamble:
            for line in preamble:
                click.echo(f"  {line}")
        if preamble and steps:
            click.echo(f"  Then:")
        for step in steps:
            cmd = step.resolved_command()
            suffix = f"  →  {cmd}" if cmd else ""
            click.echo(f"  • {step.label}{suffix}")

    def evaluate_state(
        self,
        cwd: Path | None = None,
    ) -> list[tuple[HeuristicStep, list[tuple[str, bool]], list[tuple[str, bool]]]]:
        """Return per-heuristic condition evaluation for diagnostics."""

        active_role = self._role_registry.detect_role_name()

        def _run() -> (
            list[tuple[HeuristicStep, list[tuple[str, bool]], list[tuple[str, bool]]]]
        ):
            result = []
            for step in sorted(
                self._steps, key=lambda step: self._sort_key(step, active_role, None)
            ):
                cond_results: list[tuple[str, bool]] = []
                for fn in step.conditions:
                    try:
                        val = fn()
                    except Exception:
                        val = False
                    cond_results.append((fn.__name__, val))
                anti_results: list[tuple[str, bool]] = []
                for fn in step.anti_conditions:
                    try:
                        val = fn()
                    except Exception:
                        val = False
                    anti_results.append((fn.__name__, val))
                result.append((step, cond_results, anti_results))
            return result

        if cwd is None:
            return _run()
        with self._chdir(cwd):
            return _run()
