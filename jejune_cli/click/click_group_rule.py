"""`jejune rule` command group: the typographic rules of the document."""

import json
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
    """The rules of a document, as `jejune rule list` shows them: a table of two
    columns of a fixed width, the status (an icon) and the description of the rule
    (its slug, then its statement, wrapped within the column). The implicit rules
    come first, then the rules that the document declares valid, then the ones it
    rejects, then the ones it does not declare; each group is in alphabetical
    order."""

    TABLE_WIDTH = 100
    STATUS_COLUMN_WIDTH = 2
    COLUMN_GAP = 2
    DESCRIPTION_COLUMN_WIDTH = TABLE_WIDTH - STATUS_COLUMN_WIDTH - COLUMN_GAP

    # The groups of rules, in the order of the table, and the status of the theme
    # (see ClickTheme) that gives the icon of each its colour
    IMPLICIT = "implicit"
    HOLDS = "holds"
    REJECTED = "does_not_hold"
    NOT_DECLARED = "unknown"
    GROUPS = (IMPLICIT, HOLDS, REJECTED, NOT_DECLARED)
    THEME_STATUS = {
        IMPLICIT: "ok",
        HOLDS: "ok",
        REJECTED: "error",
        NOT_DECLARED: "warn",
    }
    GROUP_LABELS = {
        IMPLICIT: "implicit (always true)",
        HOLDS: "declared valid",
        REJECTED: "rejected",
        NOT_DECLARED: "not declared",
    }

    @classmethod
    def group_of(cls, entry: dict) -> str:
        """The group of a rule: an implicit rule always holds, the others hold, are
        rejected or are not declared by the document."""
        return cls.IMPLICIT if entry["implicit"] else entry["status"]

    @classmethod
    def sorted_entries(cls, entries: list[dict]) -> list[dict]:
        return sorted(
            entries,
            key=lambda entry: (cls.GROUPS.index(cls.group_of(entry)), entry["slug"]),
        )

    @classmethod
    def icon_of(cls, group: str) -> str:
        """The icon of a group, in the colour of its status, padded to the width of
        the status column (the implicit rules have a double tick)."""
        icon, foreground = ClickTheme.status_icons[cls.THEME_STATUS[group]]
        shown = icon * 2 if group == cls.IMPLICIT else icon
        return click.style(shown, fg=foreground) + " " * (
            cls.STATUS_COLUMN_WIDTH - len(shown)
        )

    @classmethod
    def lines(cls, entries: list[dict]) -> list[str]:
        lines = [
            " " * (cls.STATUS_COLUMN_WIDTH + cls.COLUMN_GAP) + "Rule and statement",
            "─" * cls.TABLE_WIDTH,
        ]
        status_padding = " " * (cls.STATUS_COLUMN_WIDTH + cls.COLUMN_GAP)
        for entry in cls.sorted_entries(entries):
            slug = entry["slug"]
            book = " (rule of the book)" if entry["origin"] == "book" else ""
            description = textwrap.wrap(
                f"{slug}{book}: {entry['statement']}",
                width=cls.DESCRIPTION_COLUMN_WIDTH,
            )
            # The slug stands at the beginning of the first line, in bold
            description[0] = click.style(slug, bold=True) + description[0][len(slug) :]
            lines.append(
                cls.icon_of(cls.group_of(entry)) + " " * cls.COLUMN_GAP + description[0]
            )
            lines += [status_padding + line for line in description[1:]]
        return lines

    @classmethod
    def legend(cls) -> str:
        return "   ".join(
            f"{cls.icon_of(group).rstrip()} {cls.GROUP_LABELS[group]}"
            for group in cls.GROUPS
        )

    @classmethod
    def summary(cls, entries: list[dict]) -> str:
        counts = {
            group: sum(1 for entry in entries if cls.group_of(entry) == group)
            for group in cls.GROUPS
        }
        return (
            f"{len(entries)} rules: {counts[cls.IMPLICIT]} implicit, "
            f"{counts[cls.HOLDS]} declared valid, {counts[cls.REJECTED]} rejected, "
            f"{counts[cls.NOT_DECLARED]} not declared"
        )


