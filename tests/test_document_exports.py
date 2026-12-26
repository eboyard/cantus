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

    def test_generate_prepares_one_archive_and_never_publishes(self):
        with patch("app.publish_sheet") as publish, patch("app.ZipFile", wraps=ZipFile) as archives:
            app = self.app()
            self.assertFalse(app.get("download_button"))
            self.generate(app)
            self.assertFalse(app.exception)
            self.assertFalse(app.error)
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
            app.checkbox[0].check().run()
            publish.assert_not_called()
            self.generate(app)
            self.assertFalse(app.exception)
            self.assertEqual(len(app.get("download_button")), 1)

    def test_failure_leaves_no_partial_or_previous_batch(self):
        with patch("app.components.html") as automatic:
            app = self.app()
            self.generate(app)
            with patch("app.create_word_song_sheet", side_effect=ValueError("Modèle absent")):
                self.generate(app)
            self.assertFalse(app.exception)
            self.assertIn("Modèle absent", app.error[0].value)
            self.assertFalse(app.get("download_button"))
            automatic.assert_not_called()
            self.assertNotIn("pages_export", app.session_state)

    def test_parish_change_invalidates_batch_and_updates_word_place(self):
        app = self.app()
        self.generate(app)
        app.selectbox(key="pages_parish").select("Quincy-sous-Sénart").run()
        self.assertFalse(app.get("download_button"))
        self.assertFalse(any(b.label == "Enregistrer la feuille dans GitHub" for b in app.button))
        self.generate(app)
        self.assertFalse(app.exception)
        self.assertEqual(app.session_state["word_place"], "Église Sainte-Croix – Quincy-sous-Sénart")
        self.assertIn("Quincy-sous-Sénart", app.session_state["generated_song_sheet"][1].decode())
        self.assertIn("quincy-sous-senart", app.session_state["pages_export"][1].url)


if __name__ == "__main__":
    unittest.main()
