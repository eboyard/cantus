"""Interface Streamlit pour preparer un diaporama de chants."""

from __future__ import annotations

import os
import hmac
import logging
import secrets
from datetime import date, datetime
from pathlib import Path
import re
import tempfile
import unicodedata
from zoneinfo import ZoneInfo

import streamlit as st
import streamlit.components.v1 as components

from scripts.markdown_to_pptx import build_slides, plain_text, read_slides, read_title, write_slides
from scripts.song_sheet import create_song_sheet
from scripts.song_selection import selected_song_parts, with_liturgical_introductions, reading_context
from scripts.word_song_sheet import create_word_song_sheet, DEFAULT_PLACE, MIME as WORD_MIME
from scripts.github_pages import PagesExport, prepare_pages_export
from scripts.document_downloads import download_script
from scripts.github_publish import publish_sheet
from scripts.song_editor import SongDraft, create_song, load_song, new_song_path, parse_song, save_song, serialize_song
from scripts.song_editor import partition_links, set_song_partitions, set_song_details
from scripts.visual_editor import visual_song_editor, merge_sections
from scripts.song_types import MOMENTS, celebration_moments, moment_insertion_index, read_song_type, song_type, set_song_type
from scripts.lyrics_format import lyrics_html
from scripts.song_search import search_songs
from scripts.sheet_library import local_sheets, published_sheets, read_existing_sheet, songs_from_contents, verses_from_contents, title_from_contents
from scripts.sheet_library import aelf_psalms_from_contents, aelf_context_from_contents, moments_from_contents
from scripts.aelf import load_aelf_masses, mass_url, psalm_catalog, preferred_psalm_key
from scripts.psautier import INDEX as PSAUTIER_INDEX, PSALM_REFERENCE, import_psalm, reference_label
from scripts.liturgical_texts import reading_catalog, reading_documents
from scripts.sheet_library import reading_texts_from_contents
from scripts.preparation_item import PreparationItem, items_from_columns, move_item, remove_item
from scripts.preparation_store import FIELDS as PREPARATION_FIELDS, encode_preparation, decode_preparation, load_preparation, save_preparation


ROOT = Path(__file__).resolve().parent
SONGS_DIR = ROOT / "chants"
USER_HELP_PATH = ROOT / "help" / "guide_utilisateur.md"


def song_catalog() -> dict[str, tuple[str, Path]]:
    catalog = {}
    for path in sorted(SONGS_DIR.rglob("*.md")):
        key = path.relative_to(ROOT).as_posix()
        title = read_title(path)
        catalog[key] = (title, path)
    return catalog


def create_presentation(
    songs: list[tuple[str, Path]], *, verses: list[list[str] | None] | None = None,
    moments: list[str] | None = None,
    aelf_context: str | None = None,
) -> tuple[bytes, int]:
    if verses is not None and len(verses) != len(songs):
        raise ValueError("Choisissez les couplets pour chaque chant.")
    sections = []
    if moments is None:
        moments = [read_song_type(path) for _, path in songs]
    if len(moments) != len(songs):
        raise ValueError("Choisissez une rubrique pour chaque chant.")
    for position, (_, path) in enumerate(songs):
        parts = selected_song_parts(path, None if verses is None else verses[position])
        parts = with_liturgical_introductions(parts, moments[position], moments=moments)
        if not parts:
            raise ValueError(f"Le chant {path.name} ne contient aucune parole après sélection.")
        if sections:
            sections.append("")
        sections.extend(part.text for part in parts)
    with tempfile.TemporaryDirectory(prefix="cantus-") as directory:
        output_path = Path(directory) / "diaporama.pptx"
        slide_count = write_slides(sections, output_path)
        return output_path.read_bytes(), slide_count


def download_name(title: str) -> str:
    normalized = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-zA-Z0-9]+", "_", normalized).strip("_").lower()
    return f"{slug or 'messe'}.pptx"


def github_setting(name: str, default: str = "") -> str:
    environment = {"token": "GITHUB_TOKEN", "repository": "GITHUB_REPOSITORY", "branch": "GITHUB_BRANCH", "publish_password": "SHEET_PUBLISH_PASSWORD"}
    if value := os.environ.get(environment[name]):
        return value
    try:
        return str(st.secrets["github"].get(name, default))
    except (FileNotFoundError, KeyError):
        return default


def show_github_pages(export_signature: tuple, export: PagesExport) -> None:
    st.markdown("**Enregistrer la feuille dans GitHub**")
    st.caption("Après vérification des documents, enregistrez la feuille pour la rendre accessible sur GitHub Pages.")
    token = github_setting("token")
    password = github_setting("publish_password")
    repository = github_setting("repository", "eboyard/cantus")
    branch = github_setting("branch", "main")
    replace = st.checkbox("Remplacer la feuille existante pour cette paroisse et cette date")
    if not token or not password:
        st.info("Pour activer la publication directe, configurez le jeton GitHub et le code de publication dans les secrets Streamlit (voir README).")
    publication_code = st.text_input("Code de publication", type="password", key="pages_publish_password")
    if st.button("Enregistrer la feuille dans GitHub", disabled=not token or not password):
        st.session_state.pop("pages_publication", None)
        try:
            if not hmac.compare_digest(publication_code.encode("utf-8"), password.encode("utf-8")):
                raise ValueError("Le code de publication est incorrect.")
            with st.spinner("Envoi de la feuille sur GitHub…"):
                commit_url = publish_sheet(export, token, repository=repository, branch=branch, replace=replace)
            st.session_state.pages_publication = (export_signature, repository, branch, commit_url)
        except (ValueError, OSError) as error:
            message = str(error) if isinstance(error, ValueError) else "GitHub est injoignable. Vérifiez la version en ligne avant de réessayer."
            st.error(message + " Votre préparation est conservée ; vous pouvez réessayer sans refaire la sélection.")
        except Exception:
            logging.getLogger(__name__).exception("Échec inattendu de la publication")
            st.error("La publication a échoué. Votre préparation est conservée. Vérifiez la version en ligne avant de réessayer.")
    publication = st.session_state.get("pages_publication")
    if publication and publication[:3] == (export_signature, repository, branch):
        st.success("La feuille a été envoyée sur GitHub. Elle sera accessible après le déploiement GitHub Pages.")
        st.link_button("Ouvrir la feuille après déploiement", export.url)
        st.link_button("Toutes les feuilles de la paroisse", export.parish_url)
    st.caption("Lien prévu : il sera accessible après l'envoi des fichiers sur GitHub et le déploiement Pages.")
    st.code(export.url, language=None)
    st.image(export.qr.decode("utf-8"), caption="QR code à distribuer après publication", width=280)
    st.download_button(
        "Télécharger le QR code à imprimer (.svg)", export.qr,
        file_name=f"qr_{export.path.replace('/', '_')}.svg", mime="image/svg+xml",
    )


