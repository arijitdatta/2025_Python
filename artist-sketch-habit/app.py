from __future__ import annotations

import calendar
import html
import json
import os
import sqlite3
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from flask import Flask, render_template, request


APP_DIR = Path(__file__).resolve().parent
DATABASE = Path(os.environ.get("SKETCH_DB_PATH", APP_DIR / "sketch_history.sqlite3"))
COMMONS_API = "https://commons.wikimedia.org/w/api.php"
OPENVERSE_API = "https://api.openverse.org/v1/images/"
USER_AGENT = "ArtistSketchHabit/1.0 (daily art reference search)"

# A varied set of accessible subjects inspired by landscape, portrait, still-life,
# and plein-air painting. These are subject prompts, not searches for the artists.
SUBJECTS = (
    ("Landscape", "Misty mountain lake"),
    ("Still life", "Citrus and glass bottles"),
    ("Portrait", "Older face in soft window light"),
    ("Garden", "Roses after rain"),
    ("Coastal", "Boats in a quiet harbor"),
    ("Landscape", "Golden fields at dusk"),
    ("Still life", "Ceramic jug with pears"),
    ("Portrait", "Child reading by a window"),
    ("Urban sketch", "Old European street corner"),
    ("Garden", "Dahlias in a garden"),
    ("Coastal", "Rocky shore at low tide"),
    ("Landscape", "Snow-covered pine forest"),
    ("Still life", "Lemons on a striped cloth"),
    ("Portrait", "Woman with a hat in profile"),
    ("Urban sketch", "Weathered doorway and stone wall"),
    ("Garden", "Sunflowers in a field"),
    ("Coastal", "Lighthouse on a headland"),
    ("Landscape", "River bend through autumn trees"),
    ("Still life", "Apples and a folded linen"),
    ("Portrait", "Man with a beard in side light"),
    ("Garden", "Garden path beneath a leafy arch"),
    ("Coastal", "Fishing boats on a misty morning"),
    ("Landscape", "Cottage among rolling hills"),
    ("Still life", "Blue-and-white bowl with peaches"),
    ("Urban sketch", "Rainy cafe street"),
    ("Garden", "Wildflowers beside a country lane"),
    ("Coastal", "Cliffs above a turquoise sea"),
    ("Landscape", "Reflections in a quiet pond"),
    ("Still life", "Flowers in a glass vase"),
    ("Portrait", "Woman in a red scarf"),
    ("Landscape", "Alpine lake beneath a storm"),
    ("Coastal", "Sailing boats returning at sunset"),
    ("Still life", "Copper kettle beside red apples"),
    ("Portrait", "Elderly fisherman looking upward"),
    ("Garden", "Roses climbing a weathered trellis"),
    ("Urban sketch", "Market awning and crowded doorway"),
    ("Landscape", "Distant peaks in morning haze"),
    ("Coastal", "Sea cliffs with breaking surf"),
    ("Still life", "Glass jar of wildflowers"),
    ("Portrait", "Artist wearing a dark studio apron"),
    ("Garden", "Lavender beside a stone path"),
    ("Urban sketch", "Corner bookshop in afternoon light"),
    ("Landscape", "Fog drifting across pine-covered hills"),
    ("Coastal", "Rowboats tied near a wooden pier"),
    ("Still life", "White pitcher with oranges"),
    ("Portrait", "Young musician holding a violin"),
    ("Garden", "Iris bed after a summer shower"),
    ("Urban sketch", "Bicycle beneath a wrought-iron balcony"),
    ("Landscape", "Winding trail through golden grass"),
    ("Coastal", "Waves around a rocky inlet"),
    ("Still life", "Bread and pears on a wooden table"),
    ("Portrait", "Woman turning toward soft side light"),
    ("Garden", "Poppies in a windswept meadow"),
    ("Urban sketch", "Sunlit steps beside an old fountain"),
    ("Landscape", "River valley at the close of day"),
    ("Coastal", "Fishing village on a steep hillside"),
    ("Still life", "Open sketchbook, pencils, and berries"),
    ("Portrait", "Man in profile against a window"),
    ("Garden", "Hydrangeas surrounding a garden bench"),
    ("Urban sketch", "Tram stop on a narrow city street"),
    ("Landscape", "Oak grove casting long shadows"),
    ("Coastal", "Sand dunes above a quiet bay"),
    ("Still life", "Clear wine glasses in warm sunlight"),
    ("Portrait", "Child resting chin on folded hands"),
    ("Garden", "Nasturtiums spilling over a stone wall"),
    ("Urban sketch", "Market cart in a shaded alley"),
    ("Landscape", "Clouds gathering over desert mesas"),
    ("Coastal", "Weathered lighthouse in sea mist"),
    ("Still life", "Green vase with dried grasses"),
    ("Portrait", "Woman laughing in open window light"),
    ("Garden", "Sunlit greenhouse and climbing vines"),
    ("Urban sketch", "Red awning outside a neighborhood bakery"),
    ("Landscape", "Snowy stream beneath bare trees"),
    ("Coastal", "Pelicans circling a small harbor"),
    ("Still life", "Tea set with sliced peaches"),
    ("Portrait", "Older woman in a patterned head scarf"),
    ("Garden", "Tomatoes and herbs in raised beds"),
    ("Urban sketch", "Fire escape against a brick facade"),
    ("Landscape", "High desert road at evening"),
    ("Coastal", "Canoe pulled onto a sandy shore"),
    ("Still life", "Shells and driftwood on linen"),
    ("Portrait", "Bearded man seated in dramatic light"),
    ("Garden", "Peonies in a ceramic bucket"),
    ("Urban sketch", "Umbrellas along a rainy promenade"),
    ("Landscape", "Moonlit mountains with pine silhouettes"),
    ("Coastal", "Rock arch above a calm inlet"),
    ("Still life", "Candles and autumn leaves"),
    ("Portrait", "Young person sketching outdoors"),
    ("Landscape", "Dawn light across a snowy valley"),
    ("Urban sketch", "Pedestrian bridge over a canal"),
)

