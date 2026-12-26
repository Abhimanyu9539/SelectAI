# Select AI backend: commands

Every command for setting up and running the backend, in the order you run them on a fresh machine.

Unless a step says otherwise, run commands in PowerShell from `backend/` with the virtual environment active:

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
```

## 1. One-time setup

Create the virtual environment and install the backend with its dev tools:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
```

Create `.env` in the **repo root** (not in `backend/`) from the example:

```powershell
Copy-Item ..\.env.example ..\.env
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"   # paste into FERNET_KEY
```

- Two values are empty in the example and must be filled: `FERNET_KEY` (from the command above) and `OPENROUTER_API_KEY`.
- The other values work as they are for local use.
- `.env` is never committed.

## 2. Start the Docker services

From the **repo root**:

```powershell
docker compose up -d target-pg app-pg redis redis-ui jaeger
docker compose ps        # all five services should be running
```

- Name the services: a plain `docker compose up -d` also starts the app itself in containers (step 14).


| Service     | Host port        | What it is                                                                       |
| ------------- | ------------------ | ---------------------------------------------------------------------------------- |
| `target-pg` | 5433             | PLANT_DB and QUALITY_DB (databases `plant_db`, `quality_db`)                     |
| `app-pg`    | 5434             | The app's own databases: `selectai` (dev) and `selectai_test` (tests)            |
| `redis`     | 6379             | Result cache and job queue                                                       |
| `redis-ui`  | 5540 (UI)        | Redis Insight: browse Redis at http://localhost:5540 (database `selectai-redis`) |
| `jaeger`    | 16686 (UI), 4317 | Tracing                                                                          |

- On the first visit to Redis Insight, accept its terms. The `selectai-redis` database then appears in the list.

## 3. Build the synthetic plant databases

Generates the data and loads PLANT_DB and QUALITY_DB, including the read-only login `selectai_ro`:

```powershell
python -m selectai.synth build --profile small --recreate
```

- Expected: 18 count lines, including `plant_db.coil_events 138240`.
- Options: `--profile small|large`, `--end-date YYYY-MM-DD` (default: yesterday), `--seed 42`.
- `--recreate` drops the two databases first. Without it, the command fails if they already exist.
- `large` is much bigger and takes a while. Use it to test the real 5,000,000-row scan limit.
- The `selectai_ro` password is set only when the role is first created. After changing `RO_PASSWORD`, run `ALTER ROLE selectai_ro PASSWORD '...'` on `target-pg` by hand.

## 4. Create the app database tables

```powershell
alembic upgrade head
```

- Expected: `Running upgrade  -> 0001`. Running it again does nothing.
- `alembic current` shows the database's version.
- To migrate another database: `alembic -x url=postgresql+psycopg://... upgrade head`.

## 5. Create users

Each command asks for the password twice. Passwords need at least 10 characters.

```powershell
python -m selectai create-user --email admin@local.test --name Admin --role admin
python -m selectai create-user --email staff@local.test --name Staff --role staff
```

- Roles: `admin` sees the SQL; `staff` never does.
- Emails are stored in lowercase, and each email can be used once.

## 6. Register the plant databases (connections)

```powershell
python -m selectai seed-connections
```

- Adds PLANT_DB and QUALITY_DB with their **read-only** addresses, stored encrypted.
- Gives `admin` and `staff` access to all tables on both, with the default scan limit (5,000,000 rows).
- Safe to run again: it updates the addresses and keeps the access rules and scan limits you have set.
- After changing `FERNET_KEY`, run it again, or the stored addresses can't be decrypted.

Change how many rows a role may scan before the app asks for a go-ahead:

```powershell
python -m selectai set-scan-limit --role staff --connection plant_db --rows 50000
```

On the small data set, a low limit like this makes the go-ahead card appear.

## 7. Read the plant database schemas

```powershell
python -m selectai sync-schema --all
python -m selectai sync-schema --connection plant_db    # one database
```

- Expected: `synced 10 tables from plant_db` and `synced 8 tables from quality_db`.
- Reads tables, columns, keys, descriptions and row-count estimates through the read-only login, and stores them in the app database.
- Each run replaces what that connection had before. Run it again after rebuilding the plant databases (step 3).
- Needs the connections from step 6.

## 8. Load the business terms (glossary)

