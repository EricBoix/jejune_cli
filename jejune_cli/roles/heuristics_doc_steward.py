"""Doc-steward-role heuristic registrations."""

from __future__ import annotations

from pathlib import Path

from jejune_cli.core.component_containerized import ContComp
from jejune_cli.core.component_registry import ComponentRegistry
from jejune_cli.roles.heuristic_step import ComponentCondition, HeuristicStep
from jejune_cli.roles.heuristic_step_registry import HeuristicStepRegistry
from jejune_cli.roles.role_registry import RoleRegistry


def register_heuristics(
    registry: HeuristicStepRegistry,
    component_registry: ComponentRegistry,
    role_registry: RoleRegistry,
) -> None:
    def _graph_available() -> bool:
        ok, _ = component_registry.get("graph").is_running()
        return ok

    def _graph_extract_command() -> str:
        neo4j_comp = component_registry.get("neo4j")
        cmd = "jejune graph extract"
        if not neo4j_comp.db_is_empty():
            cmd += " (warning: database is not empty)"
        return cmd

    def _neo4j_running() -> bool:
        ok, _ = component_registry.get("neo4j").is_running()
        return ok

    def _neo4j_not_empty() -> bool:
        return not component_registry.get("neo4j").db_is_empty()

    def _neo4j_configured() -> bool:
        status, *_ = component_registry.get("neo4j").configuration.check()
        return status == "ok"

    def _manifest_ok() -> bool:
        errors, _ = component_registry.get("manifest").check_manifest_referenced_files()
        return not errors

    registry.register_precondition(
        "catalog-contributor extension installed",
        component_registry.get("plugin-packages").packages_installed,
    )
    registry.register_command_precondition("jejune neo4j dump-turtle", _neo4j_running)
    registry.register_command_precondition("jejune graph split", _manifest_ok)

    registry.register(
        HeuristicStep(
            label="Start Neo4j",
            command="jejune neo4j start --help",
            order=10,
            conditions=[
                ComponentCondition("neo4j", component_registry),
                _neo4j_configured,
            ],
            anti_conditions=[_neo4j_running],
        ),
        roles={"doc-steward"},
    )

    registry.register(
        HeuristicStep(
            label="Extract the knowledge graph",
            command=_graph_extract_command,
            conditions=[
                ComponentCondition("graph", component_registry),
                _graph_available,
            ],
            anti_conditions=[_neo4j_not_empty],
        ),
        roles={"doc-steward"},
    )

    registry.register(
        HeuristicStep(
            label="Dump the graph to Turtle",
            command="jejune neo4j dump-turtle",
            conditions=[_neo4j_running, _neo4j_not_empty],
        ),
        roles={"doc-steward"},
    )

    registry.register(
        HeuristicStep(
            label="Visualize the graph with neo4j UI",
            command="open http://localhost:7474 in a browser",
            conditions=[_neo4j_running, _neo4j_not_empty],
        ),
        roles={"doc-steward"},
    )

    def _convert_image_built() -> bool:
        return component_registry.get("convert").is_built()

    def _converted_directory_exists() -> bool:
        # ./converted is the default --output-dir of `jejune convert run`
        return Path("converted").is_dir()

    registry.register(
        HeuristicStep(
            label="Convert the document with `jejune convert run`",
            command="jejune convert run",
            conditions=[
                ComponentCondition("convert", component_registry),
                _convert_image_built,
            ],
            anti_conditions=[_converted_directory_exists],
        ),
        roles={"doc-steward"},
    )

    # Single build step: fires when any non-external ContComp image is missing.
    def _any_buildable_image_missing() -> bool:
        active = role_registry.active_components(role_registry.detect_role())
        return any(
            not inst.is_built()
            for inst in active
            if isinstance(inst, ContComp) and not inst.is_external_image
        )

    registry.register(
        HeuristicStep(
            label="run `jejune build`",
            command="jejune build",
            conditions=[_any_buildable_image_missing],
            anti_conditions=[],
        ),
        roles={"doc-steward"},
    )
