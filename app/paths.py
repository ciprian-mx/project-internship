"""Where things live. Everything personal is under PRIVATE, which git ignores."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "app" / "web"
CONFIG = ROOT / "config"
TEMPLATES = ROOT / "templates"
# INTERNSHIP_DATA points the app at another data folder (used by the demo and the tests).
PRIVATE = Path(os.environ.get("INTERNSHIP_DATA") or ROOT / "private")
