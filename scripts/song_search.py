"""Recherche de phrases dans les titres et les paroles du carnet."""

from functools import lru_cache
from pathlib import Path
import re
import unicodedata

from scripts.markdown_to_pptx import plain_text


def normalize_search(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.casefold().replace("œ", "oe").replace("æ", "ae"))
    text = "".join(character for character in text if not unicodedata.combining(character))
    return " ".join(re.sub(r"[^\w\s]|_", " ", text).split())


@lru_cache(maxsize=2048)
def _searchable_lyrics(path: Path, modified: int, size: int) -> str:
    # La signature du fichier invalide le cache après une édition ou un import.
    document = path.read_text(encoding="utf-8-sig")
    document = re.sub(r"<!--.*?-->", "", document, flags=re.DOTALL)
    return normalize_search(plain_text(document))


def search_songs(catalog: dict[str, tuple[str, Path]], query: str) -> list[str]:
    phrase = normalize_search(query)
    matches = []
    for key, (title, path) in catalog.items():
        if not phrase or phrase in normalize_search(title):
            matches.append(key)
            continue
        try:
            signature = path.stat()
            lyrics = _searchable_lyrics(path, signature.st_mtime_ns, signature.st_size)
        except (OSError, UnicodeError):
            continue
        if phrase in lyrics:
            matches.append(key)
    return sorted(matches, key=lambda key: (catalog[key][0].casefold(), key))
