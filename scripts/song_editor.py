"""Formulaire, création et mise à jour des chants sur GitHub."""

import base64
from dataclasses import dataclass
import json
import re
import unicodedata
from urllib.error import HTTPError
from urllib.parse import quote, urlencode, urlsplit

from scripts.github_publish import GitHubPublishError, _request, _sha
from scripts.markdown_to_pptx import METADATA_TAG, TITLE_TAG, build_slides


@dataclass(frozen=True)
class SongDraft:
    title: str
    lyrics: str
    author: str = ""
    chords: str = ""
    key: str = ""
    information: str = ""
    composer: str = ""
    partition: str = ""


def parse_song(document: str, fallback_title: str = "") -> SongDraft:
    title = TITLE_TAG.search(document)
    metadata = {}
    for marker in METADATA_TAG.finditer(document):
        value = marker[2].strip()
        try:
            decoded = json.loads(value)
            if isinstance(decoded, str):
                value = decoded
        except ValueError:
            pass
        metadata[marker[1].lower()] = value
    return SongDraft(
        title[1].strip() if title else fallback_title,
        METADATA_TAG.sub("", TITLE_TAG.sub("", document)).strip(),
        metadata.get("auteur", ""), metadata.get("accords", ""),
        metadata.get("tonalite", ""), metadata.get("informations", ""),
        metadata.get("compositeur", ""),
        metadata.get("partition", ""),
    )


def serialize_song(draft: SongDraft) -> str:
    if not draft.title.strip() or any(c in draft.title for c in ("\n", "\r", "<!--", "-->")):
        raise ValueError("Le titre doit tenir sur une ligne et ne peut pas contenir de commentaire HTML.")
    # Les métadonnées sont des commentaires invisibles dans les exports.
    lines = [f"<!-- titre: {draft.title.strip()} -->"]
    for name, value in (("auteur", draft.author), ("compositeur", draft.composer), ("accords", draft.chords),
                        ("tonalite", draft.key), ("informations", draft.information), ("partition", draft.partition)):
        if "<!--" in value or "-->" in value:
            raise ValueError("Les informations du chant ne peuvent pas contenir de commentaire HTML.")
        if value.strip():
            lines.append(f"<!-- {name}: {json.dumps(value.strip(), ensure_ascii=False)} -->")
    if TITLE_TAG.search(draft.lyrics) or METADATA_TAG.search(draft.lyrics):
        raise ValueError("Renseignez le titre et les informations dans leurs champs dédiés.")
    document = "\n".join(lines) + "\n\n" + draft.lyrics.strip() + "\n"
    if not any(slide.strip() for slide in build_slides(document)):
        raise ValueError("Les paroles ne peuvent pas être vides.")
    return document


def partition_links(document: str) -> list[str]:
    """Lit les liens séparés par des points-virgules dans les métadonnées."""
    links = []
    for marker in METADATA_TAG.finditer(document):
        if marker[1].lower() != "partition":
            continue
        value = marker[2].strip()
        try:
            decoded = json.loads(value)
            if isinstance(decoded, str):
                value = decoded
        except ValueError:
            pass
        links.extend(url.strip() for url in value.split(";") if url.strip())
    return links


def set_song_details(document: str, changes: dict[str, str]) -> str:
    """Change uniquement les informations demandées, sans réécrire les paroles."""
    tags = {"title": "titre", "author": "auteur", "composer": "compositeur",
            "chords": "accords", "key": "tonalite", "information": "informations"}
    for field, value in changes.items():
        if field not in tags or not isinstance(value, str):
            raise ValueError("Information du chant invalide.")
        if "<!--" in value or "-->" in value:
            raise ValueError("Les informations du chant ne peuvent pas contenir de commentaire HTML.")
        if field == "title" and (not value.strip() or "\n" in value or "\r" in value):
            raise ValueError("Le titre doit tenir sur une ligne et ne peut pas être vide.")
        tag = tags[field]
        pattern = TITLE_TAG if field == "title" else re.compile(
            r"^[ \t]*<!--[ \t]*" + tag + r"[ \t]*:[^\r\n]*?-->[ \t]*\r?$",
            re.MULTILINE | re.IGNORECASE,
        )
        encoded = value.strip() if field == "title" else json.dumps(value.strip(), ensure_ascii=False)
        replacement = f"<!-- {tag}: {encoded} -->" if value.strip() else ""
        if pattern.search(document):
            document = pattern.sub(lambda _: replacement, document)
        elif replacement:
            document = replacement + "\n" + document
    return document


def set_song_partitions(document: str, value: str) -> str:
    """Modifie les partitions sans réécrire les paroles et les autres tags."""
    links = [url.strip() for url in re.split(r"[;\r\n]+", value) if url.strip()]
    for url in links:
        try:
            parsed = urlsplit(url)
            valid = parsed.scheme in {"http", "https"} and bool(parsed.hostname)
        except ValueError:
            valid = False
        if not valid or re.search(r'[\s<>"\x00-\x1f]', url):
            raise ValueError("Chaque partition doit avoir une adresse HTTP ou HTTPS valide (un lien par ligne).")
    pattern = re.compile(
        r"^[ \t]*<!--[ \t]*partition[ \t]*:[^\r\n]*?-->[ \t]*(?:\r?\n|$)",
        re.MULTILINE | re.IGNORECASE,
    )
    document = pattern.sub("", document)
    if not links:
        return document
    return "<!-- partition: " + "; ".join(links) + " -->\n" + document


