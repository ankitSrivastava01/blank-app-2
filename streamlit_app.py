"""Streamlit launcher for the InvestoAI dashboard."""

import sys
from pathlib import Path

app_dir = str(Path(__file__).resolve().parent / "investoai")
if app_dir not in sys.path:
    sys.path.insert(0, app_dir)

from scout_embed import show

show()
