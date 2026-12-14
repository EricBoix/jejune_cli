"""converters click group — catalog-aware multi-repo converter commands.

The options of its commands carry the names and the meaning of the ones of the
`convert` commands (single document): `converters` loops over the documents of a
catalog.
"""

import sys
from pathlib import Path

import click

from jejune_cli.components.catalog.component_catalog_file import CatalogFile
from jejune_cli.components.containers.converter_gate import ConverterGate
from jejune_cli.components.containers.converter_report import (
    ConverterReport,
    DocumentVerdict,
)
from jejune_cli.core._package_paths import CatalogConfig, PdfToMarkdownConfig
from jejune_cli.core.app_context import AppContext


class ConvertersOptions:
    """The click options shared by the commands of the converters group."""

    @staticmethod
    def catalog_selection(command):
        for option in reversed(
            (
                click.argument(
                    "document_name", required=False, default=None, metavar="[NAME]"
                ),
                click.option(
                    "--catalog",
                    "catalog_file",
                    default=None,
                    type=click.Path(),
                    help="Catalog file (default: $JEJUNE_CATALOG or ./catalog.yaml).",
                ),
                click.option(
                    "--root-dir",
                    envvar=CatalogConfig.ROOT_DIR_ENV_VAR,
                    default=None,
                    type=click.Path(),
                    help="Directory holding jejune_doc_* clones (default: $JEJUNE_ROOT_DIR).",
                ),
                click.option(
                    "--repo", default=None, help="Restrict to one repository (by name)."
                ),
            )
        ):
            command = option(command)
        return command

    @staticmethod
    def local_sources(command):
        for option in reversed(
            (
                click.option(
                    "--no-local-document",
                    is_flag=True,
                    default=False,
                    help="Use the images with the documents cloned from GitHub (instead "
                    "of copying the local jejune_doc_* clones).",
                ),
                click.option(
                    "--local-pdf-to-markdown",
                    is_flag=True,
                    default=False,
                    help="Use the images with the local pdf-to-markdown (instead of "
                    "the uv.lock version).",
                ),
            )
        ):
            command = option(command)
        return command

    @staticmethod
    def sources(command):
        command = ConvertersOptions.local_sources(command)
        return click.option(
            "--no-cache",
            is_flag=True,
            default=False,
            help="Bypass Docker layer cache.",
        )(command)

    @staticmethod
    def json_file(command):
        return click.option(
            "--json-file",
            "json_file",
            default=None,
            type=click.Path(dir_okay=False),
            help="Write the verdict as a JSON document in this file (the output of "
            "each failed document next to it, in <name>.output/). The terminal output "
            "is unchanged.",
        )(command)


@click.group(short_help="Catalog converter image operations")
def converters():
    """Build, run and test converter images for all catalog documents."""


@click.command("build")
@ConvertersOptions.catalog_selection
@ConvertersOptions.sources
def converters_build(
    document_name,
    catalog_file,
    root_dir,
    repo,
    no_cache,
    no_local_document,
    local_pdf_to_markdown,
):
    """Build converter images for all catalog documents.

    An optional NAME restricts the run to a single repository (by name).

    By default an image copies its document from the local clone (the uncommitted
    changes included) and uses the pdf-to-markdown version locked in the uv.lock of
    the document. --no-local-document clones the document from GitHub instead;
    --local-pdf-to-markdown uses the local pdf-to-markdown. Local clones are searched
    in $JEJUNE_ROOT_DIR (or --root-dir), then in .jejune/tmp (a document or
    pdf-to-markdown is cloned there when found nowhere). The sources used are
    recorded as image labels, which `converters test` reports.
    """
    app = click.get_current_context().find_object(AppContext)
    converters_comp = app.component_registry.get("converters")
    converters_comp.build(
        no_cache,
        catalog_file,
        document_name or repo,
        root_dir,
        not no_local_document,
        local_pdf_to_markdown,
    )


