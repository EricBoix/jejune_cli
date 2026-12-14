import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from click.testing import CliRunner

from jejune_cli.click.containers import click_cont_comp_converters
from jejune_cli.components.containers.converter_gate import ConverterGate
from jejune_cli.components.containers.repository_relation import RepositoryRelation

PYTEST_OUTPUT = "FAILED tests/test_reference.py::test_page_3 - AssertionError\n1 failed"


class FakeApplication:
    """The registry of the components `converters test` and `validate` use."""

    def __init__(
        self,
        tmp_path,
        root_dir,
        outcomes,
        sync_status="up-to-date",
        component_tier="root",
    ):
        self.tests_run = []
        self.synced = []
        self.unshallowed = []
        self.snapshot_relations = None
        names = list(outcomes)
        selection = SimpleNamespace(
            documents=[
                {
                    "name": name,
                    "url": f"https://example.org/{name}",
                    "public": False,
                    "token_file": f"{name}.access_keys",
                }
                for name in names
            ],
            directories=SimpleNamespace(root_dir=root_dir, tmp_dir=tmp_path / "tmp"),
        )
        collection = SimpleNamespace(
            select=lambda *arguments: selection,
            iter_documents=lambda documents, directories: [
                (document["name"], document["url"], tmp_path / document["name"])
                for document in documents
            ],
        )

        def run_converter_test(repo_dir, name, *options):
            self.tests_run.append((name, options))
            return outcomes[name]

        def sync_tmp_clone(entry, directories, deploy_dir=None):
            self.synced.append(entry.name)
            return SimpleNamespace(status=sync_status, message="")

        def snapshot(root, states, doc_repos, token_files, relations=None):
            self.snapshot_relations = relations
            return {"root_dir": str(root) if root else None, "repositories": []}

        components = {
            "catalog": SimpleNamespace(
                collection=collection,
                updater=SimpleNamespace(sync_tmp_clone=sync_tmp_clone),
            ),
            "git-server": SimpleNamespace(
                remote_git_url=lambda name: f"https://example.org/{name}.git"
            ),
            "converters": SimpleNamespace(
                run_converter_test=run_converter_test,
                docker_image_name=lambda *arguments: "jejune:convert_X",
                image_sources=lambda image: {
                    "document": "root:/x",
                    "pdf_to_markdown": "root:/y",
                },
            ),
            "ecosystem": SimpleNamespace(
                locate=lambda name, directories: SimpleNamespace(
                    tier=component_tier if name == "pdf-to-markdown" else "root",
                    local_path=tmp_path / name,
                ),
                resolve_dirs=lambda: SimpleNamespace(tmp_dir=tmp_path / "tmp"),
                unshallow=lambda path, token_file=None: self.unshallowed.append(
                    (path.name, token_file)
                ),
                repository_states=lambda components, directories: [],
                discover_doc_repos=lambda directories: [],
                snapshot=snapshot,
            ),
        }
        self.component_registry = SimpleNamespace(get=lambda name: components[name])
        self.role_registry = SimpleNamespace(
            detect_role=lambda: None,
            active_components=lambda role: [],
            role_is_doc_steward_family=lambda role: False,
        )


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setattr(click_cont_comp_converters, "AppContext", FakeApplication)
    monkeypatch.setattr(
        click_cont_comp_converters.CatalogFile,
        "resolve_path",
        lambda: tmp_path / "no_catalog.yaml",
    )


def invoke(command, application, *arguments):
    return CliRunner().invoke(command, list(arguments), obj=application)


