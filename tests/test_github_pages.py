from base64 import b64decode, b64encode
from dataclasses import replace
from html.parser import HTMLParser
from datetime import date
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile
from xml.etree import ElementTree

from streamlit.testing.v1 import AppTest

from ui_helpers import set_preparation_value

from scripts.github_pages import create_parish_index, prepare_pages_export, save_pages_export


class GitHubPagesTests(unittest.TestCase):
    def test_parish_index_escapes_name_sorts_dates_and_handles_empty_parish(self):
        html = create_parish_index('Saint <Pierre> & Paul', ["2026-10-18", "2026-10-25", "2026-10-18"]).decode()
        self.assertIn("Saint &lt;Pierre&gt; &amp; Paul", html)
        self.assertEqual(html.count('data-date="2026-10-18"'), 1)
        self.assertLess(html.index('data-date="2026-10-25"'), html.index('data-date="2026-10-18"'))
        self.assertIn("18/10/2026", html)
        self.assertIn("Aucune feuille", create_parish_index("Quincy-sous-Sénart", []).decode())

    def test_index_contains_downloadable_qr_for_each_sheet_on_configured_site(self):
        class Images(HTMLParser):
            def __init__(self):
                super().__init__()
                self.images = []
                self.downloads = []

            def handle_starttag(self, tag, attrs):
                attrs = dict(attrs)
                if tag == "img":
                    self.images.append(attrs)
                if tag == "a" and "download" in attrs:
                    self.downloads.append(attrs)

        days = ["2026-10-18", "2026-10-25"]
        for parish in ("Quincy-sous-Sénart", "Boussy-saint-Antoine"):
            with self.subTest(parish=parish):
                exports = [prepare_pages_export(b"HTML", parish, date.fromisoformat(day),
                           "https://chants.example.org/autre-site/") for day in reversed(days)]
                html = create_parish_index(parish, days, parish_url=exports[0].parish_url).decode()
                parser = Images()
                parser.feed(html)
                self.assertEqual(html.count("<details>"), 2)
                self.assertNotIn("<details open", html)
                self.assertEqual(len(parser.images), 2)
                self.assertEqual(len(parser.downloads), 2)
                for image, download, export in zip(parser.images, parser.downloads, exports):
                    self.assertEqual(b64decode(image["src"].split(",", 1)[1]), export.qr)
                    self.assertEqual(download["href"], image["src"])
                    self.assertIn(export.path.split("/")[1], download["download"])
                    self.assertTrue(image["alt"])
        self.assertNotIn("<details>", create_parish_index("Quincy-sous-Sénart", []).decode())

    def test_local_index_qr_uses_configured_publication_address(self):
        export = prepare_pages_export(b"HTML", "Quincy-sous-Sénart", date(2026, 11, 8),
                                      "https://chants.example.org/paroisses/")
        with TemporaryDirectory() as directory:
            target = save_pages_export(export, Path(directory))
            index = (target.parent.parent / "index.html").read_text(encoding="utf-8")
            self.assertIn(b64encode(export.qr).decode("ascii"), index)

    def prepare(self, document=b"<!doctype html><html>Paroles</html>", parish="Sainte-Thérèse Lyon", day=date(2026, 10, 18)):
        return prepare_pages_export(document, parish, day, "https://eboyard.github.io/cantus/")

    def test_archive_and_url_preserve_parish_date_and_document(self):
        export = self.prepare()
        self.assertEqual(export.url, "https://eboyard.github.io/cantus/sainte-therese-lyon/2026-10-18/")
        with ZipFile(BytesIO(export.archive)) as archive:
            self.assertEqual(set(archive.namelist()), {
                "docs/sainte-therese-lyon/2026-10-18/index.html",
                "docs/sainte-therese-lyon/2026-10-18/qr.svg", "docs/.nojekyll",
            })
            self.assertEqual(archive.read("docs/sainte-therese-lyon/2026-10-18/index.html"), export.document)
            self.assertEqual(archive.read("docs/sainte-therese-lyon/2026-10-18/qr.svg"), export.qr)
        self.assertEqual(ElementTree.fromstring(export.qr).tag, "{http://www.w3.org/2000/svg}svg")

    def test_replacement_is_explicit_and_keeps_other_sheets(self):
        with TemporaryDirectory() as directory:
            root = Path(directory) / "docs"
            export = self.prepare()
            target = save_pages_export(export, root)
            next_week = save_pages_export(self.prepare(day=date(2026, 10, 25)), root)
            other_parish = save_pages_export(self.prepare(parish="Saint-Pierre"), root)
            with self.assertRaisesRegex(ValueError, "existe déjà"):
                save_pages_export(replace(export, document=b"Nouveau"), root)
            self.assertEqual(target.read_bytes(), export.document)
            save_pages_export(replace(export, document=b"Nouveau"), root, replace=True)
            self.assertEqual(target.read_bytes(), b"Nouveau")
            self.assertEqual(next_week.read_bytes(), export.document)
            self.assertEqual(other_parish.read_bytes(), export.document)
            self.assertTrue((root / ".nojekyll").exists())
            index = (root / "sainte-therese-lyon/index.html").read_text(encoding="utf-8")
            self.assertEqual(index.count('data-date="2026-10-18"'), 1)
            self.assertIn('data-date="2026-10-25"', index)
            self.assertNotIn("Saint-Pierre", index)

    def test_invalid_configuration_and_escaping_output_path_are_rejected(self):
        for url in ("", "http://example.org", "https://site.org/?query=1", "https://site.org/#fragment", "https://user:secret@site.org"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                prepare_pages_export(b"HTML", "Saint-Pierre", date(2026, 10, 18), url)
        with self.assertRaises(ValueError):
            self.prepare(parish="   ")
        with TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):
                save_pages_export(replace(self.prepare(), path="../../ailleurs"), Path(directory) / "docs")

    def test_streamlit_export_without_zip_download_or_local_save(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "chant.md"
            source.write_text("**Gloire à Toi !**", encoding="utf-8")
            with patch("app.ROOT", root), patch("app.song_catalog", return_value={"chant": ("Un chant", source)}):
                app = AppTest.from_string("from app import main\nmain()")
                set_preparation_value(app, "song_order", ["chant"])
                app.session_state["celebration_date"] = date(2026, 10, 18)
                app.run()
                next(button for button in app.button if button.label == "Générer les documents").click().run()
                self.assertEqual(app.selectbox(key="pages_parish").options, ["Boussy-saint-Antoine", "Quincy-sous-Sénart"])
                app.selectbox(key="pages_parish").select("Quincy-sous-Sénart")
                app.run()
                next(button for button in app.button if button.label == "Générer les documents").click().run()
                self.assertEqual(len(app.exception), 0)
                self.assertEqual(len(app.error), 0)
                export = app.session_state["pages_export"][1]
                self.assertIn(b"<strong>Gloire", export.document)
                self.assertIn("18/10/2026", export.document.decode("utf-8"))
                self.assertIn("Quincy-sous-Sénart", export.document.decode("utf-8"))
                self.assertEqual(export.url, "https://eboyard.github.io/cantus/quincy-sous-senart/2026-10-18/")
                self.assertFalse(app.get("image"))
                self.assertFalse(app.code)
                self.assertFalse(any(button.label == "Enregistrer dans docs/" for button in app.button))
                self.assertFalse(any(expander.label == "Enregistrer les fichiers dans ce dépôt local" for expander in app.expander))
                self.assertFalse(any(button.proto.label == "Télécharger les fichiers pour GitHub Pages (.zip)"
                                     for button in app.get("download_button")))
                self.assertFalse(any(button.proto.label == "Télécharger le QR code à imprimer (.svg)"
                                    for button in app.get("download_button")))
                app.selectbox(key="pages_parish").select("Boussy-saint-Antoine").run()
                self.assertFalse(any(button.label == "Enregistrer dans docs/" for button in app.button))


if __name__ == "__main__":
    unittest.main()