```powershell
python -m selectai seed-glossary
```

- Expected: `seeded 5 glossary meanings from glossary.yaml`.
- Reads `src/selectai/synth/schema/glossary.yaml`. Terms such as "scrap" that have more than one meaning make the agent ask which one you mean.
- Each run replaces the terms of every connection in the file, so after editing the file, run it again. This also removes the changes admins made in the app.
- Needs the connections from step 6.

## 9. Start the worker

The worker runs approved large queries (the ones over the scan limit), refreshes dashboard reports, and runs the nightly purge. Run each in its own terminal:

```powershell
celery -A selectai.worker.celery_app worker --pool=solo --loglevel=info   # Windows needs --pool=solo
celery -A selectai.worker.celery_app beat --loglevel=info                 # schedules dashboard refreshes, and the purge at 02:00 UTC
```

- Stop either with Ctrl+C.
- The purge deletes conversations (with their messages and steps) and query runs older than `RETENTION_DAYS` (default 30). Approvals are kept, and so is the latest result of each dashboard report.
- Without a worker, a refreshed report stays "refreshing". After `REFRESH_STALE_AFTER_S` (default 600 seconds) it can be refreshed again, and the refresh that was still waiting is dropped.
- Every minute, beat has the worker refresh the dashboards whose schedule is due. Schedules are read in `APP_TIMEZONE` (default `UTC`, for example `Asia/Kolkata`); set it in `.env`, then restart the API and the worker.
- To run the purge once by hand while a worker is running:

```powershell
python -c "from selectai.worker.tasks import purge_expired_task; print(purge_expired_task.delay().get(timeout=30))"
```

- Expected: counts such as `{'conversations': 0, 'query_runs': 0}`, and `succeeded` in the worker log.
- Needs Redis (step 2) and the connections from step 6.

## 10. Start the API

```powershell
uvicorn --factory selectai.api.app:create_app --reload --loop asyncio:SelectorEventLoop --port 8000
```

- Open http://localhost:8000/docs to try the endpoints. Sign in with `POST /auth/login` as a user from step 5. The browser keeps the session cookie for the other calls.
- Keep `--loop asyncio:SelectorEventLoop` on Windows. Without it (and without `--reload`), startup fails with "Psycopg cannot use the 'ProactorEventLoop'".
- At startup, every conversation still marked as running (cut off by a restart) is marked failed, so its user can ask again.
- Stop it with Ctrl+C.
- Needs the Docker services (step 2), the tables (step 4) and the users (step 5). Approved large queries and dashboard refreshes also need the worker (step 9).

## 11. Run the tests

```powershell
pytest                    # fast unit tests
pytest -m integration     # needs the Docker services (step 2)
pytest -m live            # calls OpenRouter and COSTS MONEY; run only when needed
```

- The integration tests wipe and re-migrate `selectai_test`. They never touch the dev database `selectai`.
- They also rebuild PLANT_DB and QUALITY_DB with the small profile, ending yesterday.

## 12. Start the web app

Run these from `frontend/` (Node.js 24; no virtual environment needed):

```powershell
cd frontend
npm install        # once, and after package.json changes
npm run dev        # http://localhost:3000
npm test           # the frontend unit tests (Vitest)
npm run lint
npm run build      # production build, also type-checks
```

- The web app sends every `/api/...` call to the API at http://localhost:8000 (step 10). To use another address, set `API_ORIGIN` before `npm run dev`.
- Every page except `/login` needs you to sign in as a user from step 5.
- Stop the dev server with Ctrl+C.

## 13. Run the evals

```powershell
python -m selectai.evals.run --connection all --references-only   # only the reference SQL; free
python -m selectai.evals.run --connection all                     # asks the agent every question; COSTS MONEY (about $9 and 35 minutes for the ~200 questions)
python -m selectai.evals.run --connection plant_db --only plant-001,plant-003
python -m selectai.evals.run --connection all --only plant-c01,plant-c02,plant-c03,quality-c01,quality-c02,quality-c03   # only the chart changes; costs about $0.35
python -m selectai.evals.run --connection all --no-examples       # without the verified examples in the prompt, to compare; COSTS the same as a full run
python -m selectai.evals.export_examples --connection plant_db    # verified examples as draft eval cases; free
```

