"""Éditeur de paroles sans exposition de la syntaxe Markdown."""

from dataclasses import dataclass, replace
from pathlib import Path
import re

import streamlit as st
import streamlit.components.v1 as components

from scripts.lyrics_format import editor_html_to_markdown, lyrics_html
from scripts.markdown_to_pptx import build_song_parts
from scripts.song_types import song_type


_component = components.declare_component("cantus_lyrics_editor", path=str(Path(__file__).with_name("visual_editor")))
_separator = re.compile(r"(?m)^[ \t]*---[ \t]*\r?$\n?")
_prefix = re.compile(r"\A(?:\s*<!--[\s\S]*?-->\s*)*")


@dataclass(frozen=True)
class Section:
    prefix: str
    text: str
    suffix: str
    separator: str
    label: str
    identifier: str


def split_sections(document: str) -> list[Section]:
    parts = _separator.split(document)
    separators = [match[0] for match in _separator.finditer(document)] + [""]
    result = []
    counts = {"couplet": 0, "pont": 0}
    for part, separator in zip(parts, separators):
        prefix = _prefix.match(part)[0]
        content = part[len(prefix):]
        text = content.rstrip()
        suffix = content[len(text):]
        marker = re.search(r"<!--\s*(refrain|couplet|pont)(?:\s*:\s*([CP]\d+))?\s*-->", prefix, re.IGNORECASE)
        if not text and not marker:
            result.append(Section(prefix, text, suffix, separator, "", ""))
            continue
        kind = marker[1].lower() if marker else "couplet"
        if kind == "refrain":
            label = "Refrain"
            identifier = "R"
        else:
            counts[kind] += 1
            number = marker[2][1:] if marker and marker[2] else str(counts[kind])
            label = ("Couplet " if kind == "couplet" else "Pont ") + number
            identifier = ("C" if kind == "couplet" else "P") + number
        result.append(Section(prefix, text, suffix, separator, label, identifier))
    return result


def section_order(document: str) -> list[str]:
    indices = {}
    for index, section in enumerate(split_sections(document)):
        if section.identifier:
            indices.setdefault(section.identifier, []).append(str(index))
    # Les anciens fichiers peuvent mêler un C1 implicite et un C1 explicite.
    # Les reprises partagent le même objet ; deux blocs distincts restent distincts.
    seen = {}
    result = []
    for part in build_song_parts(document):
        if id(part) not in seen:
            seen[id(part)] = indices[part.identifier].pop(0)
        result.append(seen[id(part)])
    return result


def merge_sections(document: str, changes: dict, order: list[str] | None = None,
                   additions: list[dict] | None = None) -> str:
    sections = split_sections(document)
    additions = [] if additions is None else additions
    if (not isinstance(additions, list)
            or any(not isinstance(part, dict) or not isinstance(part.get("id"), str)
                   or not re.fullmatch(r"new-[1-9][0-9]*", part["id"])
                   or not isinstance(part.get("html"), str) for part in additions)
            or len({part["id"] for part in additions}) != len(additions)):
        raise ValueError("Les nouvelles strophes sont invalides.")
    if not isinstance(changes, dict) or any(not isinstance(key, str) or not key.isdigit()
                                           or int(key) >= len(sections) or not isinstance(value, str)
                                           for key, value in changes.items()):
        raise ValueError("Le contenu de l’éditeur est invalide. Rechargez le chant avant de réessayer.")
    if additions or (order is not None and order != section_order(document)):
        # Un ordre explicite exige des identifiants uniques. Ne renommer les
        # anciens doublons qu'au moment d'une modification de structure.
        used = {section.identifier for section in sections}
        seen = set()
        for index, section in enumerate(sections):
            identifier = section.identifier
            if not identifier:
                continue
            if identifier in seen:
                kind = "pont" if identifier.startswith("P") else "couplet"
                stem = "P" if kind == "pont" else "C"
                number = max((int(value[1:]) for value in used if value.startswith(stem)), default=0) + 1
                identifier = f"{stem}{number}"
                marker = re.compile(r"<!--\s*" + kind + r"(?:\s*:\s*[CP]\d+)?\s*-->", re.IGNORECASE)
                replacement = f"<!-- {kind}: {identifier} -->"
                prefix = (marker.sub(lambda _: replacement, section.prefix) if marker.search(section.prefix)
                          else section.prefix + replacement + "\n")
                sections[index] = replace(section, prefix=prefix, identifier=identifier)
                used.add(identifier)
            seen.add(identifier)
    result = "".join(section.prefix + (editor_html_to_markdown(changes[str(index)])
                                    if str(index) in changes else section.text)
                   + section.suffix + section.separator
                   for index, section in enumerate(sections))
    identifiers = {str(index): section.identifier for index, section in enumerate(sections)}
    next_number = max((int(section.identifier[1:]) for section in sections
                       if section.identifier.startswith("C")), default=0) + 1
    for offset, part in enumerate(additions):
        identifier = f"C{next_number + offset}"
        identifiers[part["id"]] = identifier
        result += f"\n\n---\n\n<!-- couplet: {identifier} -->\n" + editor_html_to_markdown(part["html"]) + "\n"
    if order is not None or additions:
        initial = section_order(document)
        expected = initial + [part["id"] for part in additions]
        order = expected if order is None else order
        if (not isinstance(order, list) or any(not isinstance(item, str) for item in order)
                or sorted(order) != sorted(expected)):
            raise ValueError("L’ordre des strophes est invalide.")
        if order != initial:
            directive = "<!-- ordre: " + " ".join(identifiers[index] for index in order) + " -->"
            pattern = re.compile(r"(?im)^[ \t]*<!--[ \t]*ordre[ \t]*:[^\r\n]*?-->[ \t]*\r?$")
            result = pattern.sub(lambda _: directive, result) if pattern.search(result) else directive + "\n" + result
    return result


def visual_song_editor(document: str, *, key: str, disabled: bool = False) -> tuple[str, str]:
    sections = split_sections(document)
    value = _component(
        sections=[{"id": str(index), "label": section.label.replace("Couplet", "Strophe")
                   if song_type(document) == "Psaume" else section.label, "html": lyrics_html(section.text)}
                  for index, section in enumerate(sections) if section.identifier],
        order=section_order(document),
        disabled=disabled, key=key, default=None,
    )
    if not isinstance(value, dict):
        return document, ""
    lyrics = merge_sections(document, value.get("changes", {}), value.get("order"), value.get("additions"))
    event_id = value.get("event_id")
    if event_id == st.session_state.get(key + "_event"):
        return lyrics, ""
    st.session_state[key + "_event"] = event_id
    return lyrics, value.get("action", "")
