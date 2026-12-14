import base64
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from streamlit.testing.v1 import AppTest

from ui_helpers import preparation_value, set_preparation_value

from scripts.markdown_to_pptx import build_slides
from scripts.song_editor import SongDraft, load_song, parse_song, save_song, serialize_song, partition_links, set_song_partitions, set_song_details


class SongEditorTests(unittest.TestCase):
    def test_details_update_preserves_unknown_metadata_order_and_lyrics(self):
        document = (Path(__file__).resolve().parents[1] / "chants/psaume_112.md").read_text(encoding="utf-8")
        document = '<!-- lecture_avant: "Introduction" -->\n' + document
        changed = set_song_details(document, {"title": "Autre titre", "composer": "Autre compositeur"})
        self.assertEqual(build_slides(changed), build_slides(document))
        self.assertIn('<!-- lecture_avant: "Introduction" -->', changed)
        self.assertEqual(parse_song(changed).composer, "Autre compositeur")
        self.assertEqual(set_song_details(document, {}), document)
        for changes in ({"title": ""}, {"title": "deux\nlignes"}, {"author": "<!-- titre: caché -->"}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                set_song_details(document, changes)

    def test_visual_editor_saves_latest_letter_styles_and_separate_information(self):
        original = (Path(__file__).resolve().parents[1] / "chants/psaume_112.md").read_text(encoding="utf-8")
        with TemporaryDirectory() as directory:
            song = Path(directory) / "psaume.md"
            song.write_text(original, encoding="utf-8")
            settings = {"publish_password": "code-test", "token": "token"}
            with patch("app.song_catalog", return_value={"chants/song.md": ("Psaume 112", song)}), \
                    patch("app.github_setting", side_effect=lambda name, default="": settings.get(name, default)), \
                    patch("app.load_song", return_value=(original, "a" * 40)), \
                    patch("scripts.visual_editor._component", return_value=None) as component, \
                    patch("app.save_song", return_value="https://github.com/commit") as save:
                app = AppTest.from_string("from app import show_lyrics\nshow_lyrics()", default_timeout=10).run()
                app.selectbox(key="lyrics_song").select("chants/song.md").run()
                next(b for b in app.button if b.label == "Modifier").click().run()
                self.assertEqual(app.radio(key="song_edit_mode").value, "Éditeur visuel")
                self.assertNotIn("Contenu Markdown", [field.label for field in app.text_area])
                self.assertEqual(component.call_args.kwargs["sections"][0]["label"], "Strophe 1")
                app.text_input(key="song_edit_title").set_value("Psaume 112 corrigé")
                app.text_input(key="song_edit_password").set_value("code-test")
                component.return_value = {"changes": {"4": 'Dernier verset<br>Sa suite<br><b>Fin <u>é</u>ditée</b><br><b>Dernière ligne</b>'},
                                          "additions": [{"id": "new-1", "html": "Nouvelle strophe"}],
                                          "order": ["0", "1", "2", "3", "4", "new-1"], "event_id": "save-1", "action": "save"}
                app.run()
                self.assertFalse(app.exception)
                save.assert_called_once()
                result = save.call_args.args[4]
                self.assertEqual(parse_song(result).title, "Psaume 112 corrigé")
                self.assertEqual(build_slides(result)[:4], build_slides(original)[:4])
                self.assertEqual(len(build_slides(result)), 6)
                self.assertEqual(build_slides(result)[-1], "Nouvelle strophe")
                self.assertIn("**<u>é</u>**", result)
                self.assertEqual(song.read_text(encoding="utf-8"), result)

    def test_visual_and_source_modes_share_the_draft_across_repeated_switches(self):
        original = "<!-- titre: Chant -->\n<!-- auteur: Auteur -->\n<!-- ordre: C1 -->\n<!-- couplet: C1 -->\nAncien"
        with TemporaryDirectory() as directory:
            song = Path(directory) / "song.md"
            song.write_text(original, encoding="utf-8")
            with patch("app.song_catalog", return_value={"chants/song.md": ("Chant", song)}), \
                    patch("app.github_setting", return_value="configured"), \
                    patch("app.load_song", return_value=(original, "a" * 40)), \
                    patch("scripts.visual_editor._component", return_value=None) as component:
                app = AppTest.from_string("from app import show_lyrics\nshow_lyrics()", default_timeout=10).run()
                app.selectbox(key="lyrics_song").select("chants/song.md").run()
                next(b for b in app.button if b.label == "Modifier").click().run()
                component.return_value = {"changes": {"0": "Un <b><u>mot</u></b>"}, "action": "change", "event_id": "edit-1"}
                app.text_input(key="song_edit_title").set_value("Titre modifié").run()
                # La valeur du widget peut précéder le dernier rendu serveur.
                app.session_state["song_edit_visual_0"] = {
                    "changes": {"0": "Dernier <b><u>mot</u></b>"},
                    "additions": [{"id": "new-1", "html": "Strophe ajoutée"}],
                    "action": "change", "event_id": "edit-2"}
                app.radio(key="song_edit_mode").set_value("Source Markdown").run()
                self.assertFalse(app.exception)
                source = app.text_area(key="song_edit_markdown").value
                self.assertIn("titre: Titre modifié", source)
                self.assertIn("**<u>mot</u>**", source)
                self.assertIn("Dernier ", source)
                self.assertIn("<!-- couplet: C2 -->\nStrophe ajoutée", source)
                source = source.replace("titre: Titre modifié", "titre: Depuis la source").replace("Dernier ", "Deux ")
                app.text_area(key="song_edit_markdown").set_value(source).run()
                # Un second rerun en mode source ne doit pas perdre les champs masqués.
                app.run()
                component.return_value = None
                app.radio(key="song_edit_mode").set_value("Éditeur visuel").run()
                self.assertFalse(app.exception)
                self.assertEqual(app.text_input(key="song_edit_title").value, "Depuis la source")
                self.assertIn("Deux <b><u>mot</u></b>", component.call_args.kwargs["sections"][0]["html"])
                self.assertEqual(component.call_args.kwargs["sections"][1]["html"], "Strophe ajoutée")
                app.radio(key="song_edit_mode").set_value("Source Markdown").run()
                self.assertEqual(app.text_area(key="song_edit_markdown").value, source)
                invalid = source.replace("ordre: C1", "ordre: C999")
                app.text_area(key="song_edit_markdown").set_value(invalid)
                app.radio(key="song_edit_mode").set_value("Éditeur visuel").run()
                self.assertFalse(app.exception)
                self.assertEqual(app.radio(key="song_edit_mode").value, "Source Markdown")
                self.assertEqual(app.text_area(key="song_edit_markdown").value, invalid)
                self.assertTrue(app.error)
                self.assertEqual(song.read_text(encoding="utf-8"), original)

    def test_editor_prefills_local_sanctus_partitions_when_remote_tag_is_missing(self):
        source = Path(__file__).resolve().parents[1] / "chants/sanctus_messe_de_la_reconciliation.md"
        local_document = source.read_text(encoding="utf-8-sig")
        expected = partition_links(local_document)
        self.assertTrue(expected)
        remote_document = set_song_partitions(local_document, "")
        with TemporaryDirectory() as directory:
            song = Path(directory) / source.name
            settings = {"publish_password": "code-test", "token": "token", "repository": "owner/repo", "branch": "main"}
            with patch("app.song_catalog", return_value={"chants/song.md": ("Sanctus", song)}), \
                    patch("app.github_setting", side_effect=lambda name, default="": settings.get(name, default)), \
                    patch("app.load_song", return_value=(remote_document, "a" * 40)), \
                    patch("app.save_song", return_value="https://github.com/owner/repo/commit/" + "b" * 40) as save:
                for value in ("\n".join(expected), ""):
                    song.write_text(local_document, encoding="utf-8")
                    app = AppTest.from_string("from app import show_lyrics\nshow_lyrics()", default_timeout=10).run()
                    app.selectbox[0].select("chants/song.md").run()
                    next(button for button in app.button if button.label == "Modifier").click().run()
                    app.radio(key="song_edit_mode").set_value("Source Markdown").run()
                    self.assertEqual(app.text_area(key="song_edit_partitions").value, "\n".join(expected))
                    app.text_area(key="song_edit_partitions").set_value(value)
                    app.text_input(key="song_edit_password").set_value("code-test")
                    next(button for button in app.button if button.label == "Enregistrer").click().run()
                    self.assertFalse(app.exception)
                    self.assertEqual(partition_links(save.call_args.args[4]), value.splitlines())
                    self.assertEqual(partition_links(song.read_text(encoding="utf-8")), value.splitlines())
                    self.assertEqual(save.call_args.args[5], "a" * 40)

    def test_partitions_preserve_explicit_order_and_round_trip(self):
        lyrics = "<!-- ordre: C1 R -->\n<!-- refrain -->\nRefrain\n---\n<!-- couplet: C1 -->\nCouplet"
        draft = SongDraft("Chant", lyrics, partition="https://example.com/a.pdf; https://example.com/b.pdf")
        document = serialize_song(draft)
        self.assertEqual(parse_song(document), draft)
        self.assertEqual(partition_links(document), ["https://example.com/a.pdf", "https://example.com/b.pdf"])
        self.assertEqual(build_slides(document), ["Couplet", "Refrain"])
        changed = set_song_partitions(document, "https://example.com/c.pdf\nhttps://example.com/d.pdf")
        self.assertEqual(partition_links(changed), ["https://example.com/c.pdf", "https://example.com/d.pdf"])
        self.assertEqual(build_slides(changed), ["Couplet", "Refrain"])
        self.assertEqual(set_song_partitions(changed, ""), serialize_song(SongDraft("Chant", lyrics)))
        for invalid in ("pas un lien", "javascript:alert(1)", "https://", "https://example.com/<!--x-->"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                set_song_partitions(document, invalid)

    def test_partition_field_updates_adds_and_removes_links_without_changing_lyrics(self):
        with TemporaryDirectory() as directory:
            song = Path(directory) / "song.md"
            original = "<!-- titre: Chant -->\n<!-- partition: https://example.com/a.pdf; https://example.com/b.pdf -->\nAncien"
            song.write_text(original, encoding="utf-8")
            settings = {"publish_password": "code-test", "token": "token", "repository": "owner/repo", "branch": "main"}
            with patch("app.song_catalog", return_value={"chants/song.md": ("Chant", song)}), \
                    patch("app.github_setting", side_effect=lambda name, default="": settings.get(name, default)), \
                    patch("app.load_song", side_effect=lambda *args: (song.read_text(encoding="utf-8"), "a" * 40)), \
                    patch("app.save_song", return_value="https://github.com/owner/repo/commit/" + "b" * 40) as save:
                app = AppTest.from_string("from app import show_lyrics\nshow_lyrics()", default_timeout=10).run()
                app.selectbox[0].select("chants/song.md").run()
                for value in ("https://example.com/c.pdf\nhttps://example.com/d.pdf", "", "https://example.com/new.pdf"):
                    next(button for button in app.button if button.label == "Modifier").click().run()
                    app.radio(key="song_edit_mode").set_value("Source Markdown").run()
                    self.assertEqual(app.text_area(key="song_edit_partitions").value,
                                     "\n".join(partition_links(song.read_text(encoding="utf-8"))))
                    app.text_area(key="song_edit_partitions").set_value(value)
                    app.text_input(key="song_edit_password").set_value("code-test")
                    next(button for button in app.button if button.label == "Enregistrer").click().run()
                    self.assertFalse(app.exception)
                    document = song.read_text(encoding="utf-8")
                    self.assertEqual(partition_links(document), value.splitlines())
                    self.assertEqual(build_slides(document), ["Ancien"])
                    self.assertEqual(save.call_args.args[4], document)

    def test_metadata_preserves_order_and_does_not_enter_projection(self):
        lyrics = "<!-- ordre: C1 R -->\n<!-- refrain -->\nRefrain\n---\n<!-- couplet: C1 -->\nCouplet"
        draft = SongDraft("Été", lyrics, "Auteur", "Do Sol\nFa Do", "Do", "Licence\nSource", composer="Compositeur")
        document = serialize_song(draft)
        self.assertEqual(parse_song(document), draft)
        self.assertEqual(build_slides(document), ["Couplet", "Refrain"])

    def test_existing_catalog_round_trips_without_changing_projection(self):
        for path in (Path(__file__).resolve().parents[1] / "chants").rglob("*.md"):
            with self.subTest(song=path.name):
                document = path.read_text(encoding="utf-8-sig")
                draft = parse_song(document, path.stem)
                self.assertEqual(parse_song(serialize_song(draft)), draft)
                self.assertEqual(build_slides(serialize_song(draft)), build_slides(document))

    def test_invalid_draft_is_rejected(self):
        for draft in (SongDraft("", "texte"), SongDraft("A\nB", "texte"),
                      SongDraft("Titre", ""), SongDraft("Titre", "<!-- ordre: C2 -->\nTexte"),
                      SongDraft("Titre", "Texte", information="-->\nTexte"),
                      SongDraft("Titre", "Texte", composer="-->\nTexte"),
                      SongDraft("Titre", "<!-- compositeur: Nom -->\nTexte")):
            with self.subTest(draft=draft), self.assertRaises(ValueError):
                serialize_song(draft)

    @patch("scripts.song_editor._request")
    def test_load_and_save_use_branch_snapshot_and_utf8(self, request):
        document = "<!-- titre: Été -->\nParoles\n"
        request.return_value = {"type": "file", "encoding": "base64", "sha": "a" * 40,
                                "content": base64.b64encode(document.encode()).decode()}
        self.assertEqual(load_song("token", "owner/repo", "edit/songs", "chants/été.md"), (document, "a" * 40))
        self.assertIn("ref=edit%2Fsongs", request.call_args.args[1])
        request.return_value = {"commit": {"sha": "b" * 40}}
        url = save_song("token", "owner/repo", "edit/songs", "chants/été.md", document, "a" * 40)
        self.assertEqual(url, "https://github.com/owner/repo/commit/" + "b" * 40)
        payload = request.call_args.args[3]
        self.assertEqual(payload["sha"], "a" * 40)
        self.assertEqual(payload["branch"], "edit/songs")
        self.assertEqual(base64.b64decode(payload["content"]).decode(), document)

    @patch("scripts.song_editor._request")
    def test_conflict_is_explained_without_retry(self, request):
        request.side_effect = HTTPError("url", 409, "conflict", {}, None)
        with self.assertRaisesRegex(ValueError, "changé sur GitHub"):
            save_song("secret", "owner/repo", "main", "chants/song.md", "texte", "a" * 40)
        self.assertEqual(request.call_count, 1)

    @patch("scripts.song_editor._request")
    def test_only_existing_carnet_paths_can_be_written(self, request):
        for path in ("../app.py", "chants/../app.md", "chants//test.md", "docs/test.md"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                save_song("token", "owner/repo", "main", path, "texte", "a" * 40)
        request.assert_not_called()

    def test_raw_markdown_is_shown_and_saved_without_rewriting(self):
        with TemporaryDirectory() as directory:
            song = Path(directory) / "song.md"
            song.write_text(serialize_song(SongDraft("Chant", "Ancien", "Auteur", "Do Sol", "Do", "Licence")), encoding="utf-8")
            settings = {"publish_password": "code-test", "token": "token", "repository": "owner/repo", "branch": "main"}
            with patch("app.song_catalog", return_value={"chants/song.md": ("Chant", song)}), \
                    patch("app.github_setting", side_effect=lambda name, default="": settings.get(name, default)), \
                    patch("app.load_song", return_value=(song.read_text(encoding="utf-8"), "a" * 40)), \
                    patch("app.save_song", return_value="https://github.com/owner/repo/commit/" + "b" * 40) as save:
                app = AppTest.from_string("from app import show_lyrics\nshow_lyrics()", default_timeout=10).run()
                set_preparation_value(app, "song_order", ["chants/song.md"])
                app.selectbox[0].select("chants/song.md").run()
                next(button for button in app.button if button.label == "Modifier").click().run()
                app.radio(key="song_edit_mode").set_value("Source Markdown").run()
                app.text_input(key="song_edit_password").set_value("code-test")
                self.assertEqual([field.label for field in app.text_input],
                                 ["Rechercher un chant par titre, paroles, auteur ou compositeur", "Code de publication"])
                self.assertEqual([field.label for field in app.text_area], ["Contenu Markdown", "Partitions"])
                original = song.read_text(encoding="utf-8")
                self.assertEqual(app.text_area[0].value, original)
                edited = original.replace("Ancien", "**Nouveau** <u>texte</u>").replace("titre: Chant", "titre: Nouveau titre") + "\n\n"
                app.text_area[0].set_value(edited)
                next(button for button in app.button if button.label == "Enregistrer").click().run()
                self.assertFalse(app.exception)
                save.assert_called_once()
                self.assertEqual(save.call_args.args[4], edited)
                self.assertEqual(song.read_text(encoding="utf-8"), edited)
                self.assertEqual(preparation_value(app, "song_order"), ["chants/song.md"])
                self.assertIn("enregistré", app.success[0].value)

    def test_conflict_retains_draft_and_cancel_preserves_local_file(self):
        with TemporaryDirectory() as directory:
            song = Path(directory) / "song.md"
            original = "<!-- titre: Chant -->\nAncien"
            song.write_text(original, encoding="utf-8")
            settings = {"publish_password": "code-test", "token": "token", "repository": "owner/repo", "branch": "main"}
            with patch("app.song_catalog", return_value={"chants/song.md": ("Chant", song)}), \
                    patch("app.github_setting", side_effect=lambda name, default="": settings.get(name, default)), \
                    patch("app.load_song", return_value=(original, "a" * 40)), \
                    patch("app.save_song", side_effect=ValueError("Le chant a changé sur GitHub.")):
                app = AppTest.from_string("from app import show_lyrics\nshow_lyrics()", default_timeout=10).run()
                app.selectbox[0].select("chants/song.md").run()
                next(button for button in app.button if button.label == "Modifier").click().run()
                app.radio(key="song_edit_mode").set_value("Source Markdown").run()
                app.text_input(key="song_edit_password").set_value("code-test")
                app.text_area[0].set_value("Mon brouillon")
                next(button for button in app.button if button.label == "Enregistrer").click().run()
                self.assertFalse(app.exception)
                self.assertIn("changé", app.error[0].value)
                self.assertIn("song_editor", app.session_state)
                self.assertEqual(app.text_area[0].value, "Mon brouillon")
                self.assertEqual(song.read_text(encoding="utf-8"), original)
                next(button for button in app.button if button.label == "Annuler").click().run()
                self.assertFalse(app.exception)
                self.assertFalse(app.text_area)
                self.assertEqual(song.read_text(encoding="utf-8"), original)

    def test_missing_configuration_disables_editor(self):
        with TemporaryDirectory() as directory:
            song = Path(directory) / "song.md"
            song.write_text("Paroles", encoding="utf-8")
            with patch("app.song_catalog", return_value={"chants/song.md": ("Chant", song)}), \
                    patch("app.github_setting", return_value=""), patch("app.load_song") as load:
                app = AppTest.from_string("from app import show_lyrics\nshow_lyrics()", default_timeout=10).run()
                app.selectbox[0].select("chants/song.md").run()
                self.assertTrue(next(button for button in app.button if button.label == "Modifier").disabled)
                load.assert_not_called()

    def test_invalid_raw_markdown_keeps_draft_without_saving(self):
        with TemporaryDirectory() as directory:
            song = Path(directory) / "song.md"
            original = "<!-- titre: Chant -->\nAncien"
            song.write_text(original, encoding="utf-8")
            settings = {"publish_password": "code-test", "token": "token", "repository": "owner/repo", "branch": "main"}
            with patch("app.song_catalog", return_value={"chants/song.md": ("Chant", song)}), \
                    patch("app.github_setting", side_effect=lambda name, default="": settings.get(name, default)), \
                    patch("app.load_song", return_value=(original, "a" * 40)), patch("app.save_song") as save:
                app = AppTest.from_string("from app import show_lyrics\nshow_lyrics()", default_timeout=10).run()
                app.selectbox[0].select("chants/song.md").run()
                next(button for button in app.button if button.label == "Modifier").click().run()
                app.radio(key="song_edit_mode").set_value("Source Markdown").run()
                app.text_input(key="song_edit_password").set_value("code-test")
                for invalid in ("", "<!-- titre: Chant -->", "<!-- ordre: C2 -->\nUn seul couplet"):
                    with self.subTest(document=invalid):
                        app.text_area[0].set_value(invalid)
                        next(button for button in app.button if button.label == "Enregistrer").click().run()
                        self.assertFalse(app.exception)
                        self.assertTrue(app.error)
                        self.assertEqual(app.text_area[0].value, invalid)
                        save.assert_not_called()
                        self.assertEqual(song.read_text(encoding="utf-8"), original)


if __name__ == "__main__":
    unittest.main()