def warn_when_the_image_is_older_than_the_document(
    rule_component, local_documents: bool, local_pdf_to_markdown: bool
) -> None:
    """A warning only: the rules and the evidence are those of the image, as of its
    build."""
    stale_sources = rule_component.sources_newer_than_image(
        local_documents, local_pdf_to_markdown
    )
    if stale_sources:
        click.echo(
            click.style(
                "Warning: the converter image is older than "
                + ", ".join(source.name for source in stale_sources)
                + ": the result below may be out of date. "
                "Run `jejune convert build` to rebuild it.",
                fg="yellow",
            ),
            err=True,
        )


class RecommendationReport:
    """What `jejune rule recommendation` shows: the evidence that the conversion of
    the document gives about a rule, with the banner that says how far it goes."""

    BANNER = (
        "PARTIAL EVIDENCE: a clean result does not mean the conversion is right "
        "(the count says what the rule would decide on the page breaks of this "
        "document, not that the decisions are correct)."
    )
    STATUS_LABELS = {
        "holds": "declared valid by the document",
        "does_not_hold": "rejected by the document",
        "unknown": "not declared by the document",
    }

    @classmethod
    def lines(cls, evidence: dict, width: int = RuleTable.TABLE_WIDTH) -> list[str]:
        status = (
            "implicit (always true)"
            if evidence["implicit"]
            else cls.STATUS_LABELS[evidence["status"]]
        )
        lines = [f"{evidence['slug']}: {evidence['kind']} rule, {status}", ""]
        if not evidence["evaluable"]:
            lines += textwrap.wrap(
                f"Not evaluable from a conversion: {evidence['reason']}.", width=width
            )
            return lines
        lines += [
            f"Page breaks examined  {evidence['page_breaks']}",
            f"The rule applies to   {evidence['applies']}",
            f"  supported           {evidence['supported']}",
            f"  contradicted        {evidence['contradicted']}",
        ]
        for title, key in (
            ("Contradicted", "contradicted_examples"),
            ("Supported", "supported_examples"),
        ):
            if evidence[key]:
                lines += ["", f"{title} (first {len(evidence[key])}):"]
                for example in evidence[key]:
                    lines.append(
                        f"  pdf {example['head_page']['pdf']} -> "
                        f"{example['tail_page']['pdf']}  [{example['verdict']}]"
                    )
                    lines.append(f"    ...{example['head_end']!r}")
                    lines.append(f"    {example['tail_start']!r}...")
        return lines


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
    warn_when_the_image_is_older_than_the_document(
        rule_component, not no_local_document, local_pdf_to_markdown
    )
    if as_json:
        click.echo(json.dumps(entries, indent=2))
        return
    for line in RuleTable.lines(entries):
        click.echo(line)
    click.echo()
    click.echo(RuleTable.legend())
    click.echo(RuleTable.summary(entries))


@rule.command("recommendation")
@click.argument("slug")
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
    help="Print the evidence as JSON, as the converter gives it.",
)
@click.pass_obj
def recommendation_cmd(
    rule_component, slug, no_local_document, local_pdf_to_markdown, as_json
):
    """Show what the conversion of the document says about the rule SLUG: on how
    many page breaks it applies, how many support it and how many contradict it,
    with examples. The document is converted to count them: it takes as long as a
    conversion. The evidence is partial, which the output says."""
    warn_when_the_image_is_older_than_the_document(
        rule_component, not no_local_document, local_pdf_to_markdown
    )
    click.echo(f"Converting the document to examine {slug}...", err=True)
    try:
        evidence = rule_component.recommendation(
            slug, not no_local_document, local_pdf_to_markdown
        )
    except ValueError as error:
        raise click.ClickException(str(error)) from error
    if as_json:
        click.echo(json.dumps(evidence, indent=2))
        return
    for line in RecommendationReport.lines(evidence):
        click.echo(line)
    click.echo()
    for line in textwrap.wrap(RecommendationReport.BANNER, width=RuleTable.TABLE_WIDTH):
        click.echo(click.style(line, fg="yellow"))