def show_existing_sheets(catalog: dict[str, tuple[str, Path]]) -> None:
    with st.expander("Repartir d’une feuille existante"):
        source = st.radio(
            "D’où souhaitez-vous repartir ?",
            ["Une feuille publiée", "Un fichier JSON sauvegardé"],
            key="existing_sheet_source", horizontal=True,
            on_change=lambda: st.session_state.pop("sheet_import_status", None),
        )
        if source == "Une feuille publiée":
            show_published_sheet_picker(catalog)
        else:
            st.caption("Chargez le fichier .cantus.json téléchargé lors d’une précédente préparation. Son contenu remplacera la préparation actuelle (titre, date, chants et couplets).")
            st.file_uploader(
                "Charger un fichier JSON sauvegardé", type=["json"],
                key="preparation_upload", on_change=restore_preparation_backup,
            )
        status = st.session_state.get("sheet_import_status")
        if status:
            (st.success if status[0] else st.error)(status[1])


def show_published_sheet_picker(catalog: dict[str, tuple[str, Path]]) -> None:
    st.caption("Choisissez une feuille : ses chants remplaceront la liste actuelle, dans le même ordre, avec les couplets mémorisés lors de la publication.")
    repository = github_setting("repository", "eboyard/cantus")
    branch = github_setting("branch", "main")
    source_signature = (repository, branch)
    choice_column, refresh_column = st.columns([8, 1], vertical_alignment="bottom")
    if refresh_column.button("↻", key="refresh_existing_sheets", help="Actualiser les feuilles depuis GitHub"):
        try:
            with st.spinner("Recherche des feuilles publiées…"):
                sheets = published_sheets(github_setting("token"), repository, branch)
            st.session_state.existing_remote_sheets = (source_signature, sheets)
            st.session_state.existing_sheet_choice = None
            st.session_state.pop("sheet_import_status", None)
        except ValueError as error:
            st.error(str(error))
    remote = st.session_state.get("existing_remote_sheets")
    sheets = remote[1] if remote and remote[0] == source_signature else local_sheets(ROOT / "docs")
    choices = {sheet.path: sheet for sheet in sheets}

    def import_sheet():
        chosen = st.session_state.existing_sheet_choice
        if chosen is None:
            return
        try:
            document = read_existing_sheet(choices[chosen], ROOT / "docs", github_setting("token"), repository)
            aelf_documents = {**st.session_state.get("aelf_psalms", {}), **aelf_psalms_from_contents(document)}
            imported_catalog = {**catalog, **psalm_catalog(aelf_documents, ROOT)}
            readings = {**st.session_state.get("reading_texts", {}), **reading_texts_from_contents(document)}
            imported_catalog.update(reading_catalog(readings, ROOT))
            order = songs_from_contents(document, imported_catalog)
            verses = verses_from_contents(document, order, imported_catalog)
            moments = moments_from_contents(document, order, imported_catalog)
            title = title_from_contents(document)
            context = aelf_context_from_contents(document)
            catalog.update(imported_catalog)
            st.session_state.aelf_psalms = aelf_documents
            st.session_state.reading_texts = readings
            st.session_state.selected_aelf_context = context
            set_preparation_items(items_from_columns(order, moments, verses, imported_catalog))
            st.session_state.pop("selected_daily_psalm", None)
            if title is not None:
                st.session_state.celebration_title = title
            clear_moment_widgets()
            for key in ("generated_song_sheet", "generated_print_sheet", "generated_presentation", "pages_export", "pages_publication"):
                st.session_state.pop(key, None)
            st.session_state.sheet_import_status = (True, f"{len(order)} chant(s) chargés. Vous pouvez modifier cette liste pour préparer la nouvelle feuille.")
        except (OSError, ValueError) as error:
            st.session_state.sheet_import_status = (False, str(error))

    choice_column.selectbox(
        "Choisir une feuille de chants existante", options=list(choices),
        format_func=lambda path: choices[path].label, index=None,
        placeholder="Choisir une feuille", key="existing_sheet_choice", on_change=import_sheet,
    )
    if not sheets:
        st.info("Aucune feuille disponible. Actualisez depuis GitHub pour rechercher les feuilles publiées.")
    if not remote or remote[0] != source_signature:
        st.caption("Les feuilles de cette copie du projet sont proposées. Actualisez depuis GitHub pour récupérer les dernières publications.")


def _song_edit_fields(document: str, title: str = "") -> None:
    draft = parse_song(document, title)
    for field in ("title", "author", "composer", "chords", "key", "information"):
        st.session_state["song_edit_" + field] = getattr(draft, field)
    st.session_state.song_edit_partitions = "\n".join(partition_links(document))
    st.session_state.song_edit_type = song_type(document)
    st.session_state.song_edit_fields_base = document


def _song_edit_document(document: str) -> str:
    baseline = st.session_state.song_edit_fields_base
    draft = parse_song(baseline)
    changes = {field: st.session_state.get("song_edit_" + field, getattr(draft, field))
               for field in ("title", "author", "composer", "chords", "key", "information")
               if st.session_state.get("song_edit_" + field, getattr(draft, field)) != getattr(draft, field)}
    document = set_song_details(document, changes)
    partitions = st.session_state.song_edit_partitions
    if partitions != "\n".join(partition_links(baseline)):
        document = set_song_partitions(document, partitions)
    if st.session_state.song_edit_type != song_type(baseline):
        document = set_song_type(document, st.session_state.song_edit_type)
    return document


