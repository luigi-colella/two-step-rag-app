"""YAML front matter (ADR-0014): kept out of the indexed text, its `title` names the Document."""

import base64
import datetime as dt
import math
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, cast

import yaml

if TYPE_CHECKING:
    from collections.abc import Iterable

type JsonValue = bool | int | float | str | list[JsonValue] | dict[str, JsonValue] | None

_DELIMITER = "---"


@dataclass(frozen=True)
class FrontMatter:
    """A file split into its front matter (if valid) and the text that is indexed."""

    data: dict[str, JsonValue] | None
    body: str

    def display_title(self, file_name: str) -> str:
        """Return the front matter's string `title`, else the file name."""
        title = (self.data or {}).get("title")
        if isinstance(title, str) and title.strip():
            return title.strip()
        return file_name


def _to_json(value: Any) -> JsonValue:  # noqa: ANN401 - whatever the safe YAML loader builds
    """Turn a value built by the safe YAML loader into JSON that PostgreSQL accepts."""
    match value:
        case float() if not math.isfinite(value):
            return str(value)
        case bool() | int() | float() | str() | None:
            return value
        case dt.date():
            return value.isoformat()
        case bytes():
            return base64.b64encode(value).decode("ascii")
        case dict():
            return _mapping_to_json(cast("dict[Any, Any]", value))
        case _:  # lists, sets, and the lists of pairs of `!!omap` and `!!pairs`
            items = [_to_json(item) for item in cast("Iterable[Any]", value)]
            return sorted(items, key=str) if isinstance(value, set) else items


def _mapping_to_json(mapping: dict[Any, Any]) -> dict[str, JsonValue]:
    return {str(key): _to_json(item) for key, item in mapping.items()}


def _has_alias(yaml_text: str) -> bool:
    """Tell whether the YAML uses an alias, which could multiply the size of the stored data."""
    events = yaml.parse(yaml_text, yaml.SafeLoader)
    return any(isinstance(event, yaml.AliasEvent) for event in events)


def _parse_mapping(yaml_text: str) -> dict[Any, Any] | None:
    """Return the YAML as a mapping; `None` if it is invalid, uses aliases or is not a mapping."""
    try:
        if _has_alias(yaml_text):
            return None
        data: object = yaml.safe_load(yaml_text)
    except yaml.YAMLError:
        return None
    if data is None:  # only blank lines and comments
        return {}
    return cast("dict[Any, Any]", data) if isinstance(data, dict) else None


def split_front_matter(text: str) -> FrontMatter:
    """Split a YAML front matter block off the start of the text.

    The block starts on the first line with `---` and ends at the next `---` line. If it is
    missing, unclosed, not valid YAML, uses aliases or is not a mapping, the whole text is the
    body.
    """
    lines = text.split("\n")
    if lines[0].rstrip() != _DELIMITER:
        return FrontMatter(data=None, body=text)
    closing = next(
        (index for index in range(1, len(lines)) if lines[index].rstrip() == _DELIMITER), None
    )
    if closing is None:
        return FrontMatter(data=None, body=text)
    data = _parse_mapping("\n".join(lines[1:closing]))
    if data is None:
        return FrontMatter(data=None, body=text)
    return FrontMatter(data=_mapping_to_json(data), body="\n".join(lines[closing + 1 :]))
