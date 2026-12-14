"""What `converters validate` checks in the ecosystem before it builds anything."""

from dataclasses import dataclass, field

from jejune_cli.components.catalog.component_catalog_document import CatalogDocument
from jejune_cli.components.containers.repository_relation import RepositoryRelation


@dataclass
class GateResult:
    """The findings of the gate (`refusal` tells which ones stop the validation) and,
    by book name, where the clone of the user stands relative to its remote."""

    findings: list[dict] = field(default_factory=list)
    relations: dict[str, str] = field(default_factory=dict)

    @property
    def refused(self) -> bool:
        return any(finding["refusal"] for finding in self.findings)

    def add(
        self, kind: str, repository: str | None, detail: str, refusal: bool
    ) -> None:
        self.findings.append(
            {
                "kind": kind,
                "repository": repository,
                "detail": detail,
                "refusal": refusal,
            }
        )


class ConverterGate:
    """The books of a selection are tested where the user works on them
    (JEJUNE_ROOT_DIR, never written here), else in .jejune/tmp (managed: cloned
    when missing, aligned on the remote HEAD otherwise).

    A book of JEJUNE_ROOT_DIR strictly behind its remote refuses the validation;
    ahead, diverged and dirty are valid situations, only recorded."""

    ROOT_DIR_UNSET = "root_dir_unset"
    SYNC_FAILED = "sync_failed"
    CLONED = "cloned"
    REALIGNED = "realigned"
    BEHIND = "behind"
    MALFORMED_ENTRY = "malformed_entry"

    def __init__(self, ecosystem, updater) -> None:
        self._ecosystem = ecosystem
        self._updater = updater

    def check(self, selection) -> GateResult:
        result = GateResult()
        directories = selection.directories
        if directories.root_dir is None:
            result.add(
                self.ROOT_DIR_UNSET,
                None,
                "JEJUNE_ROOT_DIR is not set: nothing to validate there",
                True,
            )
            return result
        for mapping in selection.documents:
            entry = CatalogDocument.from_mapping(mapping)
            if entry is None:
                result.add(
                    self.MALFORMED_ENTRY,
                    None,
                    f"catalog entry without a `name` or a `url`: {mapping!r}",
                    True,
                )
                continue
            self.check_book(entry, directories, result)
        return result

    def check_book(self, entry, directories, result: GateResult) -> None:
        relation = self.relate(entry, directories, result, failure_refuses=True)
        if relation == RepositoryRelation.BEHIND:
            result.add(
                self.BEHIND,
                entry.name,
                "behind its remote: pull it in JEJUNE_ROOT_DIR, then validate again",
                True,
            )

    def check_component(
        self, name: str, url: str, directories, result: GateResult
    ) -> None:
        """Record where the component under test (public repository *url*) stands
        relative to its remote, when it is in JEJUNE_ROOT_DIR. It is the code under
        test: whatever the relation (behind included) or a failure to compare, it
        never refuses the validation. Nothing is cloned when the component is not in
        JEJUNE_ROOT_DIR: there is nothing to compare."""
        if directories.root_dir is None:
            return
        if self._ecosystem.locate(name, directories).tier != "root":
            return
        self.relate(
            CatalogDocument(name=name, url=url),
            directories,
            result,
            failure_refuses=False,
        )

    def relate(
        self, entry, directories, result: GateResult, failure_refuses: bool
    ) -> str | None:
        """Clone or align *entry* in .jejune/tmp, then record in *result* how its
        clone of JEJUNE_ROOT_DIR stands relative to it. Returns that relation (None
        when the sync failed or the clone is not in JEJUNE_ROOT_DIR)."""
        work_location = self._ecosystem.locate(entry.name, directories)
        outcome = self._updater.sync_tmp_clone(entry, directories)
        if outcome.status == "failed":
            result.add(self.SYNC_FAILED, entry.name, outcome.message, failure_refuses)
            return None
        if outcome.status == "cloned":
            result.add(self.CLONED, entry.name, "cloned in .jejune/tmp", False)
        elif outcome.status == "updated":
            result.add(self.REALIGNED, entry.name, "aligned on the remote HEAD", False)
        if work_location.tier != "root":
            return None
        tmp_clone = self._ecosystem.resolve_dirs().tmp_dir / entry.name
        # The entry holds the access key of a private book once sync_tmp_clone ran
        self._ecosystem.unshallow(tmp_clone, entry.effective_token_file)
        relation = RepositoryRelation.between(work_location.local_path, tmp_clone)
        result.relations[entry.name] = relation
        return relation