def _switch_song_edit_mode() -> None:
    previous = st.session_state.song_edit_previous_mode
    document = (st.session_state.song_edit_markdown if previous == "Source Markdown"
                else st.session_state.song_edit_document)
    try:
        if previous == "Éditeur visuel":
            # Le callback précède le prochain rendu : lire aussi la dernière
            # valeur du composant, même si son rerun n'a pas encore abouti.
            value = st.session_state.get(f"song_edit_visual_{st.session_state.song_edit_generation}")
            if isinstance(value, dict):
                document = merge_sections(st.session_state.song_edit_visual_base,
                                          value.get("changes", {}), value.get("order"), value.get("additions"))
        document = _song_edit_document(document)
        if not any(part.strip() for part in build_slides(document)):
            raise ValueError("Le chant ne peut pas être vide.")
    except ValueError as error:
        st.session_state.song_edit_mode = previous
        st.session_state.song_edit_error = str(error)
        return
    st.session_state.song_edit_error = ""
    st.session_state.song_edit_document = document
    st.session_state.song_edit_visual_base = document
    st.session_state.song_edit_markdown = document
    st.session_state.song_edit_generation += 1
    st.session_state.song_edit_previous_mode = st.session_state.song_edit_mode
    _song_edit_fields(document)


def show_song_editor(selected: str, path: Path, title: str) -> bool:
    """Charge la version distante, conserve le brouillon et protège les écritures."""
    token = github_setting("token")
    password = github_setting("publish_password")
    repository = github_setting("repository", "eboyard/cantus")
    branch = github_setting("branch", "main")
    signature = (selected, repository, branch)
    editor = st.session_state.get("song_editor")
    if editor and editor[0] != signature:
        st.session_state.pop("song_editor", None)
        editor = None
    if not editor:
        if st.button("Modifier", disabled=not token or not password):
            try:
                with st.spinner("Chargement du chant depuis GitHub…"):
                    document, sha = load_song(token, repository, branch, selected)
                partitions = partition_links(document)
                if not re.search(r"<!--[ \t]*partition[ \t]*:", document, re.IGNORECASE):
                    # Les liens peuvent avoir été ajoutés au catalogue local
                    # avant leur publication dans la branche distante.
                    try:
                        partitions = partition_links(path.read_text(encoding="utf-8-sig"))
                    except OSError:
                        pass
                st.session_state.song_editor = (signature, document, sha, "\n".join(partitions))
                st.session_state.pop("song_edit_result", None)
                # Un nouveau formulaire ne récupère jamais les champs d'un autre chant.
                for key in list(st.session_state):
                    if key.startswith("song_edit_"):
                        del st.session_state[key]
                _song_edit_fields(document, title)
                st.session_state.song_edit_partitions = "\n".join(partitions)
                st.session_state.song_edit_document = document
                st.session_state.song_edit_visual_base = document
                st.session_state.song_edit_markdown = document
                st.session_state.song_edit_generation = 0
                st.session_state.song_edit_previous_mode = "Éditeur visuel"
                st.rerun()
            except ValueError as error:
                st.error(str(error))
        if not token or not password:
            st.caption("L’édition sera disponible après configuration de l’accès GitHub et du code de publication.")
        return False

    st.radio("Mode d’édition", ["Éditeur visuel", "Source Markdown"], horizontal=True,
             key="song_edit_mode", on_change=_switch_song_edit_mode)
    visual = st.session_state.song_edit_mode == "Éditeur visuel"
    if st.session_state.get("song_edit_error"):
        st.error(st.session_state.song_edit_error)
    if not visual:
        document = st.text_area("Contenu Markdown", height=500, key="song_edit_markdown")
        st.session_state.song_edit_document = document
    with st.expander("Informations du chant"):
        if visual:
            st.text_input("Titre du chant", key="song_edit_title")
            st.text_input("Auteur", key="song_edit_author")
            st.text_input("Compositeur", key="song_edit_composer")
            st.text_input("Tonalité", key="song_edit_key")
            st.text_area("Accords", key="song_edit_chords")
            st.text_area("Sources et informations", key="song_edit_information")
        partitions = st.text_area(
            "Partitions", key="song_edit_partitions",
            help="Un lien HTTP ou HTTPS par ligne. Videz ce champ pour retirer les partitions. Si ce champ est modifié, il remplace le tag partition du contenu Markdown.",
        )
        st.selectbox(
            "Type du chant dans le carnet", options=["", *MOMENTS],
            key="song_edit_type",
            format_func=lambda value: value or "Non renseigné",
        )
    publication_code = st.text_input("Code de publication", type="password", key="song_edit_password")
    submitted = cancelled = False
    if visual:
        try:
            document, action = visual_song_editor(
                st.session_state.song_edit_visual_base,
                key=f"song_edit_visual_{st.session_state.song_edit_generation}",
                disabled=not token or not password,
            )
            st.session_state.song_edit_document = document
            submitted, cancelled = action == "save", action == "cancel"
        except ValueError as error:
            st.error(str(error))
            document = st.session_state.song_edit_document
    else:
        submitted = st.button("Enregistrer", type="primary", disabled=not token or not password)
        cancelled = st.button("Annuler")
        with st.expander("Aperçu des paroles"):
            try:
                for index, slide in enumerate(build_slides(document), 1):
                    st.caption(f"Diapositive {index}")
                    st.markdown(lyrics_html(slide), unsafe_allow_html=True)
            except ValueError as error:
                st.error(str(error))
    try:
        dirty = (_song_edit_document(document) != editor[1]
                 or st.session_state.song_edit_partitions != editor[3])
    except ValueError:
        dirty = True
    st.caption("Modifications non enregistrées" if dirty else "Aucune modification à enregistrer")
    if cancelled:
        st.session_state.pop("song_editor", None)
        st.rerun()
    if submitted:
        try:
            check_song_publication_code(publication_code, password, token)
            document = _song_edit_document(document)
            if document == editor[1] and st.session_state.song_edit_partitions == editor[3]:
                st.info("Aucune modification à enregistrer.")
                return True
            if not document.strip() or not any(part.strip() for part in build_slides(document)):
                raise ValueError("Le chant ne peut pas être vide.")
            with st.spinner("Enregistrement sur GitHub…"):
                commit_url = save_song(token, repository, branch, selected, document, editor[2])
        except ValueError as error:
            st.error(str(error))
            return True
        # L'écriture locale n'a lieu qu'après confirmation de GitHub.
        warning = ""
        try:
            path.write_text(document, encoding="utf-8")
        except OSError:
            warning = "Le chant est enregistré sur GitHub, mais la copie locale n’a pas pu être actualisée. Rechargez le déploiement pour le consulter."
        for key in ("song_editor", "generated_song_sheet", "generated_print_sheet", "generated_presentation", "pages_export", "pages_publication"):
            st.session_state.pop(key, None)
        st.session_state.song_edit_result = (selected, commit_url, warning)
        st.rerun()
    return True


