"""Application de test navigateur, sans accès ni écriture GitHub.

Lancer depuis la racine :
python -m streamlit run tests/fixtures/visual_editor_app.py --server.headless true
"""

from pathlib import Path
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import app


directory = ROOT / "temp" / "visual-editor-browser"
directory.mkdir(parents=True, exist_ok=True)
song = directory / "psaume_112.md"
if not song.exists():
    song.write_text((ROOT / "chants/psaume_112.md").read_text(encoding="utf-8"), encoding="utf-8")
settings = {"token": "test-only", "publish_password": "test-only", "repository": "test/test", "branch": "main"}
with patch.object(app, "github_setting", side_effect=lambda name, default="": settings.get(name, default)), \
        patch.object(app, "song_catalog", return_value={"chants/psaume_112.md": ("Psaume 112", song)}), \
        patch.object(app, "load_song", side_effect=lambda *args: (song.read_text(encoding="utf-8"), "a" * 40)), \
        patch.object(app, "save_song", return_value="https://example.com/test-commit"):
    app.show_lyrics()
