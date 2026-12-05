# Flightdeck — Local App Control

A small, local-only dashboard for launching your Spring Boot and Python projects
in separate macOS Terminal windows.

## Run it

1. Make sure Python 3 is installed.
2. From this folder, run `python3 app.py`.
3. The dashboard opens at <http://127.0.0.1:8765>.
4. Choose **Edit** on a module and enter its optional working folder and command.
   Leave the folder blank to start from your macOS home directory. Then flip the
   switch on to launch it in Terminal.

The first launch creates five editable example modules. Their commands are
starting points; update each path and command to match your projects. For
example:

| Project | Folder | Command |
| --- | --- | --- |
| Spring Boot wrapper | `/Users/you/Projects/orders-api` | `./mvnw spring-boot:run` |
| Spring Boot installed Maven | `/Users/you/Projects/catalog-api` | `mvn spring-boot:run` |
| Python | `/Users/you/Projects/weather-service` | `python3 app.py` |

For Python projects inside this workspace, run them with the shared root
environment and their project-specific `requirements.txt`:

```sh
./run_project.sh <project-directory> <python-script>
```

For example: `./run_project.sh home-weather-station main.py`. This installs
the selected project's requirements into the workspace-root `.venv` before
running its script. The dashboard's **Terminal Commands** can use that command
from the workspace root.

Use **Add module** to add more apps. Configuration is saved in `modules.json` in
this folder. The dashboard binds only to `127.0.0.1`; module commands run as
your macOS user, so only configure commands you trust.
The Terminal launcher carries the dashboard's `PATH` into child sessions and
includes standard Homebrew locations, so Homebrew-installed tools are available.

## Start at login

To start it automatically, add `start_dashboard.command` to
**System Settings → General → Login Items**. It starts the local server and
opens the dashboard in your browser when you log in.

To use a different local port, set `DASHBOARD_PORT` before starting the app.