def check_song_publication_code(code: str, password: str, token: str) -> None:
    if not token or not password:
        raise ValueError("Configurez l’accès GitHub et le code de publication pour enregistrer un chant.")
    if not hmac.compare_digest(code.encode("utf-8"), password.encode("utf-8")):
        raise ValueError("Le code de publication est incorrect.")


def show_song_creator() -> bool:
    token = github_setting("token")
    password = github_setting("publish_password")
    repository = github_setting("repository", "eboyard/cantus")
    branch = github_setting("branch", "main")
    signature = (repository, branch)
    if st.session_state.get("song_creator") != signature:
        st.session_state.pop("song_creator", None)
    if "song_creator" not in st.session_state:
        if st.button("Ajouter un chant", type="primary", disabled=not token or not password):
            for key in list(st.session_state):
                if key.startswith("song_create_"):
                    del st.session_state[key]
            st.session_state.pop("song_editor", None)
            st.session_state.song_creator = signature
            st.rerun()
        if not token or not password:
            st.caption("L’ajout sera disponible après configuration de l’accès GitHub et du code de publication.")
        return False

    st.subheader("Ajouter un chant")
    with st.form("song_creator_form"):
        title = st.text_input("Titre du chant", key="song_create_title")
        lyrics = st.text_area("Paroles (Markdown)", height=400, key="song_create_lyrics",
                              help="Séparez les parties par --- ; utilisez <!-- refrain --> et <!-- couplet --> pour les identifier.")
        partitions = st.text_area("Partitions", key="song_create_partitions", help="Un lien HTTP ou HTTPS par ligne (facultatif).")
        selected_type = st.selectbox(
            "Type du chant dans le carnet", options=["", *MOMENTS], key="song_create_type",
            format_func=lambda value: value or "Non renseigné",
        )
        publication_code = st.text_input("Code de publication", type="password", key="song_create_password")
        submitted = st.form_submit_button("Enregistrer", type="primary", disabled=not token or not password)
        cancelled = st.form_submit_button("Annuler")
    if cancelled:
        st.session_state.pop("song_creator", None)
        st.rerun()
    if submitted:
        try:
            check_song_publication_code(publication_code, password, token)
            document = set_song_type(serialize_song(SongDraft(title, lyrics)), selected_type)
            document = set_song_partitions(document, partitions)
            selected = new_song_path(title)
            path = ROOT / selected
            if path.exists():
                raise ValueError("Un chant utilise déjà ce nom de fichier. Choisissez un titre distinct, par exemple en ajoutant l’auteur ou la messe.")
            with st.spinner("Enregistrement sur GitHub…"):
                commit_url = create_song(token, repository, branch, selected, document)
        except ValueError as error:
            st.error(str(error))
            return True
        warning = ""
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("x", encoding="utf-8") as output:
                output.write(document)
        except OSError:
            warning = "Le chant est enregistré sur GitHub, mais la copie locale n’a pas pu être actualisée. Rechargez le déploiement pour le consulter."
        st.session_state.pop("song_creator", None)
        st.session_state.song_create_result = (commit_url, warning)
        if not warning:
            st.session_state.lyrics_song = selected
        st.rerun()
    return True


def show_song_search(catalog: dict[str, tuple[str, Path]], key: str, *, include_credits: bool = False) -> list[str]:
    query = st.text_input(
        "Rechercher un chant par titre, paroles, auteur ou compositeur" if include_credits else "Rechercher un chant par titre ou paroles", key=key,
        placeholder="Titre, paroles, auteur ou compositeur" if include_credits else "Saisissez un titre ou une phrase du chant",
        help="Accents, majuscules, ponctuation et retours à la ligne sont ignorés. Effacez le champ pour retrouver tous les chants.",
    )
    matches = search_songs(catalog, query, include_credits=include_credits)
    if query.strip():
        if matches:
            st.caption(f"{len(matches)} chant(s) trouvé(s).")
        else:
            st.info("Aucun chant ne correspond à cette recherche. Essayez une phrase plus courte.")
    return matches


def show_lyrics() -> None:
    st.title("carnet de chants")
    st.caption("Choisissez un chant du catalogue pour vérifier ses paroles avant de préparer la célébration.")
    result = st.session_state.get("song_create_result")
    if result:
        st.success("Le nouveau chant a été enregistré sur GitHub.")
        st.link_button("Voir l’ajout", result[0])
        if result[1]:
            st.warning(result[1])
    if show_song_creator():
        return
    catalog = song_catalog()
    if not catalog:
        st.info("Aucun chant n’a été trouvé dans le catalogue.")
        return

    matches = show_song_search(catalog, "lyrics_search", include_credits=True)
    if st.session_state.get("lyrics_song") not in matches:
        st.session_state.lyrics_song = None
    selected = st.selectbox(
        "Choisir un chant à consulter",
        options=matches,
        format_func=lambda key: catalog[key][0],
        index=None,
        placeholder="Rechercher un chant par son titre",
        key="lyrics_song",
    )
    if selected is None:
        return

    title, path = catalog[selected]
    st.subheader(title)
    result = st.session_state.get("song_edit_result")
    if result and result[0] == selected:
        st.success("Le chant a été enregistré sur GitHub.")
        st.link_button("Voir la modification", result[1])
        if result[2]:
            st.warning(result[2])
    if show_song_editor(selected, path, title):
        return
    try:
        credits = parse_song(path.read_text(encoding="utf-8-sig"), title)
        st.caption(f"Auteur : {credits.author or 'Non renseigné'}")
        st.caption(f"Compositeur : {credits.composer or 'Non renseigné'}")
        st.caption(f"Type du chant : {read_song_type(path) or 'Non renseigné'}")
        partitions = partition_links(path.read_text(encoding="utf-8-sig"))
        for number, url in enumerate(partitions, start=1):
            label = "Voir la partition" if len(partitions) == 1 else f"Voir la partition {number}"
            st.link_button(label, url)
        slides = read_slides(path)
    except (OSError, ValueError) as error:
        st.error(f"Impossible de lire les paroles de {title} : {error}")
        return
    if not slides:
        st.info("Ce chant ne contient aucune parole.")
        return

    st.caption("Les parties sont présentées dans l’ordre de projection, avec les reprises du refrain.")
    for position, text in enumerate(slides):
        if position:
            st.divider()
        if re.search(r"</?u>", text, re.IGNORECASE):
            st.markdown(lyrics_html(text), unsafe_allow_html=True)
        else:
            st.markdown(text.replace("\n", "  \n"))


