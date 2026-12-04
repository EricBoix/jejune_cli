"""The rule component asks the converter image of the document for its rules."""

from pathlib import Path

import pytest

from jejune_cli.components.component_rule import CompRule
from jejune_cli.components.containers.component_cont_convert import CompConvert


class FakeConvert:
    def __init__(self, built=True, relevant=True) -> None:
        self.built = built
        self.relevant = relevant
        self.asked = []

    _image_tag = staticmethod(CompConvert._image_tag)

    def is_built(self, local_documents=None, local_pdf_to_markdown=False):
        self.asked.append((local_documents, local_pdf_to_markdown))
        return self.built

    def is_relevant(self, cwd: Path) -> bool:
        return self.relevant

    def check(self):
        return ("ok", "") if self.built else ("error", "not built")


@pytest.fixture(autouse=True)
def document_directory(monkeypatch, tmp_path):
    document = tmp_path / "jejune_doc_Sample"
    document.mkdir()
    monkeypatch.setenv("CONVERT_DOC_DIR", str(document))


def test_the_component_is_the_rule_command_of_the_convert_component():
    component = CompRule(FakeConvert())
    assert (component.name, component.cli_name) == ("rule", "rule")
    assert len(component.dependencies) == 1


def test_it_is_available_and_relevant_as_the_convert_component_is():
    assert CompRule(FakeConvert(built=True)).check() == ("ok", "")
    assert CompRule(FakeConvert(built=False)).check()[0] == "error"
    assert not CompRule(FakeConvert(relevant=False)).is_relevant(Path.cwd())


def test_the_rules_are_those_of_the_image_of_the_selected_sources(monkeypatch):
    convert = FakeConvert()
    images = []
    monkeypatch.setattr(
        CompConvert, "read_rules", classmethod(lambda cls, image: images.append(image))
    )
    CompRule(convert).rules(local_documents=False, local_pdf_to_markdown=True)
    assert convert.asked == [(False, True)]
    assert images == [CompConvert._image_tag(False, True)]


def test_an_image_that_is_not_built_is_reported_with_the_build_command():
    with pytest.raises(ValueError, match="jejune convert build --no-local-document"):
        CompRule(FakeConvert(built=False)).rules(local_documents=False)
