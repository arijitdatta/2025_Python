# Polyglot Academy

A lightweight, local-first language school with a browser-based interface
served by Python's standard-library HTTP server. Create and switch between
language profiles, study through structured sessions, and keep your progress
in readable JSON.

## Requirements and setup

- macOS on Apple Silicon.
- Python 3.10+.
- A local `llama.cpp` OpenAI-compatible server at `http://localhost:8080/v1`
  (configurable in the app).

```sh
cd PolyglotAcademy
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
python main.py
```

`python main.py` starts the local app and opens it in your browser. Use the
profile selector, tabs, and buttons for every operation—there are no
subcommands. The UI binds to localhost only; leave the terminal open while the
app is running and press Ctrl+C to stop it.

Start the local model server in another terminal, for example:

```sh
llama-server -m /path/to/model.gguf --host 127.0.0.1 --port 8080
```

Gemini is optional. In Google AI Studio, open **Get API key**, create or choose
a key/project, and copy the API key. Paste that key into the Gemini section of
the **Settings** tab (or add `GEMINI_API_KEY` to `PolyglotAcademy/.env`
manually). The app discovers available models from the Gemini API at startup
and routes routine versus complex tasks automatically; you do not enter model
identifiers. Active free-tier limits are account/project specific and should be
checked in Google AI Studio. `.env` is ignored by Git.

## Using the application

- **Dashboard:** create/switch profiles, view the course milestone outline,
  course progress, class objectives, and saved class logs. Week/class labels are
  planning markers, not a guarantee or estimate of how quickly CEFR levels are
  reached. C1/C2 mastery requires substantial study and practice. German refresher
  profiles show the 15-question C1/C2 placement diagnostic.
- **Study:** start Reading, Listening, or Speaking for the currently active
  class. Reading aids can be toggled for Japanese. Reading/listening comprehension
  answers and speaking feedback are saved in class history.
- **Homework:** paste a submission or open a `.txt`/`.md` file. Grading explains
  exact errors, adds recurring issues to the mistake ledger, and unlocks the
  next session.
- **Mistake ledger:** review recurring errors and their remediation drills.
- **Settings:** select local, Gemini, or hybrid inference; configure the local
  server/model and whisper.cpp paths; and check for Hugging Face model updates.
  The local model name is saved per language profile, so Japanese and European
  language profiles can use different models on the same local server.

Model calls, homework grading, diagnostics, recording, and audio playback run in
the background so the window remains responsive. Listening scripts are not
shown before playback and quiz completion.

## Learning tracks

The **Refresher / Mastery** track is intended for advanced learners rebuilding
C1/C2 ability. German profiles start with a 15-item diagnostic covering
Konjunktiv I/II, Nominalisierung, idioms, stylistic nuance, and register; the
result customizes the multi-week restoration syllabus.

The **Zero-to-Hero** track begins at A1. Italian starts with pronunciation,
greetings, and articles; Japanese starts with sounds and Hiragana/Katakana,
then builds through CEFR milestones.

## Offline audio

Listening lessons use macOS `say` to generate audio and `afplay` to play it.
Install additional voices in **System Settings → Accessibility → Spoken
Content → System Voice → Manage Voices**. Polyglot Academy prefers Anna/Petra
(German), Alice/Luca (Italian), and Kyoko/Otoya (Japanese), then chooses an
installed voice for the language.

Speaking practice records locally with `sounddevice` and `scipy`, then invokes
`whisper.cpp`. Build it and download a model, for example:

```sh
git clone https://github.com/ggerganov/whisper.cpp.git
cd whisper.cpp
cmake -B build
cmake --build build --config Release -j
./models/download-ggml-model.sh base
```

Set `whisper_cpp_path`, `whisper_model_path`, and `recording_seconds` in the
**Settings** tab. Microphone audio is kept in a temporary directory and removed
after transcription.

## Hugging Face checks and local state

Profiles may optionally store a Hugging Face repository and GGUF filename.
Startup and the **Check model updates** button query the public Hugging Face
model API with a short timeout. Network failures are shown as offline status
and do not prevent study. Set `local_model_sha256` or
`local_model_last_modified` in `config.json` for local/remote comparison.

```text
data/
  active_profile.json
  German/
    profile.json
    syllabus.json
    mistake_ledger.json
    diagnostic.json
    history/
```

JSON writes are sorted, indented, UTF-8, and atomic. Commit `data/` to
version-control study state; do not commit `.env` or private model weights.
