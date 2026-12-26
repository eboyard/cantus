import unittest
from unittest.mock import patch

from streamlit.testing.v1 import AppTest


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

    def test_one_click_generates_all_downloads_and_never_publishes(self):
        with patch("app.publish_sheet") as publish, patch("app.components.html") as automatic:
            app = self.app()
            self.assertFalse(app.get("download_button"))
            self.generate(app)
            self.assertFalse(app.exception)
            self.assertFalse(app.error)
            self.assertEqual(len(app.get("download_button")), 4)  # Trois documents et le QR code.
            automatic.assert_called_once()
            script = automatic.call_args.args[0]
            for name in ("messe.pptx", "feuille_messe.html", "feuille_messe.docx"):
                self.assertIn(name, script)
            self.assertEqual(app.session_state["generated_song_sheet"][1],
                             app.session_state["pages_export"][1].document)
            app.checkbox[0].check().run()
            self.assertEqual(automatic.call_count, 1)
            publish.assert_not_called()
            self.generate(app)
            self.assertEqual(automatic.call_count, 2)
            self.assertNotEqual(script, automatic.call_args.args[0])

    def test_failure_leaves_no_partial_or_previous_batch(self):
        with patch("app.components.html") as automatic:
            app = self.app()
            self.generate(app)
            with patch("app.create_word_song_sheet", side_effect=ValueError("Modèle absent")):
                self.generate(app)
            self.assertFalse(app.exception)
            self.assertIn("Modèle absent", app.error[0].value)
            self.assertFalse(app.get("download_button"))
            self.assertEqual(automatic.call_count, 1)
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
