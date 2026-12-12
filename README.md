# Python Workspace

This repository contains several independent Python projects. They share one
workspace-level virtual environment at `.venv/`; virtual environments are
ignored by Git and should not be committed.

## Requirements

- Python 3.14 or newer on `PATH` (`python3.14` is used to create `.venv`).
- Run commands from this repository's root directory.

Python 3.14 is required because `PythonZeroToHero` declares `requires-python`
as `>=3.14`.

## Run a project

Use `run_project.sh` with the project directory and the Python arguments to
run. The script installs that project's `requirements.txt` into the shared
`.venv/`, changes into the project directory, and runs the requested command.

```sh
./run_project.sh home-weather-station main.py
./run_project.sh happychat story_vault_app.py
./run_project.sh PolyglotAcademy main.py
./run_project.sh 2025_PythonLearning Day22_NumpyIntro.py
```

To install a project's dependencies without running code, omit the Python
arguments:

```sh
./run_project.sh bank-statement-processor
```

The first run creates `.venv/` if it does not exist. If the existing
environment uses an older Python version, recreate it from the workspace root:

```sh
python3.14 -m venv --clear .venv
```

## Project dependencies

Each project has its own `requirements.txt`, including projects that currently
use only the Python standard library. The workspace launcher installs the
selected project's requirements; running a project directly with another
Python interpreter will not install them automatically.

| Project | Dependency manifest |
| --- | --- |
| `2025_PythonLearning` | `2025_PythonLearning/requirements.txt` |
| `EndoLife` | `EndoLife/requirements.txt` |
| `PolyglotAcademy` | `PolyglotAcademy/requirements.txt` |
| `PythonZeroToHero` | `PythonZeroToHero/requirements.txt` and `PythonZeroToHero/pyproject.toml` |
| `artist-sketch-habit` | `artist-sketch-habit/requirements.txt` |
| `bank-statement-processor` | `bank-statement-processor/requirements.txt` |
| `happychat` | `happychat/requirements.txt` |
| `home-weather-station` | `home-weather-station/requirements.txt` |
| `lan-connected-devices` | `lan-connected-devices/requirements.txt` |
| `marks-administrator` | `marks-administrator/requirements.txt` |
| `my-apps-dashboard` | `my-apps-dashboard/requirements.txt` |
| `python_home_weather_station_engine` | `python_home_weather_station_engine/requirements.txt` |

Because these projects share one environment, installing one project's
requirements can change package versions used by another. Keep each project's
manifest up to date when its dependencies change.
