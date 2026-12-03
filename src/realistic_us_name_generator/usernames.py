"""Username template parsing and rendering.

A username template is a short string that mixes literal text with ``{...}``
placeholders such as ``{first|lower}`` or ``{num:3}``. Templates are compiled
once into segments and rendered against a
:class:`~realistic_us_name_generator.models.GeneratedName` record, so
families of usernames such as ``jsmith42`` or ``mary.smith.007`` can be
produced without hardcoding a single username shape.
"""

from __future__ import annotations

import random
import re
from collections.abc import Sequence
from dataclasses import dataclass

from .models import GeneratedName

__all__ = ["render_username", "render_usernames"]

_YEAR_LOW = 1955
_YEAR_HIGH = 2006
_YEAR_MODE = 1995
_MAX_RENDER_ATTEMPTS = 100
_MAX_NUM_WIDTH = 9
_MAX_TRUNCATE = 64
_NAME_TOKENS = ("first", "last", "fi", "li", "year")
_FORBIDDEN_CHOICE_CHARS = "|{}"


@dataclass(frozen=True, slots=True)
class _Literal:
    """A run of literal text rendered verbatim."""

    text: str


@dataclass(frozen=True, slots=True)
class _Placeholder:
    """A compiled ``{...}`` group: token, token argument, and transforms."""

    token: str
    argument: str | int | list[str]
    transforms: tuple[tuple[str, int | None], ...]


def render_username(
    record: GeneratedName,
    template: str,
    *,
    rng: random.Random | None = None,
) -> str:
    """Render one username for ``record`` from ``template``.

    Placeholder draws come from ``rng``. When ``rng`` is omitted a fresh
    ``random.SystemRandom()`` is used, so output is cryptographically random
    and never reproducible; pass ``rng=random.Random(seed)`` to make a
    rendering repeatable. Invalid templates raise ``ValueError`` regardless
    of whether the rng is consumed.
    """
    segments = _parse(template)
    if rng is None:
        rng = random.SystemRandom()
    return _render_segments(segments, record, rng)


def render_usernames(
    records: Sequence[GeneratedName],
    templates: Sequence[str],
    *,
    rng: random.Random | None = None,
    max_length: int | None = None,
    pattern: str | None = None,
    unique: bool = False,
) -> list[str]:
    """Render one username per record, in input order.

    Each record draws a template at random from ``templates`` and renders it.
    A single template string is equivalent to a sequence containing that string.
    When ``rng`` is omitted a fresh ``random.SystemRandom()`` is used.
    ``max_length`` must be a positive integer, ``pattern`` is a regular
    expression applied with ``re.fullmatch``, and ``unique`` forbids
    duplicates against earlier records. Violating results are redrawn with a
    fresh template choice and fresh token draws, at most 100 attempts per
    record; exhaustion raises ``ValueError``. The rng is consumed in a fixed
    order (template choice, then token draws left to right, then redraws),
    which is versioned behavior.
    """
    if isinstance(templates, str):
        templates = (templates,)
    parsed = [_parse(template) for template in templates]
    if not parsed:
        raise ValueError("invalid template constraint: templates must not be empty")
    if max_length is not None and (
        isinstance(max_length, bool)
        or not isinstance(max_length, int)
        or max_length < 1
    ):
        raise ValueError(
            "invalid template constraint: max_length must be a positive integer"
        )
    regex: re.Pattern[str] | None = None
    if pattern is not None:
        try:
            regex = re.compile(pattern)
        except re.error as exc:
            raise ValueError(
                f"invalid template constraint: pattern is not a valid regular expression ({exc})"
            ) from exc
    if rng is None:
        rng = random.SystemRandom()
    usernames: list[str] = []
    used: set[str] = set()
    for index, record in enumerate(records):
        username = _render_with_constraints(
            index=index,
            record=record,
            parsed=parsed,
            rng=rng,
            pattern=pattern,
            regex=regex,
            max_length=max_length,
            unique=unique,
            used=used,
        )
        usernames.append(username)
        used.add(username)
    return usernames


def _parse(template: str) -> list[_Literal | _Placeholder]:
    """Compile a template into literal and placeholder segments."""
    if not template:
        raise ValueError("invalid template: template must not be empty")
    segments: list[_Literal | _Placeholder] = []
    literal: list[str] = []
    index = 0
    length = len(template)
    while index < length:
        char = template[index]
        if char != "{":
            literal.append(char)
            index += 1
            continue
        if template.startswith("{{", index):
            literal.append("{")
            index += 2
            continue
        close = template.find("}", index + 1)
        if close == -1:
            raise ValueError(
                f"invalid template: placeholder starting at position {index} has no closing '}}'"
            )
        if literal:
            segments.append(_Literal("".join(literal)))
            literal = []
        segments.append(_compile_placeholder(template[index + 1 : close], index))
        index = close + 1
    if literal:
        segments.append(_Literal("".join(literal)))
    return segments


