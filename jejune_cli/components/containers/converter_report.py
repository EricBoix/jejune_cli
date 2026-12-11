"""The verdict of a test of the converters against a catalog, as one JSON document."""

import json
import re
from dataclasses import dataclass
from pathlib import Path


@dataclass
class DocumentVerdict:
    """What the test of the converter of one catalog document says."""

    name: str
    outcome: str
    detail: str
    location: str
    sources: dict[str, str] | None = None
    output: str = ""


class ConverterReport:
    """The documents tested, the ecosystem they were tested in and the options of
    the run: `to_dict` is the JSON document of `--json-file`."""

    SCHEMA_VERSION = 1
    OUTCOMES = ("unchanged", "changed", "build_failed", "image_not_found", "skipped")
    FAILING_OUTCOMES = ("changed", "build_failed", "image_not_found")
    OUTCOME_SPELLING = {
        "build_failed": "build-failed",
        "image_not_found": "image-not-found",
    }
    NO_CONVERTER_REASON = "no DockerContext"
    VALIDATED = "validated"
    REFUSED = "refused"
    EXIT_STATUS_FAILING = 1
    EXIT_STATUS_REFUSED = 2
    OUTPUT_TAIL_LINES = 20
    FAILED_TEST_PATTERN = re.compile(r"^FAILED\s+(\S+)", re.MULTILINE)

    def __init__(
        self, options: dict, ecosystem: dict, catalog_entries: list[str]
    ) -> None:
        self.options = options
        self.ecosystem = ecosystem
        self.catalog_entries = catalog_entries
        self.documents: list[DocumentVerdict] = []
        self.preconditions: list[dict] | None = None
        self.result = self.VALIDATED

    @classmethod
    def spelling(cls, outcome: str) -> str:
        """*outcome* as displayed (and written in the JSON document)."""
        return cls.OUTCOME_SPELLING.get(outcome, outcome)

    @classmethod
    def failed_tests(cls, output: str) -> list[str]:
        """Best effort: the node ids of the `FAILED ...` lines of a pytest summary
        (nothing when the output has none: never guessed)."""
        return cls.FAILED_TEST_PATTERN.findall(output)

    def refuse(self, preconditions: list[dict]) -> None:
        self.result = self.REFUSED
        self.preconditions = preconditions

    def counts(self) -> dict[str, int]:
        counts = {outcome: 0 for outcome in self.OUTCOMES}
        for document in self.documents:
            counts[document.outcome] += 1
        return counts

    def entries_without_verdict(self) -> list[str]:
        tested = {document.name for document in self.documents}
        return [name for name in self.catalog_entries if name not in tested]

    def exit_status(self) -> int:
        if self.result == self.REFUSED:
            return self.EXIT_STATUS_REFUSED
        counts = self.counts()
        if any(counts[outcome] for outcome in self.FAILING_OUTCOMES):
            return self.EXIT_STATUS_FAILING
        return 0

    @classmethod
    def skipped_reason(cls, document: DocumentVerdict) -> str | None:
        return document.detail if document.outcome == "skipped" else None

    def output_directory(self, json_file: Path) -> Path:
        return json_file.with_name(f"{json_file.stem}.output")

    def has_output_file(self, document: DocumentVerdict) -> bool:
        """The output of a document is kept in a file when its tests failed."""
        return document.outcome == "changed" and bool(document.output)

    def document_dict(self, document: DocumentVerdict, json_file: Path) -> dict:
        output_file = (
            self.output_directory(json_file) / f"{document.name}.txt"
            if self.has_output_file(document)
            else None
        )
        tail = document.output.splitlines()[-self.OUTPUT_TAIL_LINES :]
        return {
            "name": document.name,
            "outcome": self.spelling(document.outcome),
            "detail": document.detail,
            "skipped_reason": self.skipped_reason(document),
            "repository": document.name,
            "location": document.location,
            "sources": document.sources,
            "output_file": str(output_file) if output_file else None,
            "output_tail": tail if output_file else [],
            "failed_tests": self.failed_tests(document.output) if output_file else [],
        }

    def to_dict(self, json_file: Path) -> dict:
        report = {
            "schema_version": self.SCHEMA_VERSION,
            "result": self.result,
            "options": self.options,
            "ecosystem": self.ecosystem,
            "catalog_entries": len(self.catalog_entries),
            "documents": [
                self.document_dict(document, json_file) for document in self.documents
            ],
            "counts": {
                self.spelling(outcome): count
                for outcome, count in self.counts().items()
            },
            "coverage": {"entries_without_verdict": self.entries_without_verdict()},
            "exit_status": self.exit_status(),
        }
        if self.preconditions is not None:
            report["preconditions"] = self.preconditions
        return report

    def write(self, json_file: Path) -> None:
        """Write the JSON document in *json_file* and, next to it, the output of the
        documents whose tests failed (see `output_directory`)."""
        json_file.parent.mkdir(parents=True, exist_ok=True)
        for document in self.documents:
            if self.has_output_file(document):
                directory = self.output_directory(json_file)
                directory.mkdir(parents=True, exist_ok=True)
                (directory / f"{document.name}.txt").write_text(document.output + "\n")
        json_file.write_text(
            json.dumps(self.to_dict(json_file), indent=2, ensure_ascii=False) + "\n"
        )
