"""`jejune rule list` shows the rules the converter of the document lists."""

import json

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


class RecordingRule:
    def __init__(self, entries=ENTRIES, error=None) -> None:
        self.entries = entries
        self.error = error
        self.asked = None

    def rules(self, local_documents=True, local_pdf_to_markdown=False):
        self.asked = (local_documents, local_pdf_to_markdown)
        if self.error:
            raise ValueError(self.error)
        return self.entries


def invoke(rule_component, *arguments):
    return CliRunner().invoke(
        click_group_rule.list_cmd, list(arguments), obj=rule_component
    )


def test_each_rule_is_listed_with_its_standing_and_its_statement():
    result = invoke(RecordingRule())
    assert result.exit_code == 0, result.output
    assert "LowercaseTailContinues" in result.output
    assert "A tail starting with a lowercase letter" in result.output
    lines = {
        line.split()[1]: line for line in result.output.splitlines() if "  " in line
    }
    assert "rejected" in lines["UnpunctuatedHeadContinues"]
    assert "not declared" in lines["CompleteHeadUppercaseTailStartsParagraph"]
    assert "implicit" in lines["HeadingIsOnItsPrintedPage"]
    assert "(rule of the book)" in lines["DropCapIsRepaired"]


def test_the_summary_counts_the_rules():
    assert "5 rules: 3 hold (1 implicit), 1 rejected, 1 not declared" in (
        invoke(RecordingRule()).output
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
