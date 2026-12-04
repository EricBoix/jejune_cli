"""`jejune rule list` shows the rules the converter of the document lists."""

import json
from pathlib import Path

from click.testing import CliRunner

from jejune_cli.click import click_group_rule

ENTRIES = [
    {
        "slug": "LowercaseTailContinues",
        "origin": "package",
        "kind": "merge",
        "implicit": False,
        "status": "holds",
        "statement": "A tail starting with a lowercase letter continues the head.",
    },
    {
        "slug": "UnpunctuatedHeadContinues",
        "origin": "package",
        "kind": "merge",
        "implicit": False,
        "status": "does_not_hold",
        "statement": "A head without terminal punctuation is continued.",
    },
    {
        "slug": "CompleteHeadUppercaseTailStartsParagraph",
        "origin": "package",
        "kind": "merge",
        "implicit": False,
        "status": "unknown",
        "statement": "A complete head and a capital tail start a paragraph.",
    },
    {
        "slug": "HeadingIsOnItsPrintedPage",
        "origin": "package",
        "kind": "other",
        "implicit": True,
        "status": "holds",
        "statement": "A heading is on the page where it is printed.",
    },
    {
        "slug": "DropCapIsRepaired",
        "origin": "book",
        "kind": "other",
        "implicit": False,
        "status": "holds",
        "statement": "The initial of a chapter is put back.",
    },
]


EXAMPLE = {
    "verdict": "continues",
    "head_page": {"reader": 4, "pdf": 5},
    "head_end": "The night ended.",
    "tail_page": {"reader": 5, "pdf": 6},
    "tail_start": "and then it began.",
}
EVIDENCE = {
    "slug": "LowercaseTailContinues",
    "kind": "merge",
    "implicit": False,
    "status": "holds",
    "evaluable": True,
    "page_breaks": 73,
    "applies": 69,
    "verdicts": {"continues": 69},
    "supported": 68,
    "contradicted": 1,
    "supported_examples": [EXAMPLE],
    "contradicted_examples": [EXAMPLE],
}
NOT_EVALUABLE = {
    "slug": "HeadingIsOnItsPrintedPage",
    "kind": "other",
    "implicit": True,
    "status": "holds",
    "evaluable": False,
    "reason": "an implicit rule always holds: there is nothing to recommend",
}


class RecordingRule:
    def __init__(self, entries=ENTRIES, error=None, stale_sources=()) -> None:
        self.entries = entries
        self.error = error
        self.stale_sources = list(stale_sources)
        self.evidence = EVIDENCE
        self.asked = None

    def recommendation(self, slug, local_documents=True, local_pdf_to_markdown=False):
        self.asked = (slug, local_documents, local_pdf_to_markdown)
        if self.error:
            raise ValueError(self.error)
        return self.evidence

    def sources_newer_than_image(
        self, local_documents=True, local_pdf_to_markdown=False
    ):
        return self.stale_sources

    def rules(self, local_documents=True, local_pdf_to_markdown=False):
        self.asked = (local_documents, local_pdf_to_markdown)
        if self.error:
            raise ValueError(self.error)
        return self.entries


def invoke(rule_component, *arguments):
    return CliRunner().invoke(
        click_group_rule.list_cmd, list(arguments), obj=rule_component
    )


def slug_lines(output):
    """The line of each rule (the one that starts with its slug), by slug."""
    lines = {}
    for line in output.splitlines():
        words = line[4:].split()
        if line[:4].strip() in ("✓✓", "✓", "✗", "–") and words:
            lines[words[0].rstrip(":")] = line
    return lines


def test_the_status_is_an_icon_in_the_first_column():
    lines = slug_lines(invoke(RecordingRule()).output)
    assert lines["HeadingIsOnItsPrintedPage"].startswith("✓✓  ")
    assert lines["LowercaseTailContinues"].startswith("✓   ")
    assert lines["DropCapIsRepaired"].startswith("✓   ")
    assert lines["UnpunctuatedHeadContinues"].startswith("✗   ")
    assert lines["CompleteHeadUppercaseTailStartsParagraph"].startswith("–   ")


def test_the_implicit_rules_come_first_then_those_that_hold_then_the_others():
    output = invoke(RecordingRule()).output
    order = [
        output.index(slug)
        for slug in (
            "HeadingIsOnItsPrintedPage",  # implicit
            "DropCapIsRepaired",  # holds
            "LowercaseTailContinues",  # holds (alphabetical after DropCap)
            "UnpunctuatedHeadContinues",  # rejected
            "CompleteHeadUppercaseTailStartsParagraph",  # not declared
        )
    ]
    assert order == sorted(order)