class ConvertersTestRun:
    """One run of the converter tests over the documents of a catalog selection:
    prints the verdict of each document and collects them in a ConverterReport."""

    COLORS = {
        "unchanged": "green",
        "changed": "red",
        "build_failed": "red",
        "image_not_found": "red",
        "skipped": "yellow",
    }
    NAME_COLUMN_WIDTH = 42

    def __init__(
        self,
        document_name,
        catalog_file,
        root_dir,
        repo,
        no_cache,
        no_local_document,
        local_pdf_to_markdown,
        verbose,
        with_debug_comments,
    ) -> None:
        self.catalog_file = catalog_file
        self.root_dir = root_dir
        self.no_cache = no_cache
        self.local_documents = not no_local_document
        self.local_pdf_to_markdown = local_pdf_to_markdown
        self.verbose = verbose
        self.with_debug_comments = with_debug_comments
        self.app = click.get_current_context().find_object(AppContext)
        self.collection = self.app.component_registry.get("catalog").collection
        self.converters = self.app.component_registry.get("converters")
        self.ecosystem = self.app.component_registry.get("ecosystem")
        self.selection = self.collection.select(
            catalog_file, document_name or repo, root_dir
        )
        self.report = ConverterReport(
            options={
                "no_cache": no_cache,
                "local_document": self.local_documents,
                "local_pdf_to_markdown": local_pdf_to_markdown,
                "with_debug_comments": with_debug_comments,
            },
            ecosystem={},
            catalog_entries=[document["name"] for document in self.selection.documents],
        )

    def snapshot(self, relations: dict[str, str] | None = None) -> dict:
        """The ecosystem as `ecosystem status` shows it."""
        role = self.app.role_registry.detect_role()
        directories = self.selection.directories
        states = self.ecosystem.repository_states(
            self.app.role_registry.active_components(role), directories
        )
        doc_repos = (
            [self.ecosystem.cwd_doc_repo()]
            if self.app.role_registry.role_is_doc_steward_family(role)
            else self.ecosystem.discover_doc_repos(directories)
        )
        catalog_path = CatalogFile.resolve_path()
        token_files = (
            CatalogFile(catalog_path).token_files() if catalog_path.is_file() else {}
        )
        return self.ecosystem.snapshot(
            directories.root_dir, states, doc_repos, token_files, relations
        )

    def verdict(self, name, repo_dir, outcome, detail, output) -> DocumentVerdict:
        tier = self.ecosystem.locate(name, self.selection.directories).tier
        sources = None
        if outcome in ("unchanged", "changed"):
            image = self.converters.docker_image_name(
                repo_dir, self.local_documents, self.local_pdf_to_markdown
            )
            sources = self.converters.image_sources(image)
        return DocumentVerdict(
            name=name,
            outcome=outcome,
            detail=detail,
            location="local" if tier == "root" else "cloned",
            sources=sources,
            output=output,
        )

    def run(self, relations: dict[str, str] | None = None) -> ConverterReport:
        for name, _url, repo_dir in self.collection.iter_documents(
            self.selection.documents, self.selection.directories
        ):
            outcome, detail, verbose_output = self.converters.run_converter_test(
                repo_dir,
                name,
                self.catalog_file,
                self.root_dir,
                self.no_cache,
                self.local_documents,
                self.local_pdf_to_markdown,
                self.with_debug_comments,
            )
            self.report.documents.append(
                self.verdict(name, repo_dir, outcome, detail, verbose_output)
            )
            label = click.style(
                ConverterReport.spelling(outcome), fg=self.COLORS[outcome]
            )
            click.echo(f"  {name:<{self.NAME_COLUMN_WIDTH}}  {label}  {detail}")
            if self.verbose and verbose_output:
                for line in verbose_output.splitlines():
                    click.echo(f"    {line}")
        counts = self.report.counts()
        click.echo()
        click.echo(
            f"  {counts['unchanged']} unchanged  "
            f"{counts['changed']} changed  "
            f"{counts['build_failed']} build-failed  "
            f"{counts['image_not_found']} image-not-found  "
            f"{counts['skipped']} skipped"
        )
        self.report.ecosystem = self.snapshot(relations)
        return self.report

    def finish(self, json_file) -> None:
        """Write the JSON document (when asked) and exit with the status of the
        report when it is not 0."""
        if json_file:
            self.report.write(Path(json_file))
        status = self.report.exit_status()
        if status:
            sys.exit(status)