def show_published_sheets() -> None:
    st.title("Feuilles de chants publiées")
    st.caption("Retrouvez les feuilles de chants par paroisse et par date.")
    url = os.environ.get("GITHUB_PAGES_URL", "https://eboyard.github.io/cantus/")
    st.link_button("Ouvrir le site dans un nouvel onglet", url)
    if hasattr(st, "iframe"):
        st.iframe(url, height=800, alt="Feuilles de chants publiées")
    else:
        components.iframe(url, height=800, scrolling=True)


def show_user_help() -> None:
    st.title("Aide Cantus")
    st.caption("Retrouvez les étapes pour préparer et partager les chants de votre célébration.")
    document = USER_HELP_PATH.read_text(encoding="utf-8")
    _, *sections = document.split("\n## ")
    topics = {section.split("\n", 1)[0]: "## " + section for section in sections}
    topic = st.selectbox("Consulter une rubrique", ["Toutes les rubriques", *topics], key="user_help_topic")
    st.markdown(document if topic == "Toutes les rubriques" else topics[topic])


def set_preparation_items(items: list[PreparationItem]) -> None:
    st.session_state.preparation_items = items
    for key in ("song_order", "song_moments", "song_verses"):
        st.session_state.pop(key, None)


def ensure_preparation_items(catalog) -> list[PreparationItem]:
    if "preparation_items" not in st.session_state:
        order = st.session_state.get("song_order", [])
        moments = st.session_state.get("song_moments")
        if moments is None:
            moments = celebration_moments([read_song_type(catalog[key][1]) if key in catalog else "" for key in order])
        verses = st.session_state.get("song_verses", [None for _ in order])
        set_preparation_items(items_from_columns(order, moments, verses, catalog))
        clear_moment_widgets()
    items = st.session_state.preparation_items
    for item in items:
        if item.path in catalog:
            item.title = catalog[item.path][0]
    return items


def sync_preparation_widgets() -> None:
    # Les clés suivent l'occurrence, jamais sa position à l'écran. Capturer
    # aussi les changements situés sous un bouton de déplacement cliqué.
    for item in st.session_state.get("preparation_items", []):
        moment_key = f"sheet_moment_{item.uid}"
        if moment_key in st.session_state:
            item.moment = st.session_state[moment_key]
        prefix = f"sheet_verses_{item.uid}_"
        choices = {key[len(prefix):]: st.session_state[key] for key in st.session_state if key.startswith(prefix)}
        if choices:
            item.verses = [identifier for identifier in sorted(choices, key=lambda value: int(value[1:])) if choices[identifier]]


def clear_item_widgets(uid: str) -> None:
    for key in list(st.session_state):
        if key == f"sheet_moment_{uid}" or key.startswith(f"sheet_verses_{uid}_"):
            del st.session_state[key]


def clear_moment_widgets() -> None:
    for key in list(st.session_state):
        if key.startswith(("sheet_moment_", "sheet_verses_")):
            del st.session_state[key]


def show_aelf_import(catalog: dict[str, tuple[str, Path]]) -> date:
    """Charge à la demande ou lors du changement de date ; ne requiert pas de réseau au démarrage."""
    def apply_choice():
        _, masses = st.session_state.aelf_loaded
        chosen = next(mass for mass in masses if mass.key == st.session_state.aelf_mass_choice)
        reference = PSALM_REFERENCE.match(chosen.reference)
        psautier_key = reference[1].lower() if reference else None
        st.session_state.psautier_choice = psautier_key if psautier_key in PSAUTIER_INDEX else None
        st.session_state.selected_aelf_context = chosen.markdown or None
        st.session_state.celebration_title = chosen.title
        preferred_key = preferred_psalm_key(chosen, catalog)
        previous_key = st.session_state.get("selected_daily_psalm")
        # Un psaume déjà importé suit la nouvelle date ou la nouvelle messe choisie.
        for item in ensure_preparation_items(catalog):
            if chosen.markdown and (item.path.startswith("aelf/") or item.path == previous_key):
                if item.path != preferred_key:
                    item.path = preferred_key
                    item.title = catalog[preferred_key][0]
                    item.verses = None
                    item.moment = "Psaume"
                st.session_state.selected_daily_psalm = preferred_key
        for key in ("generated_song_sheet", "generated_print_sheet", "generated_presentation", "pages_export", "pages_publication"):
            st.session_state.pop(key, None)
        clear_moment_widgets()

    def retrieve():
        day = st.session_state.celebration_date
        try:
            with st.spinner("Récupération du nom de la messe et du psaume sur AELF…"):
                masses = load_aelf_masses(day)
                documents = {**st.session_state.get("aelf_psalms", {}),
                             **{mass.key: mass.markdown for mass in masses if mass.markdown}}
                additions = psalm_catalog(documents, ROOT)
            catalog.update(additions)
            st.session_state.aelf_psalms = documents
            st.session_state.aelf_loaded = (day, masses)
            st.session_state.aelf_mass_choice = masses[0].key
            st.session_state.pop("aelf_import_error", None)
            apply_choice()
        except (OSError, ValueError) as error:
            st.session_state.aelf_import_error = (day, str(error))

    date_column, consult_column = st.columns([2, 3], vertical_alignment="bottom")
    with date_column:
        day = st.date_input(
            "Date de la célébration", value=datetime.now(ZoneInfo("Europe/Paris")).date(),
            key="celebration_date", on_change=retrieve,
        )
    with consult_column:
        st.link_button("Consulter la messe du jour sur AELF", mass_url(day))
    st.session_state.setdefault("celebration_title", "Messe")
    st.text_input("Nom de la célébration", key="celebration_title")
    st.caption("Changer la date récupère automatiquement les textes AELF du jour exact choisi. Le titre reste modifiable.")
    status = st.session_state.get("aelf_import_error")
    if status and status[0] == day:
        st.error(status[1] + " Le nom et les chants en cours ont été conservés.")
    loaded = st.session_state.get("aelf_loaded")
    if loaded and loaded[0] == day:
        masses = loaded[1]
        if len(masses) > 1:
            options = {mass.key: mass for mass in masses}
            st.selectbox("Messe et psaume proposés par l’AELF", list(options), key="aelf_mass_choice",
                         format_func=lambda key: f"{options[key].name} — {options[key].reference or 'Sans psaume ni cantique'}",
                         on_change=apply_choice)
        chosen = next(mass for mass in masses if mass.key == st.session_state.aelf_mass_choice)
        if not chosen.markdown:
            st.info("Le nom de la célébration a été récupéré. Aucun psaume ni cantique n’est proposé par l’AELF ; les chants choisis ont été conservés.")
    return day


