"""Prize Bond Checker.

Run:  uv run uvicorn main:app --reload
Then open http://127.0.0.1:8000 in your browser.
"""

from pricebond.app import app

__all__ = ["app"]