def test_json_file_records_every_document_and_keeps_the_terminal_output(tmp_path):
    application = FakeApplication(
        tmp_path,
        tmp_path,
        {
            "jejune_doc_A": ("unchanged", "tests passed", ""),
            "jejune_doc_B": ("changed", "tests failed", PYTEST_OUTPUT),
            "jejune_doc_C": ("skipped", "no DockerContext", ""),
        },
    )
    json_file = tmp_path / "verdict.json"
    result = invoke(
        click_cont_comp_converters.converters_test,
        application,
        "--json-file",
        str(json_file),
    )
    assert result.exit_code == 1
    assert "jejune_doc_B" in result.output
    assert "1 unchanged  1 changed  0 build-failed  0 image-not-found  1 skipped" in (
        result.output
    )
    written = json.loads(json_file.read_text())
    assert written["exit_status"] == 1
    assert written["result"] == "validated"
    assert written["counts"]["changed"] == 1
    assert written["catalog_entries"] == 3
    unchanged, changed, skipped = written["documents"]
    assert unchanged["sources"] == {"document": "root:/x", "pdf_to_markdown": "root:/y"}
    assert changed["failed_tests"] == ["tests/test_reference.py::test_page_3"]
    assert Path(changed["output_file"]).read_text().startswith("FAILED")
    assert skipped["skipped_reason"] == "no DockerContext"
    assert skipped["sources"] is None


def test_without_json_file_nothing_is_written(tmp_path):
    application = FakeApplication(
        tmp_path, tmp_path, {"jejune_doc_A": ("unchanged", "tests passed", "")}
    )
    result = invoke(click_cont_comp_converters.converters_test, application)
    assert result.exit_code == 0
    assert list(tmp_path.glob("*.json")) == []