def preparation_directory() -> Path:
    return Path(os.environ.get("CANTUS_DRAFT_DIR", str(ROOT / ".cantus-drafts")))


def migrate_renamed_psalm_keys(data: dict, catalog: dict[str, tuple[str, Path]]) -> None:
    def current_key(key):
        if isinstance(key, str) and key.startswith("chants/psautier_") and key not in catalog:
            replacement = key.replace("chants/psautier_", "chants/psaume_", 1)
            if replacement in catalog:
                return replacement
        return key

    if "song_order" in data:
        data["song_order"] = [current_key(key) for key in data["song_order"]]
    for item in data.get("preparation_items", []):
        item.path = current_key(item.path)
    if data.get("selected_daily_psalm") is not None:
        data["selected_daily_psalm"] = current_key(data["selected_daily_psalm"])


def apply_preparation(data: dict) -> None:
    # Les documents importés sont vérifiés avant toute modification de la sélection.
    reading_context([], data.get("selected_aelf_context"))
    catalog = song_catalog()
    catalog.update(psalm_catalog(data.get("aelf_psalms", {}), ROOT))
    catalog.update(reading_catalog(data.get("reading_texts", {}), ROOT))
    migrate_renamed_psalm_keys(data, catalog)
    for position, key in enumerate(data.get("song_order", [])):
        if key not in catalog:
            raise ValueError(f"Le chant ou le texte {key} manque dans le catalogue. La préparation actuelle est conservée.")
        selected_song_parts(catalog[key][1], data["song_verses"][position])
    items = items_from_columns(data.get("song_order", []), data.get("song_moments", []), data.get("song_verses", []), catalog)
    for key in PREPARATION_FIELDS:
        st.session_state.pop(key, None)
    st.session_state.update(data)
    set_preparation_items(items)
    clear_moment_widgets()
    for key in ("aelf_loaded", "aelf_mass_choice", "aelf_import_error", "generated_presentation",
                "generated_song_sheet", "generated_print_sheet", "pages_export", "pages_publication"):
        st.session_state.pop(key, None)


def initialize_preparation() -> None:
    if st.session_state.get("preparation_initialized"):
        return
    identifier = st.query_params.get("preparation")
    if identifier is None:
        identifier = secrets.token_hex(32)
        st.query_params["preparation"] = identifier
    st.session_state.preparation_identifier = identifier
    st.session_state.preparation_initialized = True
    try:
        data = load_preparation(preparation_directory(), identifier)
        apply_preparation(data)
        st.session_state.preparation_notice = "La préparation sauvegardée a été restaurée."
    except FileNotFoundError:
        st.session_state.preparation_notice = "Un nouveau brouillon sera sauvegardé automatiquement."
    except (OSError, ValueError) as error:
        # Ne jamais remplacer un brouillon illisible par une sélection vide.
        st.session_state.preparation_save_blocked = True
        st.session_state.preparation_notice = f"Impossible de reprendre ce brouillon : {error}"


def checkpoint_preparation() -> bool:
    if st.session_state.get("preparation_save_blocked"):
        return False
    try:
        raw = encode_preparation(st.session_state)
        if raw != st.session_state.get("preparation_saved_bytes"):
            save_preparation(preparation_directory(), st.session_state.preparation_identifier, raw)
            st.session_state.preparation_saved_bytes = raw
        st.session_state.pop("preparation_save_error", None)
        return True
    except (OSError, ValueError):
        st.session_state.preparation_save_error = True
        return False


def restore_preparation_backup() -> None:
    uploaded = st.session_state.preparation_upload
    if uploaded is None:
        return
    try:
        data = decode_preparation(uploaded.getvalue())
        apply_preparation(data)
        # Une importation démarre un nouveau brouillon sans écraser l'ancien.
        identifier = secrets.token_hex(32)
        st.query_params["preparation"] = identifier
        st.session_state.preparation_identifier = identifier
        st.session_state.pop("preparation_save_blocked", None)
        st.session_state.pop("preparation_saved_bytes", None)
        st.session_state.preparation_notice = "Le fichier de préparation a été restauré."
        st.session_state.sheet_import_status = (True, "Le fichier de préparation a été restauré. Vous pouvez modifier cette feuille.")
    except (OSError, ValueError) as error:
        st.session_state.sheet_import_status = (False, str(error))


def show_preparation_backup() -> None:
    saved = checkpoint_preparation()
    if saved:
        st.caption("Préparation sauvegardée automatiquement. Conservez l’adresse de cette page pour la reprendre après fermeture ou actualisation.")
    else:
        st.warning("La sauvegarde automatique est indisponible. Téléchargez une copie de secours avant de quitter la page.")
    with st.expander("Sauvegarder la préparation"):
        if notice := st.session_state.get("preparation_notice"):
            st.info(notice)
        st.write("Le lien de reprise est personnel : toute personne qui le possède peut ouvrir et modifier ce brouillon. Pour une copie indépendante du serveur, téléchargez le fichier de secours.")
        st.download_button("Télécharger la préparation (.json)", encode_preparation(st.session_state),
                           file_name=f"preparation_cantus_{st.session_state.celebration_date:%Y_%m_%d}.json", mime="application/json")


def show_preparation() -> None:
    initialize_preparation()
    sync_preparation_widgets()
    try:
        _show_preparation()
    finally:
        # Inclut les st.rerun() après ajout, déplacement et suppression.
        checkpoint_preparation()


