"""Something the person can act on: a message that is safe to show, with the HTTP status it should have."""

from __future__ import annotations


class Problem(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status, self.message = status, message


def not_found(what: str) -> Problem:
    return Problem(404, f"No such {what}.")


def invalid(message: str) -> Problem:
    return Problem(422, message)


def limit_reached(message: str) -> Problem:
    return Problem(409, message)


def clean_text(value: str, max_chars: int, what: str) -> str:
    """Trimmed text, or a Problem when it is blank or too long."""
    text = value.strip()
    if not text:
        raise invalid(f"{what} must not be blank.")
    if len(text) > max_chars:
        raise invalid(f"{what} can be at most {max_chars} characters.")
    return text
