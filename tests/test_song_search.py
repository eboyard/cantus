from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from scripts.song_search import search_songs
from ui_helpers import preparation_value, set_preparation_value


class SongSearchTests(unittest.TestCase):
    def test_carnet_search_matches_credits_and_refreshes_after_edit(self):
        with TemporaryDirectory() as directory:
            song = Path(directory) / "chant.md"
            song.write_text('<!-- auteur: Hélène Martin -->\n<!-- compositeur: "Jacques Berthier" -->\n'
                            '<!-- informations: Source privée -->\nParoles du chant', encoding="utf-8-sig")
            catalog = {"song": ("Chant", song)}
            with patch("app.song_catalog", return_value=catalog):
                app = AppTest.from_string("from app import show_lyrics\nshow_lyrics()").run()
                for query in ("HELENE MARTIN", "berthier"):
                    app.text_input(key="lyrics_search").set_value(query).run()
                    self.assertFalse(app.exception)
                    self.assertEqual(app.selectbox(key="lyrics_song").options, ["Chant"])
                app.selectbox(key="lyrics_song").select("song").run()
                self.assertIn("Compositeur : Jacques Berthier", [item.value for item in app.caption])
                app.text_input(key="lyrics_search").set_value("Source privée").run()
                self.assertEqual(app.selectbox(key="lyrics_song").options, [])
                song.write_text("<!-- compositeur: Autre nom -->\nParoles du chant", encoding="utf-8")
                app.text_input(key="lyrics_search").set_value("berthier").run()
                self.assertEqual(app.selectbox(key="lyrics_song").options, [])
                app.text_input(key="lyrics_search").set_value("autre nom").run()
                self.assertEqual(app.selectbox(key="lyrics_song").options, ["Chant"])

    def test_phrase_search_ignores_formatting_and_metadata(self):
        with TemporaryDirectory() as directory:
            song = Path(directory) / "chant.md"
            song.write_text(
                "<!-- auteur: Information confidentielle -->\n<!-- refrain -->\n"
                "**Ô Seigneur**,\n<u>j’espère</u> en toi !\n---\nUn cœur en paix.", encoding="utf-8-sig",
            )
            catalog = {"song": ("Écoute", song)}
            for phrase in ("o seigneur j'espere en toi", "UN COEUR EN PAIX", "ecoute", "   "):
                with self.subTest(phrase=phrase):
                    self.assertEqual(search_songs(catalog, phrase), ["song"])
            for phrase in ("information confidentielle", "refrain", "phrase absente"):
                self.assertEqual(search_songs(catalog, phrase), [])
            song.write_text("Des paroles différentes", encoding="utf-8")
            self.assertEqual(search_songs(catalog, "j'espère en toi"), [])
            self.assertEqual(search_songs(catalog, "paroles differentes"), ["song"])
            song.unlink()
            self.assertEqual(search_songs(catalog, "paroles"), [])
            self.assertEqual(search_songs(catalog, "ecoute"), ["song"])

    def test_lyrics_filter_clears_stale_selection_and_can_be_reset(self):
        with TemporaryDirectory() as directory:
            song = Path(directory) / "chant.md"
            song.write_text("Un cœur en paix", encoding="utf-8")
            with patch("app.song_catalog", return_value={"song": ("Écoute", song)}):
                app = AppTest.from_string("from app import show_lyrics\nshow_lyrics()").run()
                app.selectbox(key="lyrics_song").select("song").run()
                app.text_input(key="lyrics_search").set_value("coeur en paix").run()
                self.assertEqual(app.selectbox(key="lyrics_song").options, ["Écoute"])
                self.assertEqual(app.selectbox(key="lyrics_song").value, "song")
                app.text_input(key="lyrics_search").set_value("introuvable").run()
                self.assertFalse(app.exception)
                self.assertEqual(app.selectbox(key="lyrics_song").options, [])
                self.assertFalse(app.subheader)
                self.assertTrue(any("Aucun chant" in item.value for item in app.info))
                app.text_input(key="lyrics_search").set_value("").run()
                self.assertFalse(app.exception)
                self.assertEqual(app.selectbox(key="lyrics_song").options, ["Écoute"])

    def test_preparation_search_preserves_items_and_allows_adding_result(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            first, second = root / "a.md", root / "b.md"
            first.write_text("Paroles du premier", encoding="utf-8")
            second.write_text("Une lumière dans la nuit", encoding="utf-8")
            catalog = {"a": ("Alpha", first), "b": ("Bêta", second)}
            with patch("app.ROOT", root), patch("app.song_catalog", return_value=catalog):
                app = AppTest.from_string("from app import show_preparation\nshow_preparation()", default_timeout=15)
                set_preparation_value(app, "song_order", ["a"])
                app.run()
                app.text_input(key="preparation_search").set_value("lumiere dans la nuit").run()
                self.assertFalse(app.exception)
                picker = next(box for box in app.selectbox if box.label == "Choisir un chant à ajouter")
                self.assertEqual(picker.options, ["Bêta"])
                self.assertEqual(preparation_value(app, "song_order"), ["a"])
                next(button for button in app.button if button.label == "Ajouter le chant").click().run()
                self.assertFalse(app.exception)
                self.assertEqual(preparation_value(app, "song_order"), ["a", "b"])
                app.text_input(key="preparation_search").set_value("introuvable").run()
                self.assertFalse(app.exception)
                self.assertTrue(next(button for button in app.button if button.label == "Ajouter le chant").disabled)
                self.assertEqual(preparation_value(app, "song_order"), ["a", "b"])


if __name__ == "__main__":
    unittest.main()