@click.command("test")
@ConvertersOptions.catalog_selection
@ConvertersOptions.sources
@ConvertersOptions.json_file
@click.option("--verbose", is_flag=True, default=False, help="Show full docker output.")
@click.option(
    "--with-debug-comments/--without-debug-comments",
    default=True,
    help="Run the converters with the html comments (page markers, markdownlint "
    "guards, converter notes), the references holding them. Default: with; "
    "--without-debug-comments compares with references that hold none.",
)
def converters_test(
    document_name,
    catalog_file,
    root_dir,
    repo,
    no_cache,
    no_local_document,
    local_pdf_to_markdown,
    json_file,
    verbose,
    with_debug_comments,
):
    """Build (when needed) and test converter containers for all catalog documents.

    An optional NAME restricts the run to a single repository (by name).

    For each document that has a DockerContext/, tests the converter image built
    with the selected sources (same options as `converters build`): the image is
    first built, as `converters build` does, when it does not exist yet (or with
    --no-cache). Then runs `docker run --test` (pytest vs. reference).

    \b
    unchanged       — tests pass (conversion matches reference)
    changed         — tests fail (conversion drift detected)
    build-failed    — image did not build
    image-not-found — image still absent after its build
    skipped         — no DockerContext in this repo

    --json-file PATH also writes the verdict as one JSON document: the options,
    the ecosystem (commit and state of every repository) the tests ran in, one
    entry per document, the counts and the exit status.
    """
    test_run = ConvertersTestRun(
        document_name,
        catalog_file,
        root_dir,
        repo,
        no_cache,
        no_local_document,
        local_pdf_to_markdown,
        verbose,
        with_debug_comments,
    )
    test_run.run()
    test_run.finish(json_file)


@click.command("validate")
@ConvertersOptions.catalog_selection
@ConvertersOptions.local_sources
@ConvertersOptions.json_file
@click.option("--verbose", is_flag=True, default=False, help="Show full docker output.")
@click.option(
    "--with-debug-comments/--without-debug-comments",
    default=True,
    help="Same as `converters test`.",
)
def converters_validate(
    document_name,
    catalog_file,
    root_dir,
    repo,
    no_local_document,
    local_pdf_to_markdown,
    json_file,
    verbose,
    with_debug_comments,
):
    """Check the ecosystem, then build (without cache) and test the converters.

    Same options as `converters test`, but the images are always built without
    cache and the ecosystem is checked first. The books are tested where you work
    on them: in JEJUNE_ROOT_DIR, which is only read here; else in .jejune/tmp, where
    a missing book is cloned and a book is aligned on its remote HEAD.

    A book of JEJUNE_ROOT_DIR strictly behind its remote refuses the validation
    (exit status 2, nothing is built): pull it, then validate again. Ahead,
    diverged and dirty books are valid: they are recorded in the JSON document.

    Exit status: 0 validated, 1 a document failed, 2 refused.
    """
    test_run = ConvertersTestRun(
        document_name,
        catalog_file,
        root_dir,
        repo,
        True,
        no_local_document,
        local_pdf_to_markdown,
        verbose,
        with_debug_comments,
    )
    converter_gate = ConverterGate(
        test_run.ecosystem,
        test_run.app.component_registry.get("catalog").updater,
    )
    gate = converter_gate.check(test_run.selection)
    converter_gate.check_component(
        PdfToMarkdownConfig.REPO_NAME,
        test_run.app.component_registry.get("git-server").remote_git_url(
            PdfToMarkdownConfig.REPO_NAME
        ),
        test_run.selection.directories,
        gate,
    )
    for finding in gate.findings:
        mark = click.style("refused", fg="red") if finding["refusal"] else "note"
        click.echo(f"  {mark}  {finding['repository'] or '-'}  {finding['detail']}")
    test_run.report.preconditions = gate.findings
    if gate.refused:
        test_run.report.refuse(gate.findings)
        test_run.report.ecosystem = test_run.snapshot(gate.relations)
    else:
        test_run.run(gate.relations)
    test_run.finish(json_file)


