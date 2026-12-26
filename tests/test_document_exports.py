import unittest
from io import BytesIO
from unittest.mock import patch
from zipfile import ZipFile

from streamlit.testing.v1 import AppTest
from scripts.preparation_store import decode_preparation


class DocumentExportsTests(unittest.TestCase):
    def app(self):
        return AppTest.from_string('''
from datetime import date
from app import ROOT, show_document_exports
show_document_exports("Messe", [("Kyrie", ROOT / "chants/kyrie_messe_de_st_augustin.md")],
                      date(2026, 12, 6), ["Préparation pénitentielle"], [None], song_order=["kyrie"])
''', default_timeout=20).run()

    def generate(self, app):
        return next(b for b in app.button if b.label == "Générer les documents").click().run()

    def test_generate_prepares_one_archive_and_publishes_once(self):
        settings = {"token": "test-token", "repository": "owner/repo", "branch": "main"}
        with patch("app.github_setting", side_effect=lambda key, default="": settings.get(key, default)), \
                patch("app.publish_sheet", return_value="https://github.com/owner/repo/commit/test") as publish, \
                patch("app.ZipFile", wraps=ZipFile) as archives:
            app = self.app()
            self.assertFalse(app.get("download_button"))
            self.assertTrue(any("https://eboyard.github.io/cantus/boussy-saint-antoine/2026-12-06/" in item.value for item in app.markdown))
            publish.assert_not_called()
            self.generate(app)
            self.assertFalse(app.exception)
            self.assertFalse(app.error)
            publish.assert_called_once_with(app.session_state["pages_export"][1], "test-token", repository="owner/repo", branch="main", replace=True)
            self.assertFalse(any(field.label == "Code de publication" for field in app.text_input))
            self.assertEqual([button.label for button in app.get("download_button")], ["Télécharger les documents"])
            archive_data = archives.call_args.args[0].getvalue()
            with ZipFile(BytesIO(archive_data)) as archive:
                self.assertEqual(archive.namelist(), ["messe.pptx", "feuille_messe.html", "feuille_messe.docx", "preparation_cantus_2026_12_06.json"])
                self.assertEqual(archive.read("messe.pptx"), app.session_state["generated_presentation"][1])
                self.assertEqual(archive.read("feuille_messe.html"), app.session_state["generated_song_sheet"][1])
                self.assertEqual(archive.read("feuille_messe.docx"), app.session_state["generated_print_sheet"][1])
                preparation = decode_preparation(archive.read("preparation_cantus_2026_12_06.json"))
                self.assertEqual(preparation["celebration_title"], "Messe")
                self.assertEqual(preparation["celebration_date"].isoformat(), "2026-12-06")
                self.assertEqual(preparation["song_order"], ["kyrie"])
                self.assertEqual(preparation["song_moments"], ["Préparation pénitentielle"])
                self.assertEqual(preparation["song_verses"], [None])
                self.assertEqual(preparation["pages_parish"], "Boussy-saint-Antoine")
            self.assertEqual(app.session_state["generated_song_sheet"][1],
                             app.session_state["pages_export"][1].document)
            app.run()
            self.assertEqual(publish.call_count, 1)
            self.generate(app)
            self.assertEqual(publish.call_count, 2)
            self.assertFalse(app.exception)
            self.assertEqual(len(app.get("download_button")), 1)

    def test_publication_failure_keeps_download_and_retries_only_on_generation(self):
        settings = {"token": "test-token", "repository": "owner/repo", "branch": "main"}
        with patch("app.github_setting", side_effect=lambda key, default="": settings.get(key, default)), \
                patch("app.publish_sheet", side_effect=ValueError("GitHub indisponible")) as publish:
            app = self.app()
            self.generate(app)
            self.assertFalse(app.exception)
            self.assertTrue(any("GitHub indisponible" in error.value for error in app.error))
            self.assertEqual(len(app.get("download_button")), 1)
            app.run()
            self.assertEqual(publish.call_count, 1)
            self.assertTrue(app.error)
            publish.side_effect = None
            publish.return_value = "https://github.com/owner/repo/commit/test"
            self.generate(app)
            self.assertEqual(publish.call_count, 2)
            self.assertFalse(app.error)
            self.assertIn("pages_publication", app.session_state)

    def test_failure_leaves_no_partial_or_previous_batch(self):
        with patch("app.components.html") as automatic, patch("app.publish_sheet") as publish:
            app = self.app()
            self.generate(app)
            publication_count = publish.call_count
            with patch("app.create_word_song_sheet", side_effect=ValueError("Modèle absent")):
                self.generate(app)
            self.assertFalse(app.exception)
            self.assertIn("Modèle absent", app.error[0].value)
            self.assertFalse(app.get("download_button"))
            automatic.assert_not_called()
            self.assertEqual(publish.call_count, publication_count)
            self.assertNotIn("pages_export", app.session_state)

    def test_missing_token_keeps_documents_available_without_publication(self):
        with patch("app.github_setting", return_value=""), patch("app.publish_sheet") as publish:
            app = self.app()
            self.generate(app)
            self.assertFalse(app.exception)
            self.assertFalse(app.error)
            self.assertEqual(len(app.get("download_button")), 1)
            self.assertTrue(any("jeton GitHub" in message.value for message in app.info))
            publish.assert_not_called()

    def test_parish_change_invalidates_batch_and_updates_word_place(self):
        app = self.app()
        self.generate(app)
        app.selectbox(key="pages_parish").select("Quincy-sous-Sénart").run()
        self.assertTrue(any("https://eboyard.github.io/cantus/quincy-sous-senart/2026-12-06/" in item.value for item in app.markdown))
        self.assertFalse(app.get("download_button"))
        self.assertFalse(any(b.label == "Publier la feuille" for b in app.button))
        self.generate(app)
        self.assertFalse(app.exception)
        self.assertEqual(app.session_state["word_place"], "Église Sainte-Croix – Quincy-sous-Sénart")
        self.assertIn("Quincy-sous-Sénart", app.session_state["generated_song_sheet"][1].decode())
        self.assertIn("quincy-sous-senart", app.session_state["pages_export"][1].url)


if __name__ == "__main__":
    unittest.main()
