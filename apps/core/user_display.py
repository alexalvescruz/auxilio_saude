from __future__ import annotations

from django import forms
from django.contrib.auth import get_user_model

_LOWERCASE_CARGO_PARTICLES = {
    "a",
    "as",
    "da",
    "das",
    "de",
    "do",
    "dos",
    "e",
    "em",
    "na",
    "nas",
    "no",
    "nos",
    "para",
    "por",
}


def _format_cargo_token(token: str, *, is_first: bool) -> str:
    normalized = token.casefold()
    if normalized in _LOWERCASE_CARGO_PARTICLES and not is_first:
        return normalized

    if token.upper() == token:
        if any(char.isdigit() for char in token):
            return token
        if any(char in token for char in {"/", "&", "."}):
            return token
        if token.isalpha() and len(token) <= 4:
            return token

    return token[:1].upper() + token[1:].lower()


def format_cargo_display_name(cargo_or_name) -> str:
    raw_value = getattr(cargo_or_name, "descricao", cargo_or_name)
    text = " ".join(str(raw_value or "").split())
    if not text:
        return ""
    if not text.isupper():
        return text

    formatted_tokens = []
    for token_index, token in enumerate(text.split(" ")):
        parts = token.split("-")
        formatted_parts = [
            _format_cargo_token(part, is_first=(token_index == 0 and part_index == 0))
            for part_index, part in enumerate(parts)
        ]
        formatted_tokens.append("-".join(formatted_parts))
    return " ".join(formatted_tokens)


def get_user_cargo_display(user) -> str:
    cargo = getattr(getattr(user, "vinculo_cargo", None), "cargo", None)
    return format_cargo_display_name(cargo)


def build_user_display_with_cargo(user) -> str:
    nome = (user.get_full_name() or "").strip() or user.get_username()
    cargo_nome = get_user_cargo_display(user)
    if cargo_nome:
        return f"{nome} ({cargo_nome})"
    return nome


def apply_user_display_label(form: forms.Form, *field_names: str) -> None:
    user_model = get_user_model()
    for field_name in field_names:
        field = form.fields.get(field_name)
        if not field:
            continue
        queryset = getattr(field, "queryset", None)
        if queryset is None or queryset.model is not user_model:
            continue
        field.label_from_instance = build_user_display_with_cargo