@click.command(
    "run",
    context_settings={"ignore_unknown_options": True, "allow_extra_args": True},
)
@ConvertersOptions.catalog_selection
@ConvertersOptions.sources
@click.option(
    "--output-dir",
    default="./converted",
    show_default=True,
    help="Host directory receiving the conversion of each document, in a "
    "subdirectory named after the document.",
)
@click.option(
    "--warnings",
    is_flag=True,
    default=False,
    help="Report conversion warnings (e.g. typos that cannot be found).",
)
@click.option(
    "--debug",
    is_flag=True,
    default=False,
    help="Report debug traces of the conversion (implies --warnings).",
)
@click.option(
    "--with-debug-comments/--without-debug-comments",
    default=False,
    help="Write the html comments of the converter (page markers, markdownlint "
    "guards, converter notes) in the markdown. Default: without.",
)
@click.argument("extra_args", nargs=-1, type=click.UNPROCESSED)
def converters_run(
    document_name,
    catalog_file,
    root_dir,
    repo,
    no_cache,
    no_local_document,
    local_pdf_to_markdown,
    output_dir,
    warnings,
    debug,
    with_debug_comments,
    extra_args,
):
    """Convert all catalog documents, forwarding EXTRA_ARGS to their entrypoint.

    An optional NAME restricts the run to a single repository (by name). Each
    document is converted by its converter image selected as in `converters
    build` (built first when it does not exist yet, or with --no-cache): the
    conversion of the document NAME is written in OUTPUT_DIR/NAME.

    \b
    converted       — conversion done
    failed          — the converter exited with an error
    build-failed    — image did not build
    image-not-found — image still absent after its build
    skipped         — no DockerContext in this repo
    """
    local_documents = not no_local_document
    app = click.get_current_context().find_object(AppContext)
    collection = app.component_registry.get("catalog").collection
    converters_comp = app.component_registry.get("converters")
    selection = collection.select(catalog_file, document_name or repo, root_dir)
    output_root = Path(output_dir).resolve()

    counts = {
        "converted": 0,
        "failed": 0,
        "build_failed": 0,
        "image_not_found": 0,
        "skipped": 0,
    }
    _COLORS = {
        "converted": "green",
        "failed": "red",
        "build_failed": "red",
        "image_not_found": "red",
        "skipped": "yellow",
    }
    col = 42

    for name, _url, repo_dir in collection.iter_documents(
        selection.documents, selection.directories
    ):
        outcome, detail = converters_comp.run_converter_convert(
            repo_dir,
            name,
            catalog_file,
            root_dir,
            no_cache,
            output_root / name,
            local_documents,
            local_pdf_to_markdown,
            warnings,
            debug,
            extra_args,
            with_debug_comments,
        )
        counts[outcome] += 1
        label = click.style(outcome.replace("_", "-"), fg=_COLORS[outcome])
        click.echo(f"  {name:<{col}}  {label}  {detail}")

    click.echo()
    click.echo(
        f"  {counts['converted']} converted  "
        f"{counts['failed']} failed  "
        f"{counts['build_failed']} build-failed  "
        f"{counts['image_not_found']} image-not-found  "
        f"{counts['skipped']} skipped"
    )
    if counts["failed"] or counts["build_failed"] or counts["image_not_found"]:
        sys.exit(1)


converters.add_command(converters_build, "build")
converters.add_command(converters_run, "run")
converters.add_command(converters_test, "test")
converters.add_command(converters_validate, "validate")