app = Flask(__name__)


def connect_db() -> sqlite3.Connection:
    DATABASE.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DATABASE)
    connection.row_factory = sqlite3.Row
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS sessions (
            sketch_date TEXT PRIMARY KEY,
            theme TEXT NOT NULL,
            subject TEXT NOT NULL,
            images_json TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    return connection


def subtract_months(day: date, months: int) -> date:
    month_index = day.year * 12 + day.month - 1 - months
    year, month_zero_based = divmod(month_index, 12)
    month = month_zero_based + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def choose_subject(sketch_date: date, used_subjects: set[str]) -> tuple[str, str] | None:
    start = sketch_date.toordinal() % len(SUBJECTS)
    for offset in range(len(SUBJECTS)):
        theme, subject = SUBJECTS[(start + offset) % len(SUBJECTS)]
        if subject.casefold() not in used_subjects:
            return theme, subject
    return None


def recently_used_subjects(connection: sqlite3.Connection, sketch_date: date) -> set[str]:
    lower_bound = subtract_months(sketch_date, 6).isoformat()
    upper_bound = subtract_months(sketch_date, -6).isoformat()
    rows = connection.execute(
        """
        SELECT subject FROM sessions
        WHERE sketch_date >= ? AND sketch_date <= ?
        """,
        (lower_bound, upper_bound),
    )
    return {row["subject"].casefold() for row in rows}


class _TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


def _plain_text(value: str) -> str:
    extractor = _TextExtractor()
    extractor.feed(value)
    return " ".join(html.unescape(" ".join(extractor.parts)).split()).strip()


def _search_queries(subject: str) -> list[str]:
    queries = [subject]
    for separator in (
        " in ",
        " at ",
        " after ",
        " beside ",
        " beneath ",
        " above ",
        " through ",
        " under ",
        " on ",
        " around ",
        " near ",
        " by ",
        " with ",
    ):
        prefix, separator, _ = subject.partition(separator)
        if separator and prefix.strip():
            queries.append(prefix.strip())
            break
    return queries


def search_commons(subject: str) -> list[dict[str, str]]:
    for query in _search_queries(subject):
        params = urlencode(
            {
                "action": "query",
                "generator": "search",
                "gsrsearch": f"filetype:bitmap {query}",
                "gsrnamespace": 6,
                "gsrlimit": 9,
                "prop": "imageinfo",
                "iiprop": "url|extmetadata",
                "iiurlwidth": 800,
                "format": "json",
                "formatversion": 2,
            }
        )
        req = Request(
            f"{COMMONS_API}?{params}",
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        )
        with urlopen(req, timeout=15) as response:
            payload = json.load(response)

        images = []
        for page in payload.get("query", {}).get("pages", []):
            image_info = (page.get("imageinfo") or [{}])[0]
            image_url = image_info.get("thumburl") or image_info.get("url")
            if not image_url:
                continue
            metadata = image_info.get("extmetadata", {})
            artist = metadata.get("Artist", {}).get("value", "")
            license_name = metadata.get("LicenseShortName", {}).get("value", "")
            images.append(
                {
                    "title": page.get("title", "Wikimedia Commons image"),
                    "url": image_url,
                    "page_url": image_info.get("descriptionurl", ""),
                    "credit": _plain_text(artist) or "Wikimedia Commons contributor",
                    "license": _plain_text(license_name) or "See source page",
                    "source": "Wikimedia Commons",
                }
            )
            if len(images) == 9:
                break
        if images:
            return images
    return []


def search_openverse(subject: str) -> list[dict[str, str]]:
    for query in _search_queries(subject):
        params = urlencode({"q": query, "page_size": 9})
        req = Request(
            f"{OPENVERSE_API}?{params}",
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        )
        with urlopen(req, timeout=15) as response:
            payload = json.load(response)

        images = []
        for result in payload.get("results", []):
            image_url = result.get("thumbnail") or result.get("url")
            page_url = result.get("foreign_landing_url")
            if not image_url or not page_url:
                continue

            license_code = result.get("license") or ""
            license_version = result.get("license_version") or ""
            if license_code.lower() == "cc0":
                license_name = "CC0"
            elif license_code.lower() == "pdm":
                license_name = "Public Domain Mark"
            elif license_code:
                license_name = f"CC {license_code.upper()}"
            else:
                license_name = "See source page"
            if license_version and license_code.lower() not in {"cc0", "pdm"}:
                license_name = f"{license_name} {license_version}"

            images.append(
                {
                    "title": result.get("title") or "Openverse image",
                    "url": image_url,
                    "page_url": page_url,
                    "credit": _plain_text(result.get("creator") or "")
                    or "Unknown creator",
                    "license": license_name,
                    "source": "Openverse",
                }
            )
            if len(images) == 9:
                break
        if images:
            return images
    return []


def search_images(subject: str) -> list[dict[str, str]]:
    images = []
    failed_sources = []
    for source, search in (
        ("Wikimedia Commons", search_commons),
        ("Openverse", search_openverse),
    ):
        try:
            images.extend(search(subject))
        except (OSError, ValueError):
            app.logger.exception("%s image search failed", source)
            failed_sources.append(source)

    if not images and failed_sources:
        raise OSError(
            f"Image search failed for {', '.join(failed_sources)}."
        )

    unique_images = []
    seen_sources = set()
    for image in images:
        identity = image.get("page_url") or image["url"]
        if identity in seen_sources:
            continue
        seen_sources.add(identity)
        unique_images.append(image)
    return unique_images


def get_saved_session(connection: sqlite3.Connection, sketch_date: str):
    row = connection.execute(
        "SELECT theme, subject, images_json FROM sessions WHERE sketch_date = ?",
        (sketch_date,),
    ).fetchone()
    if row is None:
        return None
    return {
        "theme": row["theme"],
        "subject": row["subject"],
        "images": json.loads(row["images_json"]),
    }


@app.route("/", methods=["GET", "POST"])
def index():
    selected_date = request.form.get("sketch_date", date.today().isoformat())
    result = None
    error = None

    if request.method == "POST":
        try:
            sketch_date = date.fromisoformat(selected_date)
        except ValueError:
            error = "Please enter a valid date."
        else:
            connection = connect_db()
            try:
                result = get_saved_session(connection, selected_date)
                if result is None:
                    used_subjects = recently_used_subjects(connection, sketch_date)
                    suggestion = choose_subject(sketch_date, used_subjects)
                    if suggestion is None:
                        error = "All available subjects were used recently. Try a date at least six months away."
                    else:
                        theme, subject = suggestion
                        try:
                            images = search_images(subject)
                        except (OSError, ValueError) as exc:
                            app.logger.exception("Reference image search failed")
                            error = f"Image search failed: {exc}"
                        else:
                            if not images:
                                error = "No reference images were found. Please try again later."
                            else:
                                result = {"theme": theme, "subject": subject, "images": images}
                                connection.execute(
                                    """
                                    INSERT INTO sessions (sketch_date, theme, subject, images_json)
                                    VALUES (?, ?, ?, ?)
                                    """,
                                    (selected_date, theme, subject, json.dumps(images)),
                                )
                                connection.commit()
            finally:
                connection.close()

    return render_template(
        "index.html",
        selected_date=selected_date,
        result=result,
        error=error,
    )


if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1")
