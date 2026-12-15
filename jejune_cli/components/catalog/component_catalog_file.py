"""Reading a catalog.yaml: the one place that knows its `documents` layout."""

import os
from pathlib import Path

import yaml

from jejune_cli.components.catalog.component_catalog_document import CatalogDocument


class CatalogFile:
    """A catalog.yaml: `documents`, a list of mappings."""

    PATH_ENV_VAR = "JEJUNE_CATALOG"
    DEFAULT_FILE_NAME = "catalog.yaml"

    @classmethod
    def resolve_path(cls, catalog_option: Path | str | None = None) -> Path:
        """The catalog to use: explicit, else JEJUNE_CATALOG, else ./catalog.yaml."""
        return Path(
            catalog_option
            or os.environ.get(cls.PATH_ENV_VAR)
            or Path.cwd() / cls.DEFAULT_FILE_NAME
        )

    # Optional sibling of the catalog, to be gitignored: it holds the entries
    # (typically private repositories) that must not be published.
    PRIVATE_FILE_NAME = "catalog-private.yaml"

    @classmethod
    def private_sibling(cls, path: Path) -> Path | None:
        """The catalog-private.yaml next to *path*; None when there is none."""
        sibling = path.parent / cls.PRIVATE_FILE_NAME
        if sibling == path or not sibling.is_file():
            return None
        return sibling

    def __init__(self, path: Path) -> None:
        self._path = path

    def source_paths(self) -> list[Path]:
        """The files making the catalog: the catalog, then its private sibling."""
        private_path = self.private_sibling(self._path)
        return [self._path] + ([private_path] if private_path else [])

    @staticmethod
    def _read_documents(path: Path) -> list:
        try:
            data = yaml.safe_load(path.read_text()) or {}
        except yaml.YAMLError as exc:
            raise ValueError(f"invalid YAML: {exc}") from exc
        documents = data.get("documents") if isinstance(data, dict) else None
        if not isinstance(documents, list):
            raise ValueError("no `documents` list")
        return documents

    def raw_documents(self) -> list:
        """The items of `documents`, as written, of the catalog followed by those
        of its private sibling; ValueError when unreadable or when a name is
        used twice."""
        documents: list = []
        origins: dict[str, Path] = {}
        for path in self.source_paths():
            for item in self._read_documents(path):
                name = item.get("name") if isinstance(item, dict) else None
                if name in origins:
                    raise ValueError(
                        f"duplicate name `{name}` in {origins[name].name} "
                        f"and {path.name}"
                    )
                if name:
                    origins[name] = path
                documents.append(item)
        return documents

    def documents(self) -> list[CatalogDocument]:
        """The well-formed documents (with a `name` and a `url`)."""
        return [
            document
            for document in map(CatalogDocument.from_mapping, self.raw_documents())
            if document is not None
        ]

    def document(self, name: str) -> CatalogDocument | None:
        """The well-formed document called *name*; None when absent or unreadable."""
        try:
            documents = self.documents()
        except ValueError:
            return None
        return next((item for item in documents if item.name == name), None)

    def names(self) -> list[str]:
        """Names of the entries having one, whether or not they have a `url`."""
        return [
            item["name"]
            for item in self.raw_documents()
            if isinstance(item, dict) and item.get("name")
        ]

    def private_documents(self) -> list[CatalogDocument]:
        return [document for document in self.documents() if document.is_private]

    def token_files(self) -> dict[str, str]:
        """Token file of every private document having one, by name.

        An unreadable catalog yields no token file at all.
        """
        try:
            private_documents = self.private_documents()
        except ValueError:
            return {}
        return {
            document.name: document.token_file
            for document in private_documents
            if document.token_file
        }
