"""Load the hand-edited weekly market view; never fetch freight rates."""

from datetime import date
import json
import math
from pathlib import Path

MARKET_VIEW_FILE = Path(__file__).resolve().parent / "market_view.json"
DEFAULT_RATES_SOURCE = "Baltic Exchange, as publicly reported, Friday close."


def load_market_view(path=MARKET_VIEW_FILE):
    """Missing files or empty views hide the box; malformed content is an error."""
    try:
        content = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except json.JSONDecodeError as error:
        raise ValueError(f"Invalid market_view.json: {error}") from error
    if not isinstance(content, dict):
        raise ValueError("market_view.json must contain an object.")
    lines = content.get("view", [])
    if not lines:
        return None
    if not isinstance(lines, list) or not all(isinstance(line, str) for line in lines):
        raise ValueError("Market view must be a list of text lines.")
    lines = [line.strip() for line in lines if line.strip()]
    if not lines:
        return None
    try:
        week = date.fromisoformat(content["week_of"])
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError("Market view week_of must be a date in YYYY-MM-DD format.") from error
    rates = content.get("rates", [])
    if not isinstance(rates, list):
        raise ValueError("Market view rates must be a list.")
    for rate in rates:
        if not isinstance(rate, dict):
            raise ValueError("Each rate must contain label, value, unit and change_pct.")
        for field in ("label", "unit"):
            if not isinstance(rate.get(field), str) or not rate[field].strip():
                raise ValueError(f"Each rate needs a non-empty {field}.")
        value = rate.get("value")
        if type(value) not in (int, float) or not math.isfinite(value):
            raise ValueError("Rate value must be a finite number.")
        change = rate.get("change_pct")
        if change is not None and (type(change) not in (int, float) or not math.isfinite(change)):
            raise ValueError("Rate change_pct must be a finite number or null.")
    source = content.get("rates_source", DEFAULT_RATES_SOURCE)
    if not isinstance(source, str) or not source.strip():
        raise ValueError("Market view rates_source must be non-empty text.")
    return {"week_of": week.isoformat(), "view": lines, "rates": rates, "rates_source": source.strip()}