def test_the_description_follows_its_slug_and_a_rule_of_the_book_says_so():
    lines = slug_lines(invoke(RecordingRule()).output)
    assert (
        "LowercaseTailContinues: A tail starting with a lowercase"
        in lines["LowercaseTailContinues"]
    )
    assert "DropCapIsRepaired (rule of the book): " in lines["DropCapIsRepaired"]


def test_the_table_has_a_fixed_width_and_wraps_the_descriptions():
    long_statement = "A very long statement " * 12
    entries = [dict(ENTRIES[0], statement=long_statement)]
    output = invoke(RecordingRule(entries=entries)).output
    table = output.split("\n\n")[0].splitlines()
    assert max(len(line) for line in table) <= click_group_rule.RuleTable.TABLE_WIDTH
    # the slug line and at least two lines of statement, indented as the column
    rows = table[2:]
    assert len(rows) >= 3
    assert all(row.startswith("    ") for row in rows[1:])


def test_the_legend_and_the_summary_close_the_list():
    output = invoke(RecordingRule()).output
    assert "✓✓ implicit (always true)   ✓ declared valid   ✗ rejected" in output
    assert "5 rules: 1 implicit, 2 declared valid, 1 rejected, 1 not declared" in (
        output
    )


def test_the_json_option_prints_what_the_converter_listed():
    result = invoke(RecordingRule(), "--json")
    assert json.loads(result.output) == ENTRIES


def test_the_flags_select_the_image_of_the_sources():
    rule_component = RecordingRule()
    invoke(rule_component, "--no-local-document", "--local-pdf-to-markdown")
    assert rule_component.asked == (False, True)


def test_a_failure_is_reported_as_a_click_error():
    result = invoke(RecordingRule(error="Docker image 'x' is not built."))
    assert result.exit_code != 0
    assert "is not built" in result.output


def test_an_image_older_than_the_document_gives_a_warning_and_the_rules():
    result = CliRunner().invoke(
        click_group_rule.list_cmd,
        [],
        obj=RecordingRule(stale_sources=[Path("main.py"), Path("uv.lock")]),
    )
    assert result.exit_code == 0
    assert "older than main.py, uv.lock" in result.stderr
    assert "jejune convert build" in result.stderr
    assert "LowercaseTailContinues" in result.stdout


def test_an_up_to_date_image_gives_no_warning():
    result = CliRunner().invoke(click_group_rule.list_cmd, [], obj=RecordingRule())
    assert result.stderr == ""


def recommend(rule_component, *arguments):
    return CliRunner().invoke(
        click_group_rule.recommendation_cmd,
        list(arguments or ["LowercaseTailContinues"]),
        obj=rule_component,
    )


def test_the_recommendation_counts_the_page_breaks_and_shows_the_examples():
    result = recommend(RecordingRule())
    assert result.exit_code == 0, result.output
    assert "LowercaseTailContinues: merge rule, declared valid by the document" in (
        result.stdout
    )
    assert "Page breaks examined  73" in result.stdout
    assert "supported           68" in result.stdout
    assert "contradicted        1" in result.stdout
    assert "Contradicted (first 1):" in result.stdout
    assert "pdf 5 -> 6  [continues]" in result.stdout
    assert "'The night ended.'" in result.stdout


def test_the_recommendation_says_that_the_evidence_is_partial():
    assert "PARTIAL EVIDENCE" in recommend(RecordingRule()).stdout


def test_a_rule_that_cannot_be_counted_says_why():
    rule_component = RecordingRule()
    rule_component.evidence = NOT_EVALUABLE
    result = recommend(rule_component, "HeadingIsOnItsPrintedPage")
    assert "implicit (always true)" in result.stdout
    assert "Not evaluable from a conversion: an implicit rule always holds" in (
        result.stdout
    )
    assert "Page breaks examined" not in result.stdout


def test_the_recommendation_asks_for_the_slug_and_the_sources():
    rule_component = RecordingRule()
    recommend(
        rule_component,
        "SomeRule",
        "--no-local-document",
        "--local-pdf-to-markdown",
    )
    assert rule_component.asked == ("SomeRule", False, True)


def test_the_recommendation_json_option_prints_the_evidence():
    result = recommend(RecordingRule(), "LowercaseTailContinues", "--json")
    assert json.loads(result.stdout) == EVIDENCE


def test_the_recommendation_warns_when_the_image_is_older_than_the_document():
    result = recommend(RecordingRule(stale_sources=[Path("main.py")]))
    assert "older than main.py" in result.stderr
    assert "result below may be out of date" in result.stderr


def test_a_failure_of_the_recommendation_is_a_click_error():
    result = recommend(RecordingRule(error="Unknown typographic rule 'X'."))
    assert result.exit_code != 0
    assert "Unknown typographic rule" in result.output