def _show_preparation() -> None:
    st.title("Préparer les chants de la célébration")

    catalog = song_catalog()
    catalog.update(psalm_catalog(st.session_state.get("aelf_psalms", {}), ROOT))
    catalog.update(reading_catalog(st.session_state.get("reading_texts", {}), ROOT))
    if not catalog:
        st.error("Aucun chant n’a été trouvé dans le catalogue.")
        return

    migrate_renamed_psalm_keys(st.session_state, catalog)
    show_existing_sheets(catalog)
    try:
        items = ensure_preparation_items(catalog)
    except ValueError as error:
        st.error(str(error))
        return
    missing = [item.path for item in items if item.path not in catalog]
    if missing:
        st.error("Chants absents du catalogue : " + ", ".join(missing)
                 + ". Restaurez les fichiers ou chargez une autre préparation.")
        return
    day = show_aelf_import(catalog)
    aelf_context = st.session_state.get("selected_aelf_context")
    celebration = st.session_state.celebration_title
    matches = show_song_search(
        {key: value for key, value in catalog.items() if not key.startswith("reading/")},
        "preparation_search",
    )
    selected = st.selectbox(
        "Choisir un chant à ajouter",
        options=matches,
        format_func=lambda key: catalog[key][0],
    )
    if st.button("Ajouter le chant", disabled=selected is None) and selected is not None:
        moment = read_song_type(catalog[selected][1]) or (MOMENTS[0] if not items else "")
        position = moment_insertion_index([item.moment for item in items], moment)
        items.insert(position, PreparationItem(selected, catalog[selected][0], moment))
        clear_moment_widgets()
        st.rerun()

    psautier_choice = st.selectbox(
        "Choisir un psaume ou cantique à ajouter", options=list(PSAUTIER_INDEX),
        index=None, placeholder="Psaumes et cantiques de Psautier.org",
        format_func=reference_label, key="psautier_choice",
    )
    add_psautier_column, psautier_link_column = st.columns(2)
    psautier_link_column.link_button("Consulter Psautier.org", "https://psautier.org/")
    if add_psautier_column.button("Ajouter le psaume ou cantique", key="add_psautier",
                                 disabled=psautier_choice is None) and psautier_choice is not None:
        try:
            with st.spinner("Récupération du psaume ou cantique sur Psautier.org…"):
                path = import_psalm(psautier_choice, ROOT / "chants")
            key = path.relative_to(ROOT).as_posix()
        except (OSError, ValueError, UnicodeError) as error:
            st.error(f"Impossible d’ajouter le psaume ou cantique : {error}")
        else:
            position = moment_insertion_index([item.moment for item in items], "Psaume")
            items.insert(position, PreparationItem(key, read_title(path), "Psaume"))
            clear_moment_widgets()
            st.rerun()

    if aelf_context:
        available_readings = reading_documents(aelf_context or "")
        reading_options = reading_catalog(available_readings, ROOT)
        if reading_options:
            st.markdown("**Ajouter un texte de lecture**")
            st.caption("Chaque bouton ajoute un intitulé à la fin de la liste. Déplacez-le ensuite à l’endroit souhaité.")
            reading_columns = st.columns(len(reading_options))
            for column, (reading_key, (title, _)) in zip(reading_columns, reading_options.items()):
                if column.button(f"Ajouter : {title}", key=f"add_{title}"):
                    st.session_state.reading_texts = {**st.session_state.get("reading_texts", {}),
                                                      reading_key: available_readings[reading_key]}
                    items.append(PreparationItem(reading_key, title, title))
                    clear_moment_widgets()
                    st.rerun()

    st.subheader("Ordre des chants et des textes")
    if not items:
        st.info("Ajoutez un chant ou un texte pour commencer.")
    else:
        st.caption("Le type du carnet est proposé pour chaque chant. Vous pouvez modifier tous les moments, y compris le premier et le dernier. Les moments suivent les chants lorsque vous les déplacez et sont conservés dans les feuilles publiées.")
        for position, item in enumerate(items):
            key = item.path
            with st.container(border=True):
                title_col, actions_col = st.columns([6, 2], gap="small")
                up_col, down_col, remove_col = actions_col.columns(3, gap="small")
                title_col.write(f"{position + 1}. {item.title}")
                item.moment = title_col.selectbox(
                    f"Moment de la messe — {item.title}", options=["", *MOMENTS],
                    index=["", *MOMENTS].index(item.moment),
                    key=f"sheet_moment_{item.uid}",
                    format_func=lambda value: f"{MOMENTS.index(value) + 1}. {value}" if value else "Non renseigné",
                )
                try:
                    document = catalog[key][1].read_text(encoding="utf-8-sig")
                    partitions = partition_links(document)
                    parts = selected_song_parts(catalog[key][1])
                    psalm = read_song_type(catalog[key][1]) in {"Psaume", "Cantique"}
                    has_refrain = any(part.kind == "refrain" for part in parts)
                    couplets = {part.identifier: part.text for part in parts if part.selectable}
                    if not couplets or (len(couplets) == 1 and not psalm):
                        item.verses = list(couplets)
                    else:
                        selected_verses = list(couplets) if (item.verses is None
                            or (psalm and not has_refrain and not item.verses)) else [
                            identifier for identifier in item.verses if identifier in couplets
                        ]
                        title_col.caption("Versets à garder" if psalm else "Couplets à garder")
                        if psalm and not has_refrain:
                            title_col.caption("Gardez au moins une strophe, ou retirez le psaume de la célébration.")
                        item.verses = []
                        for identifier, text in couplets.items():
                            with title_col.container(border=True):
                                keep_verse = st.checkbox(
                                    f"{'Verset' if psalm else 'Couplet'} {identifier[1:]}",
                                    value=identifier in selected_verses,
                                    key=f"sheet_verses_{item.uid}_{identifier}",
                                    disabled=psalm and not has_refrain and len(selected_verses) == 1 and identifier in selected_verses,
                                    help="Choix pour le PowerPoint et les feuilles téléphone, à publier et à imprimer. Les refrains et les ponts sont conservés.",
                                )
                                st.markdown(lyrics_html(text), unsafe_allow_html=True)
                            if keep_verse:
                                item.verses.append(identifier)
                        if psalm and not has_refrain and not item.verses:
                            # Plusieurs clics peuvent arriver avant le prochain rendu.
                            # Ne pas enregistrer [] (ancien sens : psaume entier).
                            item.verses = selected_verses[-1:] or list(couplets)[-1:]
                            clear_moment_widgets()
                            st.rerun()
                    if partitions:
                        with title_col.container(horizontal=True):
                            for number, url in enumerate(partitions, start=1):
                                label = "Voir la partition" if len(partitions) == 1 else f"Voir la partition {number}"
                                st.link_button(label, url)
                except (OSError, ValueError) as error:
                    title_col.error(f"Impossible de lire les couplets ou les versets : {error}")
                if up_col.button("**↑**", key=f"up-{item.uid}", disabled=position == 0, help="Monter le chant ou le texte"):
                    move_item(items, item.uid, -1)
                    st.rerun()
                if down_col.button(
                    "**↓**",
                    help="Descendre le chant ou le texte",
                    key=f"down-{item.uid}",
                    disabled=position == len(items) - 1,
                ):
                    move_item(items, item.uid, 1)
                    st.rerun()
                if remove_col.button("🗑️", key=f"remove-{item.uid}", help="Retirer de la célébration"):
                    remove_item(items, item.uid)
                    clear_item_widgets(item.uid)
                    st.rerun()

    # Vues temporaires uniquement pour les générateurs d'exports existants.
    song_order = [item.path for item in items]
    verses = [item.verses for item in items]
    moments = [item.moment for item in items]

    if song_order:
        with st.expander("Aperçu des paroles"):
            for position, key in enumerate(song_order, start=1):
                title, path = catalog[key]
                try:
                    parts = selected_song_parts(path, verses[position - 1])
                    for part in parts:
                        if part.kind == "lecture" and part.identifier == "L1":
                            st.markdown(lyrics_html(part.text), unsafe_allow_html=True)
                    st.markdown(f"**{position}. {title}**")
                    for part in with_liturgical_introductions(parts, moments[position - 1], moments=moments):
                        if part.kind == "lecture" and part.identifier == "L1":
                            continue
                        st.markdown(lyrics_html(part.text), unsafe_allow_html=True)
                except (OSError, ValueError) as error:
                    st.error(f"Impossible de lire {path.name} : {error}")

    show_preparation_backup()

    with st.container(border=True):
        show_document_exports(celebration, [catalog[key] for key in song_order], day, moments, verses,
                              song_order=song_order, aelf_context=aelf_context)