- The questions are in `evals/questions/<connection>.yaml` at the repo root. Check new cases with `--references-only` first: every `result` case should return at least 1 row, and a `no_data` case's reference SQL (kept to show there is nothing to find) should return no rows or only zeros and nulls.
- A `chart` case has no reference SQL. It asks `question`, then each question in `then` as a follow-up, and passes when the last answer has the chart type in `expect_chart` on the same result as the answer before it (set `same_result: false` to skip that part).
- Each run writes `evals/reports/<YYYYMMDD-HHMM>-<connection>.json` (ignored by git), prints a table, and exits with 1 when accuracy is under 80%. The summary also has the median time per case (`median_latency_s`, all its turns together) and how many of the cases that should pause, or did, paused as expected (`pause_correct`).
- Today defaults to the day after the small build's last day, read from `data/generated/small/build.json`; set it with `--today YYYY-MM-DD`. `--scan-limit` (default 100,000) is the eval user's scan limit, so the small `coil_events` table needs a go-ahead. `--limit N` runs only the first N cases of each file.
- `export_examples` writes `evals/questions/<connection>-verified-draft.yaml`, replacing the last draft. The runner never reads drafts: replace fixed dates with `{today}`, move the cases into `<connection>.yaml`, then check them with `--references-only`.
- An eval question that is also a verified example shows the agent its own answer. Leave such cases out when you measure what the examples do.
- It runs as the admin `eval@local.test`, created on the first run. Its conversations stay in that user's history.
- Needs the Docker services (step 2), the plant databases (step 3), the tables (step 4), the connections (step 6), the schemas (step 7) and the glossary (step 8). No worker: approved queries run in this process.

## 14. Run the whole app in Docker

First stop the API (step 10) and `npm run dev` (step 12) on your machine: the containers use ports 8000 and 3000. Then, from the **repo root**:

```powershell
docker compose up -d --build          # the five services from step 2, plus api, worker, beat and web
docker compose ps                     # all nine should be running
docker compose logs -f api            # or worker, beat, web
docker compose stop api worker beat web
```

- Open http://localhost:3000 and sign in as a user from step 5. Traces are in Jaeger at http://localhost:16686.
- Each backend container runs the migrations and `seed-connections` before it starts. It still needs the plant databases (step 3), users (step 5), schemas (step 7) and glossary (step 8).
- The web image fixes the API address (`http://api:8000`) when it is built. Add `--build` again after changing code.
- Going back to the API on your machine: the containers seeded the connections with container host names, so after `docker compose stop api worker beat web` run `python -m selectai seed-connections` again from `backend/`.


## 15. The project page and its demo recording

The page is in `showcase/site`. A push to `main` that changes it publishes it at https://abhimanyu9539.github.io/SelectAI/.

From `showcase/`:

```powershell
npm install        # once; includes ffmpeg
npm run serve      # the page at http://localhost:4173
npm run record     # films the demo in the running app: COSTS MONEY (about $0.20); needs DEMO_PASSWORD and the accounts below
npm run record -- --only 4,5,6   # some scenes only, to rehearse
npm run trace      # the trace picture; run it soon after record, because Jaeger keeps traces in memory
npm run post       # makes the video, the clips and their stills from the recording
```

From `backend/`, with the virtual environment active:

```powershell
$env:DEMO_PASSWORD = python -c "import secrets; print(secrets.token_urlsafe(18))"
python ../showcase/recording/demo_data.py setup      # makes the two demo accounts; run it before every full recording
python ../showcase/recording/demo_data.py password   # sets a new DEMO_PASSWORD, keeping what they made
python ../showcase/recording/demo_data.py ask-again  # forgets their go-aheads, so a large query stops again
python ../showcase/recording/demo_data.py usage      # dollars billed on the OpenRouter key so far
python ../showcase/recording/demo_data.py clean      # deletes the two accounts and everything they made
python ../showcase/capture/capture_line.py           # the saved run at the top of the page: COSTS MONEY (about $0.06)
```

- `record` needs the API, the worker and the web app running (steps 9, 10 and 12), with this virtual environment active.
- The questions are about the last days, so rebuild the plant databases first (step 3), then sync the schemas (step 7).
- Look at every contact sheet in `showcase/recording/out/` before publishing a new video.

---

When a new command is added to the backend, add it to this file in the step where it belongs.