def _endpoint(repository: str, branch: str, path: str, token: str) -> str:
    if not token.strip():
        raise GitHubPublishError("Le jeton GitHub n'est pas configuré.")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository) or not branch.strip():
        raise GitHubPublishError("La configuration du dépôt ou de la branche est invalide.")
    if (not path.startswith("chants/") or not path.endswith(".md")
            or any(part in ("", ".", "..") for part in path.split("/")) or "\\" in path):
        raise GitHubPublishError("Seuls les fichiers Markdown du carnet peuvent être modifiés.")
    return f"https://api.github.com/repos/{repository}/contents/{quote(path, safe='/')}"


def _api(method: str, endpoint: str, token: str, payload=None) -> dict:
    try:
        return _request(method, endpoint, token, payload)
    except HTTPError as error:
        message = {
            401: "Le jeton GitHub est invalide ou expiré.",
            403: "GitHub refuse l'accès. Vérifiez les droits Contents: Read and write et les règles du dépôt.",
            404: "Chant, dépôt ou branche introuvable, ou jeton sans accès.",
            409: "Le chant a changé sur GitHub. Conservez vos modifications puis annulez et rouvrez l'éditeur pour les reporter sur la dernière version.",
            422: "GitHub refuse la modification. Vérifiez les règles de la branche et la dernière version du chant.",
        }.get(error.code, "Échec GitHub. Vérifiez le dépôt avant de réessayer.")
        raise GitHubPublishError(message) from None


def load_song(token: str, repository: str, branch: str, path: str) -> tuple[str, str]:
    endpoint = _endpoint(repository, branch, path, token)
    result = _api("GET", endpoint + "?" + urlencode({"ref": branch}), token)
    if result.get("type") != "file" or result.get("encoding") != "base64" or "target" in result:
        raise GitHubPublishError("GitHub n'a pas fourni un fichier texte modifiable.")
    try:
        document = base64.b64decode("".join(result["content"].split()), validate=True).decode("utf-8-sig")
    except (KeyError, TypeError, AttributeError, ValueError, UnicodeError):
        raise GitHubPublishError("Le chant GitHub n'est pas un texte UTF-8 valide.") from None
    return document, _sha(result.get("sha"))


def save_song(token: str, repository: str, branch: str, path: str,
              document: str, expected_sha: str) -> str:
    endpoint = _endpoint(repository, branch, path, token)
    result = _api("PUT", endpoint, token, {
        "message": f"Modifier le chant {parse_song(document).title}",
        "content": base64.b64encode(document.encode("utf-8")).decode("ascii"),
        "sha": _sha(expected_sha), "branch": branch,
    })
    commit = result.get("commit")
    sha = _sha(commit.get("sha") if isinstance(commit, dict) else None)
    return f"https://github.com/{repository}/commit/{sha}"


def new_song_path(title: str) -> str:
    normalized = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "_", normalized.lower()).strip("_")
    if not slug:
        raise ValueError("Le titre doit contenir au moins une lettre ou un chiffre utilisable dans le nom du fichier.")
    return f"chants/{slug}.md"


def create_song(token: str, repository: str, branch: str, path: str, document: str) -> str:
    """Crée sans SHA : GitHub refuse atomiquement tout fichier déjà existant."""
    endpoint = _endpoint(repository, branch, path, token)
    draft = parse_song(document)
    if not draft.title.strip() or not any(part.strip() for part in build_slides(document)):
        raise ValueError("Renseignez le titre et les paroles du chant.")
    try:
        result = _request("PUT", endpoint, token, {
            "message": f"Ajouter le chant {draft.title}",
            "content": base64.b64encode(document.encode("utf-8")).decode("ascii"),
            "branch": branch,
        })
    except HTTPError as error:
        message = {
            401: "Le jeton GitHub est invalide ou expiré.",
            403: "GitHub refuse l'accès. Vérifiez les droits Contents: Read and write et les règles du dépôt.",
            404: "Dépôt ou branche introuvable, ou jeton sans accès.",
            409: "La création a été refusée. Un chant existe peut-être déjà à ce nom : vérifiez le carnet et choisissez un titre distinct.",
            422: "La création a été refusée. Un chant existe peut-être déjà à ce nom, ou les règles de la branche empêchent l'ajout. Vérifiez le dépôt avant de réessayer.",
        }.get(error.code, "Échec GitHub. Vérifiez le dépôt avant de réessayer.")
        raise GitHubPublishError(message) from None
    commit = result.get("commit")
    sha = _sha(commit.get("sha") if isinstance(commit, dict) else None)
    return f"https://github.com/{repository}/commit/{sha}"
