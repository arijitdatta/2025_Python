# Daily Sketch

A small Flask app for finding a daily drawing or painting reference. Choose a date to get a suggested subject and up to nine matching images from Wikimedia Commons. The subject and image results are saved locally in SQLite, so reopening a date shows the same board and subjects are not reused within a six-month window.

The prompts cover landscape, portrait, still life, garden, coastal, and urban subjects, drawing on the artists' broad interests in expressive color, light, and observational painting rather than searching for copyrighted artwork by those artists.

## Run locally

```bash
cd /Users/arijitdatta/Documents/Programming/Python/artist-sketch-habit
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

Open <http://127.0.0.1:5000>. An internet connection is needed to search Wikimedia Commons and load its images. The app does not require an API key. Image results are attributed and link to their Commons source pages; check individual licenses before reusing an image.

The history database is `sketch_history.sqlite3` beside `app.py`. Set `SKETCH_DB_PATH` to use a different database file. To serve the app beyond your own computer, use a production WSGI server rather than Flask's development server.