def test_validate_refuses_a_book_strictly_behind_and_builds_nothing(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(
        RepositoryRelation, "between", lambda work, remote: RepositoryRelation.BEHIND
    )
    application = FakeApplication(
        tmp_path, tmp_path, {"jejune_doc_A": ("unchanged", "tests passed", "")}
    )
    json_file = tmp_path / "verdict.json"
    result = invoke(
        click_cont_comp_converters.converters_validate,
        application,
        "--json-file",
        str(json_file),
    )
    assert result.exit_code == 2
    assert application.tests_run == []
    written = json.loads(json_file.read_text())
    assert written["result"] == "refused"
    assert written["exit_status"] == 2
    assert written["documents"] == []
    assert written["coverage"] == {"entries_without_verdict": ["jejune_doc_A"]}
    assert written["preconditions"][0]["kind"] == ConverterGate.BEHIND
    assert application.snapshot_relations == {
        "jejune_doc_A": "behind",
        "pdf-to-markdown": "behind",
    }


@pytest.mark.parametrize(
    "relation", [RepositoryRelation.AHEAD, RepositoryRelation.DIVERGED]
)
def test_validate_tests_an_ahead_or_diverged_book_without_cache(
    tmp_path, monkeypatch, relation
):
    monkeypatch.setattr(RepositoryRelation, "between", lambda work, remote: relation)
    application = FakeApplication(
        tmp_path, tmp_path, {"jejune_doc_A": ("unchanged", "tests passed", "")}
    )
    json_file = tmp_path / "verdict.json"
    result = invoke(
        click_cont_comp_converters.converters_validate,
        application,
        "--json-file",
        str(json_file),
    )
    assert result.exit_code == 0, result.output
    # run_converter_test(repo_dir, name, catalog_file, root_dir, no_cache, ...)
    assert application.tests_run[0][1][2] is True
    assert application.synced == ["jejune_doc_A", "pdf-to-markdown"]
    written = json.loads(json_file.read_text())
    assert written["result"] == "validated"
    assert written["options"]["no_cache"] is True
    assert application.snapshot_relations == {
        "jejune_doc_A": relation,
        "pdf-to-markdown": relation,
    }


def test_validate_records_a_book_cloned_in_tmp(tmp_path, monkeypatch):
    monkeypatch.setattr(
        RepositoryRelation, "between", lambda work, remote: RepositoryRelation.IN_SYNC
    )
    application = FakeApplication(
        tmp_path,
        tmp_path,
        {"jejune_doc_A": ("unchanged", "tests passed", "")},
        sync_status="cloned",
    )
    json_file = tmp_path / "verdict.json"
    result = invoke(
        click_cont_comp_converters.converters_validate,
        application,
        "--json-file",
        str(json_file),
    )
    assert result.exit_code == 0, result.output
    findings = json.loads(json_file.read_text())["preconditions"]
    assert [
        (finding["kind"], finding["repository"], finding["refusal"])
        for finding in findings
    ] == [
        (ConverterGate.CLONED, "jejune_doc_A", False),
        (ConverterGate.CLONED, "pdf-to-markdown", False),
    ]


def test_validate_refuses_when_the_root_dir_is_unset(tmp_path):
    application = FakeApplication(
        tmp_path, None, {"jejune_doc_A": ("unchanged", "tests passed", "")}
    )
    json_file = tmp_path / "verdict.json"
    result = invoke(
        click_cont_comp_converters.converters_validate,
        application,
        "--json-file",
        str(json_file),
    )
    assert result.exit_code == 2
    assert application.synced == []
    written = json.loads(json_file.read_text())
    assert written["preconditions"][0]["kind"] == ConverterGate.ROOT_DIR_UNSET
    assert written["ecosystem"]["root_dir"] is None


def test_validate_fetches_the_history_of_a_private_book_with_its_access_key(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(
        RepositoryRelation, "between", lambda work, remote: RepositoryRelation.IN_SYNC
    )
    application = FakeApplication(
        tmp_path, tmp_path, {"jejune_doc_A": ("unchanged", "tests passed", "")}
    )
    result = invoke(click_cont_comp_converters.converters_validate, application)
    assert result.exit_code == 0, result.output
    assert application.unshallowed == [
        ("jejune_doc_A", "jejune_doc_A.access_keys"),
        ("pdf-to-markdown", None),
    ]


def test_validate_records_the_relation_of_the_component_and_never_refuses_on_it(
    tmp_path, monkeypatch
):
    """The book is in sync, the component is behind: the validation goes on."""

    def relation_of(work_clone, remote_clone):
        if work_clone.name == "pdf-to-markdown":
            return RepositoryRelation.BEHIND
        return RepositoryRelation.IN_SYNC

    monkeypatch.setattr(RepositoryRelation, "between", relation_of)
    application = FakeApplication(
        tmp_path, tmp_path, {"jejune_doc_A": ("unchanged", "tests passed", "")}
    )
    json_file = tmp_path / "verdict.json"
    result = invoke(
        click_cont_comp_converters.converters_validate,
        application,
        "--json-file",
        str(json_file),
    )
    assert result.exit_code == 0, result.output
    assert application.synced == ["jejune_doc_A", "pdf-to-markdown"]
    written = json.loads(json_file.read_text())
    assert written["result"] == "validated"
    assert all(not finding["refusal"] for finding in written["preconditions"])
    assert application.snapshot_relations == {
        "jejune_doc_A": RepositoryRelation.IN_SYNC,
        "pdf-to-markdown": RepositoryRelation.BEHIND,
    }


def test_validate_clones_nothing_for_a_component_outside_the_root_dir(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(
        RepositoryRelation, "between", lambda work, remote: RepositoryRelation.IN_SYNC
    )
    application = FakeApplication(
        tmp_path,
        tmp_path,
        {"jejune_doc_A": ("unchanged", "tests passed", "")},
        component_tier="tmp",
    )
    result = invoke(click_cont_comp_converters.converters_validate, application)
    assert result.exit_code == 0, result.output
    assert application.synced == ["jejune_doc_A"]
    assert application.snapshot_relations == {"jejune_doc_A": "in-sync"}


def test_validate_only_notes_a_component_that_cannot_be_compared(tmp_path, monkeypatch):
    monkeypatch.setattr(
        RepositoryRelation, "between", lambda work, remote: RepositoryRelation.IN_SYNC
    )
    application = FakeApplication(
        tmp_path,
        tmp_path,
        {"jejune_doc_A": ("unchanged", "tests passed", "")},
        sync_status="failed",
    )
    json_file = tmp_path / "verdict.json"
    result = invoke(
        click_cont_comp_converters.converters_validate,
        application,
        "--json-file",
        str(json_file),
    )
    assert result.exit_code == 2, result.output
    findings = json.loads(json_file.read_text())["preconditions"]
    refusals = {finding["repository"]: finding["refusal"] for finding in findings}
    assert refusals == {"jejune_doc_A": True, "pdf-to-markdown": False}
