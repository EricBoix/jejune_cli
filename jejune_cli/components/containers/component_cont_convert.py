"""convert containerized component."""

import json
import os
import re
import subprocess
from pathlib import Path

from jejune_cli.core._package_paths import CatalogConfig, PdfToMarkdownConfig
from jejune_cli.core.component_containerized import ContComp
from jejune_cli.core.configuration import Configuration
from jejune_cli.core.configuration_entry import ConfigurationEntry
from jejune_cli.core.containerized_context import ContainerizedContext
from jejune_cli.components.containers.converter_commits import ConverterCommits
from jejune_cli.components.containers.converter_image_name import ConverterImageName
from jejune_cli.components.containers.converter_sources import (
    ConverterSource,
    ConverterSources,
)


class CompConvert(ContComp):
    # pdf-to-markdown writes the html comments of the converter (page markers,
    # markdownlint guards, converter notes) when set to 1 (see
    # pdf_to_markdown.DebugComments.ENV_VAR): off unless opted in.
    DEBUG_COMMENTS_VARIABLE = "PDF_TO_MARKDOWN_DEBUG_COMMENTS"

    def __init__(
        self,
        pypi_server,
        git_access,
        ecosystem,
        context: ContainerizedContext | None = None,
    ) -> None:
        super().__init__(
            name="convert",
            image_name="jejune-convert",
            dependencies=[pypi_server, git_access],
            hint="run `jejune build` (or `jejune convert build`)",
            configuration=Configuration(
                ConfigurationEntry(
                    "CONVERT_DOC_DIR",
                    hint="set CONVERT_DOC_DIR in .jejune/env-config",
                    source_file=".jejune/env-config",
                    env_var_validator=self.validate_convert_dir,
                )
            ),
            context=context,
        )
        self.cli_name = self.name
        self._ecosystem = ecosystem
        # The Convert/main.py of a document uses pdf-to-markdown: it is a repository
        # of the ecosystem as soon as the document offers such a main.py
        ecosystem.register_repository(
            self.name,
            PdfToMarkdownConfig.REPO_NAME,
            when=self.offers_converter_main,
        )

    @property
    def image_name(self) -> str:
        """The image of the document of CONVERT_DOC_DIR (it depends on that variable,
        which may be set after the construction of the component)."""
        return CompConvert._image_tag()

    @image_name.setter
    def image_name(self, _value: str) -> None:
        # ContComp.__init__ assigns the placeholder it was given: the image name is
        # always computed from CONVERT_DOC_DIR
        pass

    def converter_image_owner(self) -> str:
        return ConverterImageName.DOCUMENT_OWNER

    def handles_document(self, slug: str) -> bool:
        """Only the document of CONVERT_DOC_DIR has its converter image built here."""
        return slug == ConverterImageName.slug(CompConvert._document_name())

    def offers_converter_main(self) -> bool:
        """True when the document of CONVERT_DOC_DIR has a Convert/main.py."""
        doc_dir = CompConvert._doc_dir()
        if not doc_dir:
            return False
        base = doc_dir.parent.parent if doc_dir.is_file() else doc_dir
        return (base / "Convert" / "main.py").is_file()

    # What the converter image of a document is built from, in its Convert/ directory:
    # a change of one of these files is not in an image built before it
    CONVERTER_SOURCE_PATTERNS = ("*.py", "uv.lock", "pyproject.toml")

    def sources_newer_than_image(self, image: str) -> list[Path]:
        """The files of the local document that changed since *image* was built:
        the converter it holds is out of date as for them. Empty when the document
        has no local Convert/ directory, or when the image cannot be inspected."""
        doc_dir = CompConvert._doc_dir()
        if not doc_dir:
            return []
        base = doc_dir.parent.parent if doc_dir.is_file() else doc_dir
        converter_directory = base / "Convert"
        created = ConverterCommits.image_created(image)
        if created is None or not converter_directory.is_dir():
            return []
        return sorted(
            source
            for pattern in self.CONVERTER_SOURCE_PATTERNS
            for source in converter_directory.glob(pattern)
            if source.stat().st_mtime > created.timestamp()
        )

    # `git clone` options (some taking a value, e.g. `--depth 1`) precede the URL
    _GIT_CLONE_URL = re.compile(
        r"\bclone(?:\s+(?!https?://)\S+)*\s+(https?://[^\s'\"\\]+)"
    )

    @classmethod
    def dockerfile_git_urls(cls, dockerfile: Path) -> list[str]:
        """Return the URLs of the `git clone` commands found in *dockerfile*."""
        urls: list[str] = []
        for line in dockerfile.read_text().splitlines():
            if line.lstrip().startswith("#"):
                continue
            urls.extend(cls._GIT_CLONE_URL.findall(line))
        return urls

    def repository_urls(self) -> list[str]:
        """Return the `git clone` URLs of the Dockerfile of CONVERT_DOC_DIR."""
        doc_dir = CompConvert._doc_dir()
        if not doc_dir:
            return []
        dockerfile = (
            doc_dir if doc_dir.is_file() else doc_dir / "DockerContext" / "Dockerfile"
        )
        return self.dockerfile_git_urls(dockerfile) if dockerfile.is_file() else []

    def build(
        self,
        no_cache: bool = False,
        token_file: Path | str | None = None,
        local_documents: bool = True,
        local_pdf_to_markdown: bool = False,
    ) -> None:
        status, message, hint = self.configuration.check()
        if status != "ok":
            raise ValueError(
                f"Cannot build the converter image, configuration is {status}: "
                f"{message}" + (f"\nHint: {hint}" if hint else "")
            )
        doc_dir = CompConvert._doc_dir()
        if not doc_dir:
            raise ValueError(
                "CONVERT_DOC_DIR is not set.\n"
                "Hint: set CONVERT_DOC_DIR in .jejune/env-config (the sources "
                "of the document are needed to build the image)."
            )
        if doc_dir.is_file():
            dockerfile = doc_dir.resolve()
            context = dockerfile.parent.parent
            if not dockerfile.exists():
                raise ValueError(f"Dockerfile not found at {dockerfile}")
        else:
            ctx = doc_dir / "DockerContext"
            if not ctx.is_dir():
                raise ValueError(f"DockerContext not found at {ctx}")
            dockerfile, context = ctx / "Dockerfile", ctx
        image_name = CompConvert._image_tag(local_documents, local_pdf_to_markdown)
        # The local document is the one of CONVERT_DOC_DIR
        document = (
            ConverterSource("cwd", context if doc_dir.is_file() else context.parent)
            if local_documents
            else ConverterSource()
        )
        pdf_to_markdown = (
            ConverterSources.locate_pdf_to_markdown(
                self._ecosystem, self._ecosystem.resolve_dirs()
            )
            if local_pdf_to_markdown
            else ConverterSource()
        )
        ConverterSources.build_image(
            self._context.git_access,
            image_name=image_name,
            dockerfile=dockerfile,
            context_dir=context,
            document=document,
            document_urls=self.dockerfile_git_urls(dockerfile),
            pdf_to_markdown=pdf_to_markdown,
            token_file=token_file,
            no_cache=no_cache,
        )

    @staticmethod
    def container_arguments(
        image: str,
        output_directory: Path | None = None,
        test: bool = False,
        warnings: bool = False,
        debug: bool = False,
        extra_args: tuple[str, ...] = (),
        with_debug_comments: bool = False,
    ) -> list[str]:
        """The `docker run` command of the converter *image*: the pytest run with
        *test*, else the conversion writing in *output_directory* (mounted as
        /output). *warnings* and *debug* are the options of Convert/main.py (debug
        implies warnings there). *with_debug_comments* makes the converter write
        its html comments (page markers, markdownlint guards, converter notes) in
        the markdown it converts, or compares with the reference when *test*."""
        environment_options = (
            ["-e", f"{CompConvert.DEBUG_COMMENTS_VARIABLE}=1"]
            if with_debug_comments
            else []
        )
        if test:
            return [
                "docker",
                "run",
                "--rm",
                *environment_options,
                image,
                "--test",
                *extra_args,
            ]
        if output_directory is None:
            raise ValueError("output_directory is required to convert")
        return [
            "docker",
            "run",
            "--rm",
            *environment_options,
            "-v",
            f"{output_directory}:/output",
            image,
            "--output_directory",
            "/output",
            *(["--warnings"] if warnings else []),
            *(["--debug"] if debug else []),
            *extra_args,
        ]

    @classmethod
    def run_container(
        cls,
        image: str,
        output_directory: Path | None = None,
        test: bool = False,
        warnings: bool = False,
        debug: bool = False,
        extra_args: tuple[str, ...] = (),
        capture: bool = False,
        with_debug_comments: bool = False,
    ) -> subprocess.CompletedProcess:
        """Run the converter *image* (see container_arguments): its output streams
        to the terminal, or is captured with *capture*."""
        if output_directory is not None:
            output_directory.mkdir(parents=True, exist_ok=True)
        return subprocess.run(
            cls.container_arguments(
                image,
                output_directory,
                test,
                warnings,
                debug,
                extra_args,
                with_debug_comments,
            ),
            capture_output=capture,
            text=capture,
        )

    @staticmethod
    def rules_arguments(image: str) -> list[str]:
        """The `docker run` command that makes the converter *image* print the
        typographic rules of its document (JSON), instead of converting."""
        return ["docker", "run", "--rm", image, "--rules"]

    @classmethod
    def read_rules(cls, image: str) -> list[dict]:
        """The typographic rules of the document of the converter *image*, as the
        converter lists them (one dict per rule: slug, origin, kind, implicit,
        status, statement). Raises a ValueError when the image cannot list them
        (an image built from a pdf-to-markdown that does not know the option)."""
        result = subprocess.run(
            cls.rules_arguments(image), capture_output=True, text=True
        )
        if result.returncode != 0:
            raise ValueError(
                f"The converter image {image!r} could not list its rules (exit "
                f"code {result.returncode}). Its pdf-to-markdown may be too old: "
                f"bump the lock of the document and run `jejune convert build`.\n"
                f"{result.stderr.strip()[-500:]}"
            )
        try:
            return json.loads(result.stdout)
        except json.JSONDecodeError as error:
            raise ValueError(
                f"The converter image {image!r} did not answer with a list of "
                f"rules: {result.stdout[:200]!r}"
            ) from error

    @staticmethod
    def _last_line(error_output: str, length: int = 400) -> str:
        """The last line of what a failed converter wrote on its error output (the
        exception that stopped it), cut to *length* characters."""
        lines = error_output.strip().splitlines()
        return lines[-1][:length] if lines else ""

    @staticmethod
    def recommendation_arguments(image: str, slug: str) -> list[str]:
        """The `docker run` command that makes the converter *image* convert its
        document and print (JSON) what the conversion says about the typographic
        rule *slug*, instead of writing the markdown."""
        return ["docker", "run", "--rm", image, "--rule-recommendation", slug]

    @classmethod
    def read_recommendation(cls, image: str, slug: str) -> dict:
        """The evidence that the conversion of the document of the converter
        *image* gives about the rule *slug*, as the converter prints it (see
        pdf-to-markdown, RuleRecommendation). The conversion takes as long as a
        conversion does. Raises a ValueError when the image cannot give it."""
        result = subprocess.run(
            cls.recommendation_arguments(image, slug),
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            raise ValueError(
                f"The converter image {image!r} could not give the recommendation "
                f"about {slug!r} (exit code {result.returncode}). If the option is "
                f"unknown, its pdf-to-markdown is too old: bump the lock of the "
                f"document and run `jejune convert build`.\n"
                f"{cls._last_line(result.stderr)}"
            )
        try:
            return json.loads(result.stdout)
        except json.JSONDecodeError as error:
            raise ValueError(
                f"The converter image {image!r} did not answer with a recommendation: "
                f"{result.stdout[:200]!r}"
            ) from error

    def check(self) -> tuple[str, str]:
        if self.configuration.check()[0] != "ok":
            return "ok", ""
        built, msg = self.image_built()
        return ("ok", "") if built else ("error", msg)

    @staticmethod
    def validate_convert_dir(val: str) -> tuple[str, str]:
        path = Path(val)
        if path.is_file():
            if not path.exists():
                return "error", f"Dockerfile not found at {path.resolve()}"
            return "ok", ""
        ctx = path / "DockerContext"
        if not ctx.is_dir():
            return "error", f"DockerContext not found at {ctx}"
        return "ok", ""

    @staticmethod
    def _doc_dir() -> Path | None:
        val = os.environ.get("CONVERT_DOC_DIR")
        return Path(val) if val else None

    @staticmethod
    def _document_name() -> str:
        """The name of the document directory of CONVERT_DOC_DIR (empty when unset)."""
        doc_dir = CompConvert._doc_dir()
        if not doc_dir:
            return ""
        return (
            doc_dir.resolve().parent.parent if doc_dir.is_file() else doc_dir.resolve()
        ).name

    @staticmethod
    def _image_tag(
        local_documents: bool = True, local_pdf_to_markdown: bool = False
    ) -> str:
        return ConverterImageName.build(
            ConverterImageName.DOCUMENT_OWNER,
            CompConvert._document_name(),
            local_documents,
            local_pdf_to_markdown,
        )

    def is_built(
        self, local_documents: bool | None = None, local_pdf_to_markdown: bool = False
    ) -> bool:
        """True when the image of the document is built. Without *local_documents*,
        an image built from local sources is as built as the default one."""
        if local_documents is not None:
            return self._context.docker.image_exists(
                CompConvert._image_tag(local_documents, local_pdf_to_markdown)
            )
        return any(
            self._context.docker.image_exists(variant)
            for variant in self.image_variants()
        )

    def image_variants(self) -> list[str]:
        """Every image name of the document of CONVERT_DOC_DIR, whatever its sources."""
        return ConverterImageName.variants(
            ConverterImageName.DOCUMENT_OWNER, CompConvert._document_name()
        )

    def image_built(self) -> tuple[bool, str]:
        return (True, "ok") if self.is_built() else (False, "not built")

    def is_relevant(self, cwd: Path) -> bool:
        """True when the convert command should be visible in the CLI help."""
        return (
            self.configuration.check()[0] == "ok"
            or (cwd / CatalogConfig.REFERENCE_CATALOG).exists()
        )
