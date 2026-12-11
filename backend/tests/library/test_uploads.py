"""An upload is sanitized before it is fingerprinted and split; the user is told what goes."""

import pytest

from base_langchain_rag.library.fingerprint import fingerprint
from base_langchain_rag.library.scripts import ScriptElement
from base_langchain_rag.library.uploads import confirmation_message, prepare_upload
from base_langchain_rag.library.validation import Rejection, UploadRejectedError


def test_the_fingerprint_and_front_matter_come_from_the_sanitized_text() -> None:
    text = "---\ntitle: Guide\n---\n# Guide\n\n<script>x</script>\n"

    prepared = prepare_upload("guide.md", 99, text)

    assert prepared.text == text
    assert prepared.sanitized == "---\ntitle: Guide\n---\n# Guide\n\n\n"
    assert prepared.fingerprint == fingerprint(prepared.sanitized)
    assert prepared.front_matter.body == "# Guide\n\n\n"
    assert prepared.title == "Guide"
    assert prepared.size_bytes == 99
    assert prepared.scripts == (ScriptElement(start_line=6, end_line=6, closed=True),)


def test_the_message_for_one_script_on_one_line() -> None:
    message = confirmation_message((ScriptElement(3, 3, closed=True),))

    assert message == (
        "This file contains 1 <script> element (line 3). It will be removed before upload. "
        "Continue?"
    )


def test_the_message_for_one_script_on_several_lines() -> None:
    message = confirmation_message((ScriptElement(3, 5, closed=True),))

    assert message.startswith("This file contains 1 <script> element (lines 3-5).")


def test_the_message_for_several_scripts_states_how_many_lines_an_unclosed_one_removes() -> None:
    elements = (
        ScriptElement(3, 5, closed=True),
        ScriptElement(9, 9, closed=True),
        ScriptElement(12, 53, closed=False),
        ScriptElement(60, 60, closed=False),
    )

    assert confirmation_message(elements) == (
        "This file contains 4 <script> elements (lines 3-5, 9, 12-53, 60). "
        "They will be removed before upload. "
        "The <script> element at line 12 is not closed, so everything up to the end of its "
        "block will be removed: lines 12-53 (42 lines). "
        "The <script> element at line 60 is not closed, so everything up to the end of its "
        "block will be removed: line 60. "
        "Continue?"
    )


def _rejection(text: str) -> str:
    with pytest.raises(UploadRejectedError) as rejected:
        prepare_upload("guide.md", 99, text)
    assert rejected.value.rejection is Rejection.UNSUPPORTED_MARKDOWN
    assert rejected.value.code == "unsupported_markdown"
    return rejected.value.message


def test_unsupported_markdown_is_rejected_naming_the_element_and_its_line() -> None:
    assert _rejection("# Guide\n\n| a |\n|---|\n") == (
        "This file contains Markdown that is not supported yet: table (line 3). "
        "Remove or rewrite these parts and upload the file again."
    )


def test_lines_are_counted_in_the_uploaded_file_despite_the_front_matter() -> None:
    message = _rejection("---\ntitle: Guide\n---\n# Guide\n\n| a |\n|---|\n")

    assert "table (line 6)" in message


@pytest.mark.parametrize(
    ("text", "line"),
    [
        ("<script>\n1\n2\n</script>\n\n| a |\n|---|\n", 6),
        ("Intro <script>\n1\n</script> end.\n\n| a |\n|---|\n", 5),
        ("| a |\n|---|\n\n<script>\n1\n</script>\n", 1),
        ("<script>a</script>\n\nText <script>\n1\n</script>.\n\n| a |\n|---|\n", 7),
    ],
    ids=["after a script block", "after an inline script", "before a script", "two scripts"],
)
def test_lines_are_counted_in_the_uploaded_file_despite_removed_scripts(
    text: str, line: int
) -> None:
    assert f"table (line {line})" in _rejection(text)
