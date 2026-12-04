"""`jejune rule` command group: the typographic rules of the document."""

import json
import shutil
import textwrap

import click

from jejune_cli.click.click_theme import ClickTheme
from jejune_cli.core.app_context import AppContext


@click.group("rule", short_help="Typographic rules of the document")
@click.pass_context
def rule(ctx):
    """The typographic rules that the converter of the document knows, and what
    the document declares about each of them (see the docs/ of pdf-to-markdown).

    The rules come from the converter image of CONVERT_DOC_DIR: build it first
    with `jejune convert build`.
    """
    ctx.obj = ctx.find_object(AppContext).component_registry.get("rule")


class RuleTable:
    """The rules of a document, as `jejune rule list` shows them."""

    # status of a rule -> the status of the theme that gives its icon and colour
    THEME_STATUS = {"holds": "ok", "unknown": "warn", "does_not_hold": "error"}
    STATUS_LABELS = {
        "holds": "holds",
        "unknown": "not declared",
        "does_not_hold": "rejected",
    }

    @classmethod
    def configured_label(cls, entry: dict) -> str:
        """How the document stands towards the rule: an implicit rule always
        holds, the others are declared (valid or rejected) or not."""
        return "implicit" if entry["implicit"] else cls.STATUS_LABELS[entry["status"]]

    @classmethod
    def lines(cls, entries: list[dict], width: int) -> list[str]:
        slug_width = max((len(entry["slug"]) for entry in entries), default=0)
        lines = []
        for entry in entries:
            icon, foreground = ClickTheme.status_icons[
                cls.THEME_STATUS[entry["status"]]
            ]
            book = "  (rule of the book)" if entry["origin"] == "book" else ""
            lines.append(
                f"{click.style(icon, fg=foreground)} {entry['slug']:<{slug_width}}  "
                f"{cls.configured_label(entry)}{book}"
            )
            lines += textwrap.wrap(
                entry["statement"],
                width=max(width - 4, 40),
                initial_indent="    ",
                subsequent_indent="    ",
            )
        return lines

    @classmethod
    def summary(cls, entries: list[dict]) -> str:
        counts = {
            status: sum(1 for entry in entries if entry["status"] == status)
            for status in cls.STATUS_LABELS
        }
        return (
            f"{len(entries)} rules: {counts['holds']} hold "
            f"({sum(1 for entry in entries if entry['implicit'])} implicit), "
            f"{counts['does_not_hold']} rejected, {counts['unknown']} not declared"
        )


@rule.command("list")
@click.option(
    "--no-local-document",
    is_flag=True,
    default=False,
    help="Ask the image built with the document cloned from GitHub "
    "(`jejune convert build --no-local-document`).",
)
@click.option(
    "--local-pdf-to-markdown",
    is_flag=True,
    default=False,
    help="Ask the image built with the local pdf-to-markdown "
    "(`jejune convert build --local-pdf-to-markdown`).",
)
@click.option(
    "--json",
    "as_json",
    is_flag=True,
    default=False,
    help="Print the rules as JSON, as the converter lists them.",
)
@click.pass_obj
def list_cmd(rule_component, no_local_document, local_pdf_to_markdown, as_json):
    """List the typographic rules of the document: for each one its status (holds,
    rejected or not declared; an implicit rule always holds) and its statement."""
    try:
        entries = rule_component.rules(not no_local_document, local_pdf_to_markdown)
    except ValueError as error:
        raise click.ClickException(str(error)) from error
    if as_json:
        click.echo(json.dumps(entries, indent=2))
        return
    for line in RuleTable.lines(entries, shutil.get_terminal_size().columns):
        click.echo(line)
    click.echo()
    click.echo(RuleTable.summary(entries))
