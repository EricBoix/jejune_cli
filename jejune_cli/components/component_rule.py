"""rule component: the typographic rules of the document of CONVERT_DOC_DIR."""

from pathlib import Path

from jejune_cli.components.containers.component_cont_convert import CompConvert
from jejune_cli.core.component_base import BaseComp


class CompRule(BaseComp):
    """The typographic rules (see pdf-to-markdown, docs/) that the converter of
    the document knows and the document declares. The rules are the ones of the
    converter image of the document: this component asks that image, it knows no
    code of any document."""

    def __init__(self, convert: CompConvert) -> None:
        super().__init__(
            name="rule",
            dependencies=[convert],
            hint="run `jejune convert build`",
        )
        self.cli_name = self.name
        self._convert = convert

    def check(self) -> tuple[str, str]:
        return self._convert.check()

    def is_relevant(self, cwd: Path) -> bool:
        """True when the rule command should be visible in the CLI help: when the
        convert command is."""
        return self._convert.is_relevant(cwd)

    def _require_built_image(
        self, local_documents: bool, local_pdf_to_markdown: bool
    ) -> None:
        """Raises a ValueError naming the build command when the converter image
        of the selected sources is not built."""
        if not self._convert.is_built(local_documents, local_pdf_to_markdown):
            flags = (" --no-local-document" if not local_documents else "") + (
                " --local-pdf-to-markdown" if local_pdf_to_markdown else ""
            )
            image = self._convert._image_tag(local_documents, local_pdf_to_markdown)
            raise ValueError(
                f"Docker image {image!r} is not built. "
                f"Run `jejune convert build{flags}` first."
            )

    def rules(
        self, local_documents: bool = True, local_pdf_to_markdown: bool = False
    ) -> list[dict]:
        """The rules of the document, as its converter image lists them (see
        CompConvert.read_rules). Raises a ValueError when the image is not built
        or cannot list them."""
        self._require_built_image(local_documents, local_pdf_to_markdown)
        return CompConvert.read_rules(
            self._convert._image_tag(local_documents, local_pdf_to_markdown)
        )

    def recommendation(
        self,
        slug: str,
        local_documents: bool = True,
        local_pdf_to_markdown: bool = False,
    ) -> dict:
        """What the conversion of the document says about the rule *slug* (see
        CompConvert.read_recommendation). Raises a ValueError when the image is not
        built or cannot give it."""
        self._require_built_image(local_documents, local_pdf_to_markdown)
        return CompConvert.read_recommendation(
            self._convert._image_tag(local_documents, local_pdf_to_markdown), slug
        )

    def sources_newer_than_image(
        self, local_documents: bool = True, local_pdf_to_markdown: bool = False
    ) -> list[Path]:
        """The files of the local document that changed since its converter image
        was built: the rules listed by the image may be out of date. Empty for an
        image that does not copy the local document (--no-local-document)."""
        if not local_documents:
            return []
        return self._convert.sources_newer_than_image(
            self._convert._image_tag(local_documents, local_pdf_to_markdown)
        )
