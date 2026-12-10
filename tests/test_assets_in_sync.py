"""The hourly build copies tracker/assets/* over docs/, so edits made only in docs/ get undone."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_docs_copies_match_assets():
    for f in (ROOT / "tracker" / "assets").iterdir():
        docs = ROOT / "docs" / f.name
        assert docs.exists() and docs.read_bytes() == f.read_bytes(), (
            f"docs/{f.name} differs from tracker/assets/{f.name}; edit the asset and copy it to docs/")
