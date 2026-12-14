# Flightdeck — Local App Control

A small, local-only dashboard for launching your Spring Boot and Python projects
in separate macOS Terminal windows.

## Run it

1. Make sure Python 3 is installed.
2. From this folder, run `python3 app.py`.
3. The dashboard opens at <http://127.0.0.1:8765>.
4. Choose **Edit** on a standard module and enter its optional working folder
   and command. Leave the folder blank to start from your macOS home directory.
   Then flip its switch on to launch it in Terminal.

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

## LLM module

The separate **LLM module** keeps local model servers together instead of
showing each one as a regular app module. Create it from the dashboard, then
configure up to 10 model buttons. Each model has its own display name, optional
working folder, and launch command. Model configurations are saved in
`llm_module.json`.

Only one configured LLM model can run at a time. Turning on a different model
stops the current model first, waits for it to exit, and then launches the
selected command in Terminal. Turning off the selected model stops it and
leaves all models off. If the current model cannot be stopped, the dashboard
does not launch another one.

On first load, existing modules whose launch command directly starts
`llama-server` are moved into the LLM module, retaining their names, commands,
and runtime IDs. They no longer appear as regular modules. Other modules are
unchanged. New `llama-server` commands must be added to the LLM module to keep
the single-active-model behavior.

Use **Add module** to add more standard apps. Standard app configuration is
saved in `modules.json` in this folder. The dashboard binds only to
`127.0.0.1`; module commands run as your macOS user, so only configure commands
you trust.
The Terminal launcher carries the dashboard's `PATH` into child sessions and
includes standard Homebrew locations, so Homebrew-installed tools are available.

### Stopping Spring Boot apps

Use the dashboard switch to stop an app instead of closing its Terminal window.
The dashboard sends Ctrl+C (SIGINT) to the launched command's process group and
waits up to 120 seconds for the whole group to exit. If it does not exit, the
dashboard reports a timeout and does not force-kill it; check the app's Terminal
output and resolve the shutdown problem before starting another instance.

For Spring Boot apps, configure graceful web-server shutdown in that app's
`application.properties`:

```properties
server.shutdown=graceful
spring.lifecycle.timeout-per-shutdown-phase=60s
```

Set the lifecycle timeout to cover the longest expected in-flight work, while
keeping the total shutdown within the dashboard's 120-second wait. Graceful
shutdown cannot preserve work that was never committed to the database; keep
critical updates transactional and verify database backups and durability
separately.

## Start at login

To start it automatically, add `start_dashboard.command` to
**System Settings → General → Login Items**. It starts the local server and
opens the dashboard in your browser when you log in.

To use a different local port, set `DASHBOARD_PORT` before starting the app.
