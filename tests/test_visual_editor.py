from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from pptx import Presentation

from scripts.lyrics_format import editor_html_to_markdown, formatted_lines, lyrics_html
from scripts.markdown_to_pptx import build_slides, convert, plain_text
from scripts.print_song_sheet import _lyrics, create_print_song_sheet
from scripts.song_sheet import create_song_sheet
from scripts.visual_editor import merge_sections, split_sections, visual_song_editor, section_order


class VisualEditorTests(unittest.TestCase):
    def test_catalog_is_preserved_without_modifications(self):
        for path in (Path(__file__).resolve().parents[1] / "chants").rglob("*.md"):
            with self.subTest(path=path.name):
                text = path.read_text(encoding="utf-8")
                self.assertEqual(merge_sections(text, {}), text)
                self.assertEqual(merge_sections(text, {}, section_order(text)), text)

    def test_psalm_reordering_preserves_strophes_and_metadata(self):
        document = (Path(__file__).resolve().parents[1] / "chants/psaume_112.md").read_text(encoding="utf-8")
        self.assertEqual(section_order(document), ["0", "1", "2", "3", "4"])
        changed = merge_sections(document, {}, ["1", "0", "2", "3", "4"])
        self.assertEqual(build_slides(changed), [build_slides(document)[i] for i in [1, 0, 2, 3, 4]])
        self.assertEqual(changed.replace("ordre: C2 C1", "ordre: C1 C2"), document)

    def test_add_strophe_to_psalm_and_reorder_it(self):
        document = (Path(__file__).resolve().parents[1] / "chants/psaume_112.md").read_text(encoding="utf-8")
        additions = [{"id": "new-1", "html": "Nouvelle ligne<br><b>Fin <u>é</u>ditée</b>"}]
        result = merge_sections(document, {}, additions=additions)
        self.assertEqual(build_slides(result)[:5], build_slides(document))
        self.assertEqual(len(build_slides(result)), 6)
        self.assertIn("<!-- couplet: C6 -->", result)
        self.assertIn("<!-- ordre: C1 C2 C3 C4 C5 C6 -->", result)
        self.assertIn("**<u>é</u>**", result)
        self.assertEqual(result.split("\n\n---\n\n<!-- couplet: C6 -->")[0].replace(
            "ordre: C1 C2 C3 C4 C5 C6", "ordre: C1 C2 C3 C4 C5"), document)
        reordered = merge_sections(document, {}, ["0", "new-1", "1", "2", "3", "4"], additions)
        self.assertEqual(build_slides(reordered)[1], build_slides(result)[-1])

    def test_add_strophe_to_every_catalog_song_preserves_existing_passages(self):
        for path in (Path(__file__).resolve().parents[1] / "chants").rglob("*.md"):
            with self.subTest(path=path.name):
                document = path.read_text(encoding="utf-8-sig")
                additions = [{"id": "new-1", "html": "Nouvelle strophe"}]
                result = merge_sections(document, {}, additions=additions)
                self.assertEqual(build_slides(result), build_slides(document) + ["Nouvelle strophe"])

    def test_add_strophes_keeps_refrain_repetitions_and_uses_unused_identifiers(self):
        document = "<!-- refrain -->\nRefrain\n---\n<!-- couplet: C7 -->\nUn\n---\nDeux"
        additions = [{"id": "new-3", "html": "Trois"}, {"id": "new-4", "html": "Quatre"}]
        result = merge_sections(document, {}, additions=additions)
        self.assertEqual(build_slides(result), build_slides(document) + ["Trois", "Quatre"])
        self.assertIn("<!-- ordre: R C7 R C2 C8 C9 -->", result)
        self.assertEqual(merge_sections(document, {}, additions=[]), document)

    def test_invalid_additions_and_orders_are_rejected(self):
        for additions in ({}, [None], [{"id": "0", "html": "Texte"}],
                          [{"id": "new-1", "html": None}],
                          [{"id": "new-1", "html": "A"}, {"id": "new-1", "html": "B"}]):
            with self.subTest(additions=additions), self.assertRaises(ValueError):
                merge_sections("Paroles", {}, additions=additions)
        for order in (["0"], ["0", "new-2"], ["0", "new-1", "new-1"]):
            with self.subTest(order=order), self.assertRaises(ValueError):
                merge_sections("Paroles", {}, order, [{"id": "new-1", "html": "Suite"}])

    def test_blank_added_strophe_stays_in_draft_but_cannot_be_exported(self):
        result = merge_sections("Paroles", {}, additions=[{"id": "new-1", "html": "<br>"}])
        self.assertIn("<!-- couplet: C2 -->", result)
        with self.assertRaises(ValueError):
            build_slides(result)

    def test_reordering_keeps_automatic_refrain_repetitions(self):
        document = "<!-- refrain -->\nRefrain\n---\n<!-- couplet -->\nUn\n---\n<!-- couplet -->\nDeux"
        self.assertEqual(section_order(document), ["0", "1", "0", "2"])
        changed = merge_sections(document, {}, ["1", "0", "2", "0"])
        self.assertEqual(build_slides(changed), ["Un", "Refrain", "Deux", "Refrain"])
        for invalid in (["0", "1", "2"], ["0", "1", "0", "3"], "012", [0, 1, 0, 2]):
            with self.subTest(order=invalid), self.assertRaises(ValueError):
                merge_sections(document, {}, invalid)

    def test_structure_stays_hidden_and_order_is_preserved(self):
        text = "<!-- ordre: C1 R C1 -->\n\n<!-- refrain -->\nRefrain\n\n---\n\n<!-- couplet: C1 -->\nCouplet\n"
        sections = split_sections(text)
        self.assertEqual([section.label for section in sections], ["Refrain", "Couplet 1"])
        self.assertEqual(sections[0].text, "Refrain")
        result = merge_sections(text, {"1": "<b>Paroles</b> et <u>suite</u>"})
        self.assertIn("<!-- ordre: C1 R C1 -->", result)
        self.assertIn("<!-- couplet: C1 -->", result)
        self.assertEqual(build_slides(result), ["**Paroles** et <u>suite</u>", "Refrain", "**Paroles** et <u>suite</u>"])

    def test_bold_and_underline_can_overlap_without_visible_syntax(self):
        markdown = editor_html_to_markdown("<div>Mon <b>chant <u>joyeux</u></b></div><div>Deuxième ligne</div>")
        self.assertEqual(plain_text(markdown), "Mon chant joyeux\nDeuxième ligne")
        html = lyrics_html(markdown)
        self.assertIn("<b><u>joyeux</u></b>", html)
        self.assertNotIn("**", html)
        self.assertIn("<br>Deuxième ligne", html)

    def test_text_and_paste_cannot_inject_html_or_song_directives(self):
        markdown = editor_html_to_markdown('<script>alert(1)</script><b onclick="bad()">OK</b><img src=x onerror="bad()">&lt;!-- refrain --&gt; * _ &amp;')
        self.assertNotIn("alert", markdown)
        self.assertNotIn("onclick", markdown)
        self.assertNotIn("<img", markdown)
        self.assertNotIn("<!--", markdown)
        html = lyrics_html(markdown)
        self.assertIn("&lt;!-- refrain --&gt;", html)
        self.assertIn("* _ &amp;", html)
        self.assertNotIn("<script", html)

    def test_newlines_and_leading_spaces_in_bold_are_valid_markdown(self):
        markdown = editor_html_to_markdown("<b> un chant <br> une suite </b>")
        self.assertEqual(plain_text(markdown), "un chant\n une suite")
        self.assertTrue(all(fragment.bold for line in formatted_lines(markdown) for fragment in line if fragment.text.strip()))

    def test_invalid_component_changes_are_rejected(self):
        for value in ({"8": "x"}, {"-1": "x"}, {"0": None}, []):
            with self.subTest(value=value), self.assertRaises(ValueError):
                merge_sections("Paroles", value)

    def test_markdown_syntax_typed_as_text_does_not_change_song_structure(self):
        text = "# Titre\n---\n[texte](lien)\n**étoiles**"
        markdown = editor_html_to_markdown(text)
        self.assertEqual(len(build_slides(markdown)), 1)
        self.assertEqual(plain_text(markdown), text)

    def test_save_event_is_processed_once_but_draft_remains_available(self):
        value = {"event_id": "once", "action": "save", "changes": {"0": "<u>Texte</u>"}}
        with patch("scripts.visual_editor._component", return_value=value), \
                patch("scripts.visual_editor.st.session_state", {}):
            self.assertEqual(visual_song_editor("Texte", key="test"), ("<u>Texte</u>", "save"))
            self.assertEqual(visual_song_editor("Texte", key="test"), ("<u>Texte</u>", ""))

    def test_html_pdf_and_powerpoint_keep_bold_and_underline(self):
        text = "**<u>Mot accentué</u>** et suite"
        with TemporaryDirectory() as directory:
            source = Path(directory) / "song.md"
            source.write_text(text, encoding="utf-8")
            songs = [("Chant", source)]
            html = create_song_sheet("Messe", songs).decode()
            self.assertIn("<strong><u>Mot accentué</u></strong>", html)
            self.assertIn("<b><u>Mot accentué</u></b>", _lyrics(text))
            pdf, pages = create_print_song_sheet("Messe", songs)
            self.assertTrue(pdf.startswith(b"%PDF"))
            self.assertGreaterEqual(pages, 1)
            target = Path(directory) / "song.pptx"
            convert(source, target)
            pptx = Presentation(BytesIO(target.read_bytes()))
            runs = pptx.slides[0].shapes[0].text_frame.paragraphs[0].runs
            self.assertEqual(runs[0].text, "Mot accentué")
            self.assertTrue(runs[0].font.bold)
            self.assertTrue(runs[0].font.underline)
