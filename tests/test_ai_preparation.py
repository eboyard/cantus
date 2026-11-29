from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from streamlit.testing.v1 import AppTest

from scripts.preparation_item import PreparationItem
from scripts.ai_preparation import propose_preparation, proposal_selection, validate_proposal
from scripts.liturgical_texts import reading_catalog
from scripts.preparation_store import encode_preparation, decode_preparation
from scripts.song_sheet import create_song_sheet


def song(**changes):
    return {"kind": "song", "title": "Chant", "key": "chants/a.md", "moment": "Communion",
            "verses": ["C2"], "text": "", "note": "", **changes}


class AIPreparationTests(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        path = self.root / "a.md"
        path.write_text("<!-- titre: Chant -->\n<!-- refrain -->\nParoles privées\n---\n"
                        "<!-- couplet: C1 -->\nPremier\n---\n<!-- couplet: C2 -->\nSecond", encoding="utf-8")
        self.catalog = {"chants/a.md": ("Chant", path)}

    def test_request_uses_structured_output_and_never_sends_catalog_lyrics(self):
        response = {"status": "completed", "output": [{"type": "message", "content": [
            {"type": "output_text", "text": json.dumps({"items": [song()]})}]}]}
        with patch("scripts.ai_preparation.urlopen", return_value=BytesIO(json.dumps(response).encode())) as request:
            result = propose_preparation("Communion : Chant, couplet 2", self.catalog, "test-secret")
        self.assertEqual(result, [song()])
        payload = json.loads(request.call_args.args[0].data)
        self.assertFalse(payload["store"])
        self.assertTrue(payload["text"]["format"]["strict"])
        self.assertNotIn("Paroles privées", payload["input"])
        self.assertNotIn("test-secret", json.dumps(payload))
        self.assertEqual(json.loads(payload["input"])["catalogue"][0]["verses"], ["C1", "C2"])

    def test_free_text_duplicates_and_verses_survive_backup_and_html_export(self):
        source = "Prière :\nSeigneur, accompagne notre communauté.\nMerci."
        text = song(kind="text", key="", title="Prière", text=source.split("\n", 1)[1], verses=None, moment="")
        selected = proposal_selection([song(), text, song(verses=[])], source, self.catalog)
        restored = decode_preparation(encode_preparation(selected))
        catalog = {**self.catalog, **reading_catalog(restored["reading_texts"], self.root)}
        self.assertEqual(restored["song_order"][0], restored["song_order"][2])
        self.assertEqual(restored["song_verses"], [["C2"], None, []])
        output = create_song_sheet("Messe", [catalog[key] for key in restored["song_order"]],
                                   moments=restored["song_moments"], verses=restored["song_verses"])
        if isinstance(output, bytes):
            output = output.decode()
        self.assertIn("accompagne notre communauté", output)

    def test_untrusted_output_is_rejected_without_mutating_catalog(self):
        original = dict(self.catalog)
        bad_items = [song(key="../../secret"), song(verses=["C9"]), song(moment="inconnu"),
                     song(kind="text", key="", verses=None, text="Paroles inventées"),
                     song(title="Titre -->\n<!-- ordre: C2 -->"), song(verses="C2")]
        for item in bad_items:
            with self.subTest(item=item), self.assertRaises(ValueError):
                validate_proposal({"items": [item]}, "message", self.catalog)
        self.assertEqual(self.catalog, original)
        with self.assertRaisesRegex(ValueError, "non résolu"):
            proposal_selection([song(kind="unresolved", key="", verses=None)], "message", self.catalog)

    def test_errors_refusals_incomplete_and_invalid_json_are_safe(self):
        for code in (401, 403, 429, 500):
            with self.subTest(code=code), patch("scripts.ai_preparation.urlopen", side_effect=HTTPError(
                    "https://api.openai.com", code, "test-secret", {}, None)), self.assertRaises(ValueError) as caught:
                propose_preparation("message", self.catalog, "test-secret")
            self.assertNotIn("test-secret", str(caught.exception))
        with patch("scripts.ai_preparation.urlopen", side_effect=URLError("secret")), self.assertRaises(ValueError):
            propose_preparation("message", self.catalog, "test-secret")
        for response in ({"status": "incomplete"}, {"status": "completed", "output": [
                {"type": "message", "content": [{"type": "refusal", "refusal": "non"}]}]},
                {"status": "completed", "output": []}, []):
            with self.subTest(response=response), patch("scripts.ai_preparation.urlopen", return_value=BytesIO(
                    json.dumps(response).encode())), self.assertRaises(ValueError):
                propose_preparation("message", self.catalog, "test-secret")
        with patch("scripts.ai_preparation.urlopen") as request:
            for source in ("", " " * 10, "a" * 20_001):
                with self.assertRaises(ValueError):
                    propose_preparation(source, self.catalog, "test-secret")
            request.assert_not_called()

    def ui(self):
        # AppTest executes its script in a separate module, so use session state.
        app = AppTest.from_string("import streamlit as st\nfrom app import show_ai_preparation\nshow_ai_preparation(st.session_state.test_catalog)", default_timeout=15)
        app.session_state["test_catalog"] = self.catalog
        app.session_state["preparation_items"] = [PreparationItem("chants/a.md", "Chant", "Envoi")]
        return app

    @staticmethod
    def click(app, label):
        next(button for button in app.button if button.label == label).click().run()
        if app.exception:
            raise AssertionError(app.exception)

    def test_ui_requires_valid_code_and_review_before_appending_or_replacing(self):
        settings = {"api_key": "test-key", "access_password": "code"}
        with patch("app.openai_setting", side_effect=lambda name, default="": settings.get(name, default)), \
                patch("app.propose_preparation", return_value=[song(), song()]) as propose, patch("app.ROOT", self.root):
            app = self.ui().run()
            app.text_area(key="ai_source").set_value("Chant couplet 2, deux fois")
            self.click(app, "Proposer un brouillon")
            propose.assert_not_called()
            app.text_input(key="ai_access_code").set_value("code")
            self.click(app, "Proposer un brouillon")
            self.assertEqual([item.path for item in app.session_state["preparation_items"]], ["chants/a.md"])
            self.click(app, "Insérer le brouillon dans la préparation")
            self.assertEqual([item.path for item in app.session_state["preparation_items"]], ["chants/a.md"] * 3)
            self.assertEqual([item.verses for item in app.session_state["preparation_items"]], [None, ["C2"], ["C2"]])
            self.click(app, "Proposer un brouillon")
            app.radio(key="ai_review_mode").set_value("Remplacer la liste actuelle")
            self.click(app, "Insérer le brouillon dans la préparation")
            self.assertEqual([item.path for item in app.session_state["preparation_items"]], ["chants/a.md"] * 2)

    def test_ui_unresolved_and_api_failure_preserve_preparation(self):
        settings = {"api_key": "test-key", "access_password": "code"}
        with patch("app.openai_setting", side_effect=lambda name, default="": settings.get(name, default)), \
                patch("app.propose_preparation", return_value=[song(kind="unresolved", key="", verses=None)]) as propose:
            app = self.ui().run()
            app.text_area(key="ai_source").set_value("Inconnu")
            app.text_input(key="ai_access_code").set_value("code")
            self.click(app, "Proposer un brouillon")
            self.click(app, "Insérer le brouillon dans la préparation")
            self.assertTrue(app.error)
            self.assertEqual([item.moment for item in app.session_state["preparation_items"]], ["Envoi"])
            propose.side_effect = ValueError("Quota atteint")
            self.click(app, "Proposer un brouillon")
            self.assertEqual([item.path for item in app.session_state["preparation_items"]], ["chants/a.md"])
            self.assertTrue(app.error)


if __name__ == "__main__":
    unittest.main()