def show_document_exports(
    celebration: str, songs: list[tuple[str, Path]], day: date, moments: list[str],
    verses: list[list[str] | None], *, song_order: list[str], aelf_context: str | None = None,
) -> None:
    st.subheader("Générer les documents")
    st.caption("Un clic prépare et télécharge le PowerPoint, la feuille pour mobile (HTML) et la feuille à imprimer (Word).")
    parish_column, size_column = st.columns(2)
    parish = parish_column.selectbox(
        "Paroisse", options=["Boussy-saint-Antoine", "Quincy-sous-Sénart"], key="pages_parish",
    )
    print_size = size_column.selectbox("Taille du texte imprimé", options=[9, 10, 11, 12], index=3,
                                      format_func=lambda size: f"{size} points", key="document_font_size")
    default_places = {"Boussy-saint-Antoine": DEFAULT_PLACE, "Quincy-sous-Sénart": "Quincy-sous-Sénart"}
    if st.session_state.get("word_place", DEFAULT_PLACE) in default_places.values():
        st.session_state.word_place = default_places[parish]
    with st.expander("Options des documents"):
        word_place = st.text_input("Lieu de la célébration", key="word_place")
        base_url = st.text_input(
            "Adresse du site GitHub Pages",
            value=os.environ.get("GITHUB_PAGES_URL", "https://eboyard.github.io/cantus/"),
        )
    signature = (celebration.strip(), tuple(song_order), day, tuple(moments),
                 tuple(None if selection is None else tuple(selection) for selection in verses),
                 aelf_context, parish, print_size, word_place.strip(), base_url.strip())
    # Tout changement rend les anciens fichiers et leur publication indisponibles.
    export_keys = ("generated_presentation", "generated_song_sheet", "generated_print_sheet", "pages_export")
    if any(st.session_state.get(key, (None,))[0] != signature for key in export_keys):
        for key in (*export_keys, "pages_publication"):
            st.session_state.pop(key, None)
    generate = st.button("Générer les documents", type="primary", disabled=not songs)
    if generate:
        for key in (*export_keys, "pages_publication"):
            st.session_state.pop(key, None)
        try:
            with st.spinner("Création des trois documents…"):
                presentation, slide_count = create_presentation(
                    songs, verses=verses, moments=moments, aelf_context=aelf_context,
                )
                heading = f"{parish} — {celebration.strip() or 'Messe'}"
                mobile = create_song_sheet(
                    heading, songs, day=day, moments=moments, verses=verses,
                    celebration_title=celebration, aelf_context=aelf_context,
                )
                printed = create_word_song_sheet(
                    celebration, songs, day=day, place=word_place, font_size=print_size,
                    moments=moments, verses=verses, aelf_context=aelf_context,
                )
                export = prepare_pages_export(mobile, parish, day, base_url)
            # Ne proposer un lot que si tous ses documents ont été créés.
            st.session_state.generated_presentation = (signature, presentation, slide_count)
            st.session_state.generated_song_sheet = (signature, mobile)
            st.session_state.generated_print_sheet = (signature, printed)
            st.session_state.pages_export = (signature, export)
        except (OSError, ValueError) as error:
            st.error(f"La création des documents a échoué : {error}. Votre préparation est conservée.")
        except Exception:
            logging.getLogger(__name__).exception("Échec de la création des documents")
            st.error("La création des documents a échoué. Votre préparation est conservée ; vous pouvez réessayer.")
    if "pages_export" not in st.session_state:
        return
    presentation = st.session_state.generated_presentation
    stem = Path(download_name(celebration)).stem
    files = [
        (f"{stem}.pptx", presentation[1], "application/vnd.openxmlformats-officedocument.presentationml.presentation"),
        (f"feuille_{stem}.html", st.session_state.generated_song_sheet[1], "text/html"),
        (f"feuille_{stem}.docx", st.session_state.generated_print_sheet[1], WORD_MIME),
    ]
    if generate:
        components.html(download_script(files, secrets.token_hex(16)), height=0)
        st.success("Les trois documents sont prêts. Leur téléchargement a été demandé au navigateur.")
    st.caption(f"{presentation[2]} diapositives. Si nécessaire, autorisez les téléchargements multiples ou utilisez les boutons ci-dessous.")
    labels = ["Télécharger le PowerPoint", "Télécharger la feuille de chants (.html)",
              "Télécharger la version à imprimer (.docx)"]
    for label, (name, data, mime) in zip(labels, files):
        st.download_button(label, data=data, file_name=name, mime=mime)
    st.caption("Le fichier HTML se lit sur mobile sans connexion. Ouvrez le document Word pour vérifier l’aperçu avant impression.")
    show_github_pages(signature, st.session_state.pages_export[1])




def main() -> None:
    st.set_page_config(page_title="Cantus — Préparer les chants", page_icon="🎵")
    preparation, lyrics_tab, published_tab, help_tab = st.tabs(
        ["Préparer la célébration", "carnet de chants", "Feuilles publiées", "Aide en ligne"]
    )
    with preparation:
        show_preparation()
    with lyrics_tab:
        show_lyrics()
    with published_tab:
        show_published_sheets()
    with help_tab:
        show_user_help()


if __name__ == "__main__":
    main()
