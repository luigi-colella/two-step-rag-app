"""YAML front matter is split off the indexed text and names the Document (ADR-0014)."""

import pytest

from base_langchain_rag.library.front_matter import FrontMatter, split_front_matter


def test_a_valid_block_is_parsed_and_removed_from_the_body() -> None:
    split = split_front_matter("---\ntitle: Release notes\ntags: [a, b]\n---\n# Notes\n")

    assert split == FrontMatter(
        data={"title": "Release notes", "tags": ["a", "b"]}, body="# Notes\n"
    )
    assert split.display_title("notes.md") == "Release notes"


@pytest.mark.parametrize(
    "front_matter",
    ["tags: [a]", "title: 42", "title: '   '", "title:", ""],
)
def test_without_a_string_title_the_file_name_is_the_title(front_matter: str) -> None:
    split = split_front_matter(f"---\n{front_matter}\n---\nBody\n")

    assert split.data is not None
    assert split.body == "Body\n"
    assert split.display_title("notes.md") == "notes.md"


def test_a_title_is_stripped() -> None:
    assert split_front_matter("---\ntitle: '  Spaced  '\n---\n").display_title("a.md") == "Spaced"


def test_an_empty_block_or_one_with_only_comments_is_an_empty_mapping() -> None:
    assert split_front_matter("---\n---\nBody").data == {}
    assert split_front_matter("---\n# just a comment\n---\nBody").data == {}


@pytest.mark.parametrize(
    "text",
    [
        "---\ntitle: [unclosed\n---\nBody\n",
        "---\n- a list\n- not a mapping\n---\nBody\n",
        "---\njust a string\n---\nBody\n",
        "---\nbase: &anchor {a: 1}\ncopy: *anchor\n---\nBody\n",
        "---\ntitle: never closed\n\nBody\n",
        "Intro\n---\ntitle: not at the start\n---\n",
        "\n---\ntitle: after a blank line\n---\n",
        "--- \ntitle: x\n--\n",
    ],
)
def test_anything_but_a_valid_mapping_at_the_very_start_stays_in_the_body(text: str) -> None:
    split = split_front_matter(text)

    assert split == FrontMatter(data=None, body=text)
    assert split.display_title("notes.md") == "notes.md"


def test_delimiters_may_have_trailing_blanks() -> None:
    assert split_front_matter("---  \ntitle: T\n--- \nBody").data == {"title": "T"}


def test_yaml_values_become_json() -> None:
    text = """\
---
date: 2026-12-05
moment: 2026-12-05 10:30:00
count: 3
ratio: 0.5
infinite: .inf
missing: null
flag: true
1: numeric key
nested: {list: [1, {a: b}]}
binary: !!binary aGVsbG8=
set: !!set {b, a}
ordered: !!omap [{one: 1}, {two: 2}]
---
"""

    data = split_front_matter(text).data

    assert data == {
        "date": "2026-12-05",
        "moment": "2026-12-05T10:30:00",
        "count": 3,
        "ratio": 0.5,
        "infinite": "inf",
        "missing": None,
        "flag": True,
        "1": "numeric key",
        "nested": {"list": [1, {"a": "b"}]},
        "binary": "aGVsbG8=",
        "set": ["a", "b"],
        "ordered": [["one", 1], ["two", 2]],
    }
