"""Shared bounded plain-text comment validation."""

from typing import Annotated

from pydantic import BeforeValidator, StringConstraints

CommentText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
]


def empty_comment(value: object) -> object:
    if isinstance(value, str) and not value.strip():
        return None
    return value


OptionalComment = Annotated[CommentText | None, BeforeValidator(empty_comment)]
