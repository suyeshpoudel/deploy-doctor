# Deploy Doctor

Deploy Doctor checks the HTTP health endpoint, direct ASGI health endpoint, Redis connection, and WebSocket routes of a Django deployment. Run it from a terminal or use the local FastAPI dashboard to review results and compare runs.

## Install

Requires Python 3.11 or newer.

```sh
git clone https://github.com/suyeshpoudel/deploy-doctor.git
cd deploy-doctor
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
```

## Run the web dashboard

```sh
deploy-doctor serve
```

Open the full single-use link printed in the terminal, including the part after `#`. The dashboard listens on `127.0.0.1:8765` by default. If the port is in use, run `deploy-doctor serve --port 8767`.

In **Overview**, select **Create profile**, enter a profile ID, display name, and HTTP health URL, then choose **Save and preview**. Review the destinations and select **Run checks**. Add ASGI, Redis, or WebSocket endpoints if your deployment uses them. Press `Ctrl+C` in the terminal to stop the dashboard.

## Run checks from the terminal

Generate a `doctor.toml` with a `staging` profile, then edit `http_url` to point to your deployment’s health endpoint. The remaining endpoints are optional. For authenticated Redis, set `redis_env` to the name of an environment variable that holds the connection URL.

```sh
deploy-doctor init
# Edit doctor.toml before running the commands below.
deploy-doctor check --profile staging --preview
deploy-doctor check --profile staging
```

`--preview` lists the destinations without connecting. Use `--config path/to/doctor.toml` to select a different TOML file, `--format json` for JSON output, or `--no-save` to skip saving a run.

```sh
deploy-doctor history --profile staging
deploy-doctor compare BEFORE_RUN_ID AFTER_RUN_ID
deploy-doctor export RUN_ID --format markdown --output report.md
```

Use IDs from `history` in the last two commands. Saved results are stored locally in `~/.deploy-doctor/history.sqlite3` and are also available in the dashboard’s **History** view.