def _compile_placeholder(body: str, position: int) -> _Placeholder:
    if not body:
        raise ValueError(f"invalid template: empty placeholder at position {position}")
    parts = body.split("|")
    name, colon, argument = parts[0].partition(":")
    transforms = tuple(_compile_transform(part, position) for part in parts[1:])
    if name in _NAME_TOKENS:
        if colon:
            raise ValueError(
                f"invalid template: token {name!r} at position {position} does not take an argument"
            )
        return _Placeholder(name, "", transforms)
    if name == "num":
        if not colon:
            raise ValueError(
                f"invalid template: num at position {position} requires a width such as num:3"
            )
        return _Placeholder(
            "num",
            _compile_int(argument, 1, _MAX_NUM_WIDTH, "num width", position),
            transforms,
        )
    if name == "choice":
        if not colon:
            raise ValueError(
                f"invalid template: choice at position {position} requires options such as choice:a,b"
            )
        options = argument.split(",")
        for option in options:
            for char in option:
                if char in _FORBIDDEN_CHOICE_CHARS:
                    raise ValueError(
                        f"invalid template: choice option {option!r} at position {position} "
                        f"may not contain {char!r}"
                    )
        return _Placeholder("choice", options, transforms)
    raise ValueError(f"invalid template: unknown token {name!r} at position {position}")


def _compile_transform(part: str, position: int) -> tuple[str, int | None]:
    name, colon, argument = part.partition(":")
    if name in ("lower", "upper", "alnum"):
        if colon:
            raise ValueError(
                f"invalid template: transform {name!r} at position {position} does not take an argument"
            )
        return (name, None)
    if name == "truncate":
        if not colon:
            raise ValueError(
                f"invalid template: truncate at position {position} requires a length such as truncate:3"
            )
        return (
            "truncate",
            _compile_int(argument, 1, _MAX_TRUNCATE, "truncate length", position),
        )
    raise ValueError(
        f"invalid template: unknown transform {part!r} at position {position}"
    )


def _compile_int(text: str, low: int, high: int, what: str, position: int) -> int:
    if re.fullmatch(r"[0-9]+", text) is None or not low <= int(text) <= high:
        raise ValueError(
            f"invalid template: {what} at position {position} must be an integer "
            f"from {low} to {high}"
        )
    return int(text)


def _render_segments(
    segments: Sequence[_Literal | _Placeholder],
    record: GeneratedName,
    rng: random.Random,
) -> str:
    parts: list[str] = []
    for segment in segments:
        if isinstance(segment, _Literal):
            parts.append(segment.text)
        else:
            text = _render_token(segment.token, segment.argument, record, rng)
            for name, argument in segment.transforms:
                text = _apply_transform(text, name, argument)
            parts.append(text)
    return "".join(parts)


def _render_token(
    token: str,
    argument: str | int | list[str],
    record: GeneratedName,
    rng: random.Random,
) -> str:
    if token == "first":
        return record.first_name
    if token == "last":
        return record.last_name
    if token == "fi":
        return record.first_name[:1]
    if token == "li":
        return record.last_name[:1]
    if token == "year":
        return str(int(rng.triangular(_YEAR_LOW, _YEAR_HIGH, _YEAR_MODE)))
    if token == "num":
        assert isinstance(argument, int)
        return str(rng.randint(0, 10**argument - 1)).zfill(argument)
    if token == "choice":
        assert isinstance(argument, list)
        return rng.choice(argument)
    raise AssertionError(f"unhandled token {token!r}")


def _apply_transform(text: str, name: str, argument: int | None) -> str:
    if name == "lower":
        return text.lower()
    if name == "upper":
        return text.upper()
    if name == "alnum":
        return "".join(char for char in text if char.isalnum())
    if name == "truncate":
        assert argument is not None
        return text[:argument]
    raise AssertionError(f"unhandled transform {name!r}")


def _render_with_constraints(
    *,
    index: int,
    record: GeneratedName,
    parsed: Sequence[list[_Literal | _Placeholder]],
    rng: random.Random,
    pattern: str | None,
    regex: re.Pattern[str] | None,
    max_length: int | None,
    unique: bool,
    used: set[str],
) -> str:
    reason = ""
    for _ in range(_MAX_RENDER_ATTEMPTS):
        segments = rng.choice(parsed)
        username = _render_segments(segments, record, rng)
        if max_length is not None and len(username) > max_length:
            reason = f"max_length={max_length}"
            continue
        if regex is not None and regex.fullmatch(username) is None:
            reason = f"pattern {pattern!r}"
            continue
        if unique and username in used:
            reason = "unique usernames"
            continue
        return username
    raise ValueError(
        f"invalid template constraint: could not render a username for record {index} "
        f"satisfying {reason} after {_MAX_RENDER_ATTEMPTS} attempts"
    )
