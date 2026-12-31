# ResolveAI development progress

## Phase 1, Step 3 — FastAPI installation and first endpoint

Completed on 2026-12-17.

- Reviewed `AGENTS.md` and the seven planning documents in `docs/Documents`.
- Verified the existing `backend/.venv` uses Python 3.13.5. Installed FastAPI 0.168.1 and Uvicorn 0.58.0. `pip check` passed.
- Added a minimal FastAPI application with `GET /health` to check that the backend can serve requests.
- Verified `GET /health` returned HTTP 200 and `{"status":"ok"}` over a running Uvicorn server. `/docs` served Swagger UI HTML, and `/openapi.json` listed `GET /health`.

From the repository root, install the dependencies in the existing virtual environment and start the local server in PowerShell.

```powershell
.\backend\.venv\Scripts\python.exe -m pip install -r .\backend\requirements.txt
.\backend\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --reload --reload-dir backend/app
```

Open [Swagger UI](http://127.0.0.1:8000/docs) to try the health endpoint.

## PostgreSQL and Alembic foundation

Completed on 2026-12-17.

- Started PostgreSQL 17 through Docker Compose. The service publishes its port on `127.0.0.1` and stores data in a named volume.
- Set up SQLAlchemy's shared model metadata and a PostgreSQL connection URL. Alembic loads the same `.env` settings as Compose for local development.
- Verified the container became healthy and SQLAlchemy connected to the configured database as the configured user. Alembic generated a temporary revision from the project template and `upgrade head` succeeded twice against PostgreSQL. The `alembic_version` table has no revision rows yet.

For a fresh setup, copy `.env.example` to `.env` and replace the password placeholder before starting PostgreSQL. Compose applies these credentials when it first initializes the database volume.

From the repository root, with Docker Desktop running:

```powershell
.\backend\.venv\Scripts\python.exe -m pip install -r .\backend\requirements.txt
docker compose up -d --wait postgres
.\backend\.venv\Scripts\python.exe -m alembic -c .\backend\alembic.ini upgrade head
```

## User model and first schema migration

Completed on 2026-12-18.

- Added the `users` model with a UUID primary key, full name, unique lowercase email, password hash, role, active status and timezone-aware timestamps.
- The role is a Python `StrEnum` backed by a database check constraint. The three allowed values are `admin`, `engineer` and `incident_manager`. The database defaults new users to `engineer`.
- Applied Alembic revision `75387930b503` to PostgreSQL. `alembic current` showed the revision at head, and `alembic check` reported no new upgrade operations.
- Verified an ORM insert, default values and database rejection of duplicate emails, uppercase emails and invalid roles. Rolled back all synthetic test records.

To apply the schema in a local environment:

```powershell
.\backend\.venv\Scripts\python.exe -m alembic -c .\backend\alembic.ini upgrade head
```

## User registration and password hashing

Completed on 2026-12-18.

- Added a shared SQLAlchemy engine and one database session per request using a FastAPI dependency. Corrected the local `.env` configuration path.
- Added `POST /auth/register` with validated full name, normalized email and a password of 12–128 characters. The endpoint assigns the engineer role and rejects client-supplied role fields.
- Passwords are hashed using Argon2id with independently generated salts. Public user responses exclude credentials, and validation error responses omit submitted values.
- Verified HTTP 201 registration, HTTP 409 duplicate and concurrent registrations, HTTP 422 invalid requests, OpenAPI response schemas, and persisted Argon2id hashes. Removed the synthetic accounts after testing. `pip check` passed.

Start the local backend using the command in the FastAPI milestone and use Swagger at `/docs` to try `POST /auth/register`.

## Login, JWT tokens and refresh sessions

Completed on 2026-12-18.

- Added `POST /auth/login`, `POST /auth/refresh` and the bearer-protected `GET /auth/me`. Login verifies Argon2id hashes and rejects inactive users.
- Chose signed HS256 access tokens with a 15-minute lifetime and refresh tokens with a seven-day absolute session lifetime. Tokens validate their signature, issuer, audience, required claims, expiration and intended type. The signing key is stored in the local Git-ignored `.env`.
- Applied Alembic revision `95f3eae0ff22` for the `auth_sessions` table. The database stores the current refresh-token ID and session expiration or revocation state. Refresh rotates the token under a row lock, and reuse revokes the affected session. Protected requests check the current user and session status.
- Verified successful login and profile access, wrong credentials, inactive accounts, invalid and expired tokens, refresh rotation, reuse detection, simultaneous refresh requests and OpenAPI documentation. Removed synthetic users and sessions after testing. `pip check` and `alembic check` passed.

For a fresh setup, generate a random `JWT_SECRET_KEY` of at least 32 bytes in `.env` before using authentication. The existing local environment already has a randomly generated key.

Try the endpoints in Swagger at `/docs`. Log in using an account created through registration, then authorize with the returned access token. Submit the refresh token to `/auth/refresh` to obtain a replacement pair and retain the newest refresh token.

## Logout and backend role-based access control

Completed on 2026-12-18.

- Added `POST /auth/logout` to revoke the authenticated token's session in PostgreSQL. Both access and refresh tokens for that session are then rejected, while other sessions remain active.
- Added a reusable `require_roles` dependency that checks the active user's current database role. `GET /users` and `PATCH /users/{user_id}/role` are admin-only.
- Administrators can assign the three defined roles to another user. Self-role updates are forbidden. Role updates lock the acting administrator and target user in a consistent order and recheck the administrator's authority before making changes.
- Added a local operator command to promote an existing active registered account to administrator. Public registration still assigns the engineer role.
- Verified HTTP 401 for unauthenticated requests, HTTP 403 for unauthorized roles, administrator listing and role assignment, immediate permission changes, concurrent administrator demotion, logout, and concurrent logout and refresh. Synthetic accounts and sessions were removed. No new dependencies or schema revisions were required.

Register your own account, then run the following from the repository root in PowerShell, substituting its email address.

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m app.modules.users.bootstrap_admin "your-email@example.com"
Set-Location ..
```

Log in through Swagger at `/docs`, authorize with the access token, and try the administrator routes.

## Incident model and initial schema migration

Completed on 2026-12-19.

- Added the `incidents` model with a UUID primary key, title, description, affected service, severity, lifecycle status, creator, optional assignee and timezone-aware timestamps for creation, modification, resolution and closure.
- Defined four severity levels (`SEV-1` through `SEV-4`) and eight lifecycle states. `REJECTED` represents rejection of the proposed remediation, and `INVESTIGATION_FAILED` represents an unsuccessful investigation. New incidents default to `OPEN`; reopening will return an incident to `OPEN` through the lifecycle workflow.
- Linked creators and assignees to the `users` table using foreign keys. Creator deletion is restricted to preserve provenance; deletion of an assignee clears the assignment. Added indexes for creator, assignee and status queries.
- Applied Alembic revision `7a16dc3819e9`. Verified ORM creation, default values, each status, database restrictions on invalid severities, statuses and foreign keys, and the creator/assignee deletion behavior. All synthetic records were rolled back. `alembic check` reported no new upgrade operations.

The model provides the persisted state for upcoming incident APIs. Lifecycle transition rules and permissions will be enforced in the application workflow.

## Incident management APIs

Completed on 2026-12-19.

- Added `POST /incidents`, `GET /incidents`, `GET /incidents/{incident_id}` and `PATCH /incidents/{incident_id}` with Pydantic validation and SQLAlchemy persistence.
- Engineers create incidents assigned to themselves and can view or edit incidents currently assigned to them. Incident managers can create, view and edit all incidents, including assigning or unassigning active engineers. Administrators can view all incidents and will use the lifecycle workflow for recommendation approvals.
- Added filters for status, severity, service and assignee, with bounded pagination and stable ordering. Requests to access incidents outside an engineer's assignments return HTTP 404.
- New incidents receive their creator and `OPEN` status from the backend. Updates allow incident details and manager-controlled assignment changes. Row locks serialize reassignment and editing of the same incident.
- Verified creation and partial updates, all role and assignment restrictions, filtering and pagination, invalid input, concurrent reassignment, and Swagger bearer authentication against a running server and PostgreSQL. Removed the synthetic records. No new dependencies or database revisions were required.

Try the incident endpoints in Swagger at `/docs` using an engineer or incident manager access token.

## Incident lifecycle, approvals and recovery verification

Completed on 2026-12-22.

- Added `POST /incidents/{incident_id}/transitions` and `GET /incidents/{incident_id}/transitions` for controlled status changes and paginated lifecycle history. Each transition records the actor, their role, previous and new status, reason and timestamp.
- Defined permitted status transitions in `lifecycle.py`. Assigned engineers and incident managers may start or retry investigations, submit for approval and record failures. Administrators and incident managers may approve or reject pending recommendations. Incident managers alone may resolve, close or reopen incidents.
- Resolution requires an explicit recovery verification confirmation and a nonempty note documenting the manager's manual verification. Approval itself leaves the resolution timestamp unset. Reopening clears the current resolution and closure timestamps while preserving history. AI findings and automated investigation completion will be integrated in later milestones.
- Applied Alembic revision `195878a134f2` for `incident_transitions`. Row locks and an expected-status check prevent conflicting simultaneous transitions, and the status change and history record commit together.
- Verified the full lifecycle, failure and retry, rejection, permissions, stale/concurrent transitions, recovery confirmation, history and reopening through HTTP against PostgreSQL. Removed synthetic records. `pip check` and `alembic check` passed.

Example request to start an assigned incident's investigation:

```json
{
  "expected_status": "OPEN",
  "status": "INVESTIGATING",
  "note": "Starting investigation of the reported payment failures."
}
```

## Incident log upload and ingestion

Completed on 2026-12-23.

- Added `POST /incidents/{incident_id}/logs` for multipart uploads and `GET /incidents/{incident_id}/logs` for paginated upload metadata. Assigned engineers and incident managers can upload; admins and incident managers can view metadata, and engineers can view metadata for their assigned incidents.
- Added `python-multipart` and allowlisted UTF-8 `.log`, `.txt`, `.json`, `.jsonl` and `.ndjson` files. Validate file size (10 MiB), filename, text encoding, nonempty content and structured JSON syntax. FastAPI also bounds the complete multipart request.
- Applied Alembic revision `1ee1d9ee6946` for `log_uploads`. PostgreSQL stores the original bytes atomically with the incident reference, uploader, filename, format, size, SHA-256 digest and creation timestamp. Metadata responses exclude raw bytes. Repeated uploads of identical content and format within an incident return the existing metadata.
- Verified upload formats, the exact file size limit, multipart body limit, malformed content, path-like filenames, concurrent duplicate uploads, assignment permissions, raw-byte persistence and OpenAPI multipart documentation against PostgreSQL. Removed synthetic test records. `alembic check` passed.

Try the upload endpoint in Swagger at `/docs` with a synthetic or public log file. Raw uploads are retained for the next processing milestone, where normalized log entries and sensitive-data redaction will be implemented.

## Log parsing, normalization and sensitive-data redaction

Completed on 2026-12-24.

- Added `POST /incidents/{incident_id}/logs/{upload_id}/process` for assigned engineers and incident managers. Processing is explicit and synchronous. Existing uploads are supported. A row lock and a single transaction prevent duplicate entries when requests overlap or retry.
- Added `GET /incidents/{incident_id}/logs/{upload_id}/entries` for readers with incident access. Results are paginated in source order. Alembic revision `6a082d8207b6` created `log_entries` with a composite key on upload ID and entry sequence.
- Parse UTF-8 text, JSON objects and arrays, and JSON Lines. Convert ISO timestamps and numeric Unix seconds or milliseconds to UTC. Assume UTC for timestamps without a zone. Missing or invalid timestamps become null. Unrecognized severities become `UNKNOWN`.
- Extract message, msg or event strings from structured records. Other fields are excluded from normalized messages. Pattern-based redaction covers common credential assignments, authorization headers, URI credentials, private key blocks, email addresses and IPv4 addresses. The original upload remains intact in PostgreSQL and may contain sensitive data. Use synthetic or public logs only.
- Verified four automated regression tests and live HTTP/PostgreSQL checks with synthetic text, JSON and 501 JSON Lines records. Checked role and assignment restrictions, concurrent retries, pagination, original byte retention and redacted results. Removed synthetic records. Alembic and dependency consistency checks passed.

In Swagger, upload a synthetic file, submit its upload ID to the processing endpoint, then retrieve its entries. To run the parser tests from the backend directory, use `.\.venv\Scripts\python.exe -m unittest discover -s tests -v`.

## Time-window features for anomaly detection

Completed on 2026-12-25.

- Added a shared Python function in `backend/app/modules/logs/features.py` for training and inference. It accepts normalized timestamp and severity pairs ordered by time, groups events by UTC minute and yields one feature row per observed minute. No message text enters the feature calculation.
- Added `GET /incidents/{incident_id}/logs/{upload_id}/features` with incident read permissions, pagination and missing timestamp counts. Process the upload first using the existing POST endpoint. The database supplies ordered rows in batches. Windows are calculated on demand.
- Each window begins at second zero and excludes the next minute boundary. It reports total, warning, error, critical and unknown counts. The error rate is the fraction of timestamped log events in that minute classified as ERROR or CRITICAL. It measures log composition, not the fraction of failed requests.
- Excluded untimestamped entries from aggregation and reported their count separately. No synthetic zero-count windows are inserted for gaps in coverage.
- All eight parser and feature tests passed. Verified HTTP and PostgreSQL behavior using synthetic uploads, including out-of-order events, missing timestamps, assignment permissions, unprocessed uploads, pagination and gap handling. Removed the synthetic records. No new dependencies or database revisions were required.

## Synthetic dataset and Isolation Forest baseline

Completed on 2026-12-25.

- Generated four synthetic days of normalized payment-service events with seed 42 and daily traffic variation. Used the same `build_windows` function as the API. Each row represents one observed UTC minute. Only the six numeric features enter the model. Labels, scenario names, timestamps and split names are excluded from fitting and scoring.
- Trained 100 isolation trees on the first 2,880 normal minutes. Used the next 1,440 normal minutes to set a threshold at the 99th percentile of negated score_samples values (higher quantile method). Flagged scores strictly above that threshold. Reserved the last 1,440 minutes for evaluation.
- The synthetic test day had 60 anomalous minutes in six ten-minute episodes. Detected 29 anomalous minutes, missed 31 and flagged 14 of 1,380 normal minutes. Precision was 67.44%, recall 48.33%, F1 56.31% and average precision 61.53%. These are synthetic window-level results, not production incident metrics.
- Detected 20/20 error-burst minutes, 5/20 volume spikes, 2/10 warning bursts and 2/10 low-volume minutes. The baseline misses many volume changes. Anomaly scores alone do not establish root cause.
- Repeated the run and verified identical CSV and metrics output. Reloaded the generated local model and checked predictions against the saved test rows. All eight parser and feature tests and pip check passed.

Run from the repository root in PowerShell:

```powershell
.\backend\.venv\Scripts\python.exe -m pip install -r ml/requirements.txt
.\backend\.venv\Scripts\python.exe -m ml.training.isolation_forest
```

The runner writes the labelled dataset, metrics and model with its threshold and feature order to the Git-ignored `ml/artifacts/` directory. The ML requirements are separate so the API can run independently of model training.

## Traffic-aware anomaly detection comparison

Completed on 2026-12-26.

- Reviewed the original test day. Missed low-volume windows had a median of 22 logs and zero errors. The six-feature forest had no time-of-day context.
- Kept the original forest settings, normal training days and calibration day. Estimated the mean and standard deviation of log volume for each UTC hour from its 120 training minutes. For each new minute, compute the absolute difference from its hourly mean divided by its hourly standard deviation, with a minimum denominator of one.
- Compared the original 99th percentile forest threshold with a hybrid that alerts when either the forest score or volume deviation exceeds its respective 99.5th percentile on calibration data. Each detector flagged 14 of the 1,440 normal calibration windows. This is a nominal alert budget, not a guarantee on future data.
- Held out a fresh synthetic day (January 5 UTC, seed 20261226) with different episode times. Both methods saw exactly the same 1,440 windows. Labels were used for evaluation only.

| Test-day measure                       | Original forest | Forest plus hourly volume |
| -------------------------------------- | --------------: | ------------------------: |
| Precision                              |          69.39% |                    75.81% |
| Recall                                 |          56.67% |                    78.33% |
| F1                                     |          62.39% |                    77.05% |
| False positives / 1,380 normal minutes |              15 |                        15 |
| Volume spikes detected                 |           12/20 |                     20/20 |
| Low-volume minutes detected            |            0/10 |                     10/10 |
| Error bursts detected                  |           20/20 |                     16/20 |
| Warning bursts detected                |            2/10 |                      1/10 |

The stricter forest threshold missed some error and warning bursts. These synthetic results cover observed minutes only, with one simulated daily pattern and a single service. The experiment does not measure whole incidents or complete logging outages.

From the repository root, run the following in PowerShell. The numerical library needed a single thread on the development machine.

```powershell
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
.\backend\.venv\Scripts\python.exe -m ml.evaluation.traffic_baseline
```

Inspect `ml/artifacts/traffic_comparison.csv` for per-minute decisions and `ml/artifacts/traffic_comparison.json` for thresholds, hourly statistics and metrics. Verified repeatable outputs, original baseline preservation, chronological separation, training-only hourly profiles and independently recomputed decisions and metrics. The comparison runs offline and leaves the original model artifact intact.

## Offline inference for processed incident logs

Completed on 2026-12-27.

- The comparison runner now saves the fitted Isolation Forest, six ordered features, 60-second window size, scikit-learn version, hourly traffic profile and both calibrated cutoffs in a single local artifact at `ml/artifacts/traffic_forest.joblib`. Only load locally trained, trusted joblib files.
- Shared the feature matrix and traffic scoring code between evaluation and offline inference. The CLI fetches numeric windows from the existing authenticated local features endpoint, validates upload identity, window size and order, and follows pagination. It uses the saved detector without calling fit or changing thresholds.
- A score ratio above 1 means at least one cutoff was exceeded. Each result records the minute, volume, forest score, absolute volume deviation in standard deviations and triggering checks. The ratio is not a probability. The model was calibrated on synthetic payment-service data, so other service volumes may produce misleading alerts.
- Verified unchanged comparison CSV and JSON, scoring on 103 synthetic minutes across two HTTP pages, high and low volume, missing timestamps, unprocessed uploads, authentication and assignment restrictions. Disabled fitting during verification and confirmed unchanged model bytes. Synthetic records were removed.

Run from the repository root using PowerShell. Generate the model once during setup, then use the scoring command for subsequent uploads. The existing backend must be running locally with a processed upload. Replace both placeholders with UUIDs and enter only the access token at the hidden prompt.

```powershell
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
.\backend\.venv\Scripts\python.exe -m ml.evaluation.traffic_baseline
.\backend\.venv\Scripts\python.exe -m ml.inference.score_upload <incident_id> <upload_id>
```

## Authenticated anomaly scoring API

Completed on 2026-12-30.

- Added `GET /incidents/{incident_id}/logs/{upload_id}/anomalies` using the existing features endpoint as a FastAPI dependency. It checks incident permissions, upload ownership and processing prerequisites before loading the model. Assigned engineers, incident managers and administrators can read the scores.
- Moved the common scoring code into `backend/app/modules/logs/detector.py`. The evaluation runner, offline CLI and HTTP API share it. Model loading remains optional for the other API routes. Each worker caches the trusted local model following a successful load. Restart the backend after replacing the artifact.
- The endpoint scores one page at a time, with a default limit of 50 and maximum of 100. `flagged_on_page` refers to that page. `missing_timestamp_count` refers to the whole upload. Use `offset` and `has_more` to continue. A score ratio greater than 1 indicates that a cutoff was exceeded. Trigger names identify the check that fired, not the cause of a failure. The current thresholds reflect synthetic payment-service traffic.
- Verified HTTP scoring against PostgreSQL for 103 synthetic windows on two pages, matching all offline scores and decisions. Verified cache reuse, unchanged model bytes, no retraining, missing timestamps, access restrictions, unavailable detector handling and Swagger security. Removed synthetic records.

For a fresh setup install `ml/requirements.txt` in the backend virtual environment and generate the local model once using the comparison command above. With the backend running, authorize in Swagger at `/docs`, process a synthetic upload and try the anomalies route. An unprocessed upload returns 409, an upload without timestamped entries returns 422 and an unavailable detector returns 503.

## Consecutive minute sequences for the LSTM autoencoder

Completed on 2026-12-30.

- Prepared overlapping ten-minute samples with a one-minute stride and the existing six-feature ordering. Each sample ends at the minute it describes. The first nine minutes of each continuous run provide context before the first complete sample. Missing minutes break the sequence. Duplicate, out-of-order or unaligned timestamps are rejected.
- Split the original synthetic windows chronologically before building sequences. Fit the standard scaler once on 2,880 individual normal training minutes so overlapping windows cannot bias its statistics. Use the same frozen scaler on calibration and test data. Process each upload independently and preserve context across pages within the same upload.
- Generated 2,871 training, 1,431 calibration and 1,431 test sequences, each with shape (10, 6). Test labels refer to the final minute of each sequence. All 60 injected anomalous end minutes have complete context. No neural network was trained in this step.
- Verified all five sequence tests and eight backend tests. Independently compared the persisted scaler statistics, UTC timestamps, overlapping rows and synthetic labels with the original baseline CSV.

From the repository root:

```powershell
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
.\backend\.venv\Scripts\python.exe -m ml.preprocessing.sequences
.\backend\.venv\Scripts\python.exe -m unittest discover -s ml/tests -v
```

The local `ml/artifacts/lstm_sequences.npz` contains float32 feature arrays, end times and test labels. The trusted local `lstm_preprocessing.joblib` stores the scaler, feature order, sequence length and minute duration for subsequent inference.

## First offline LSTM autoencoder

Completed on 2026-12-31.

- Added PyTorch to the ML requirements. The CPU run used a 16-unit LSTM encoder, a decoder fed the repeated final hidden state and a six-feature output layer. Trained for 20 epochs with Adam, batch size 64 and seed 42 on 2,871 normal synthetic sequences. Mean squared error over all ten reconstructed minutes fell from 0.9882 to 0.6721 during training.
- Scored the last minute of each sequence to match the existing end-minute labels. Used only the separate 1,431 normal calibration sequences to choose the 99th percentile cutoff (higher method, strict greater-than). The cutoff was 2.392832, with 14 calibration alerts.
- On 1,431 held-out synthetic minutes, 40 of 60 anomalous minutes were flagged, with 15 false alerts and 1,356 true negatives. Precision was 72.73%, recall 66.67%, F1 69.57% and average precision 79.87%. Detected 20/20 error bursts, 10/10 warning bursts, 9/20 volume spikes and 1/10 low-volume minutes. Counts refer to minutes within episodes. The original forest detected 29 anomalous minutes with 14 false positives on these same timestamps.
- This initial test day was previously inspected during baseline development. The results are exploratory. Evaluate on fresh synthetic data before selecting a detector. The existing scoring API still uses the traffic-aware forest.
- Verified seven ML tests and eight backend tests, dependency consistency and checkpoint reload. Independently checked the saved scaler against the original feature CSV, the calibration percentile and all 1,431 test predictions.

Run in PowerShell from the repository root after preparing the sequences above. The CPU wheel index is used for local Windows training.

```powershell
.\backend\.venv\Scripts\python.exe -m pip install --index-url https://download.pytorch.org/whl/cpu torch==2.16.0
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
.\backend\.venv\Scripts\python.exe -m ml.training.lstm_autoencoder
.\backend\.venv\Scripts\python.exe -m unittest discover -s ml/tests -v
```

Local outputs in `ml/artifacts/` are `lstm_autoencoder.pt` (weights, scaling values, feature order, architecture settings and cutoff), `lstm_metrics.json` and `lstm_predictions.csv`.

## Frozen anomaly detector comparison

Completed on 2026-12-31.

- Used seed 20261231 for eight new synthetic days (February 1–8, 2026 UTC), with six ten-minute episodes per day and 12 episodes per scenario overall. Excluded the first nine minutes of every day for all detectors so each LSTM input had ten consecutive minutes. Scored the same 11,448 minutes, including 480 anomalous minutes, without retraining or changing cutoffs.
- Counted an episode as detected when at least one minute inside it was flagged. False positives count normal minutes rather than distinct alerts.

| Detector | Detected minutes | False positives | Precision | Recall | F1 | Episodes caught |
|---|---:|---:|---:|---:|---:|---:|
| Original Isolation Forest | 193/480 | 122 | 61.27% | 40.21% | 48.55% | 31/48 |
| Traffic-aware forest | 346/480 | 117 | 74.73% | 72.08% | 73.38% | 42/48 |
| LSTM autoencoder | 356/480 | 130 | 73.25% | 74.17% | 73.71% | 46/48 |

The LSTM detected 113/120 warning-burst minutes versus 6/120 for the traffic-aware forest. The traffic-aware forest detected 120/120 low-volume minutes versus 17/120 for the LSTM. Retain the traffic-aware detector in the API for now given the importance of traffic drops and its lower false-positive count. The same synthetic generator was used throughout, so these results give limited evidence about real services.

Run `python -m ml.evaluation.compare_detectors` from the repository root using the ML environment and existing trusted local artifacts. Outputs are `ml/artifacts/detector_comparison.csv` and `ml/artifacts/detector_comparison.json`. A second run with fitting disabled reproduced both files byte for byte. Verified unchanged saved artifacts, timestamp separation from prior test runs, per-minute decisions, episode counts and F1 independently from the CSV.

## Grouped anomaly evidence

Completed on 2026-12-31.

- Added `GET /incidents/{incident_id}/logs/{upload_id}/anomalies/events` with the existing upload and incident read permissions. Events are computed on demand per upload. The endpoint returns a chronological page of complete events and the count of entries missing timestamps.
- Merge flagged minutes only when their UTC starts are exactly one minute apart. A normal or missing minute ends the event. Report inclusive start, exclusive end, duration in minutes, total log count, the earliest peak minute and score ratio, and the union of detector triggers. Triggers identify symptoms and do not establish a root cause.
- Stream normalized timestamp and severity rows, score batches of 500 observed minutes, and paginate after grouping. `limit` defaults to 50 and accepts 1 through 100. `offset` skips complete events. No schema changes, model retraining or new dependencies were required.
- All 12 backend tests passed. Live Uvicorn checks with the saved detector and a temporary SQLite database using UTC-aware timestamps verified a 502-minute event crossing scoring batches, gap handling, whole-event pagination, access controls, missing timestamps, unprocessed uploads, OpenAPI security and existing feature and score routes. Removed synthetic records. Local PostgreSQL timed out, so PostgreSQL-specific verification remains pending.

## Incident log evidence retrieval

Implemented on 2027-01-01. Local PostgreSQL verification is pending.

- Added `GET /incidents/{incident_id}/logs/{upload_id}/anomalies/events/evidence`. Copy the exact timezone-aware `start` from the event list into the `event_start` query parameter. The server checks incident and upload access, recalculates the event and supplies its exclusive end. Missing, inaccessible or mismatched events return 404.
- The response includes the event, severity counts across the entire event and a chronological page of normalized, previously redacted entries. Source sequence breaks timestamp ties. Only entries in the selected upload with timestamps at or after the start and strictly before the end qualify. Use `limit`, `offset` and `has_more` for entry pagination. Event membership indicates temporal overlap and does not prove causality.
- Shared the streaming event calculation with the event-list route. No migration or extra dependency was needed. Both endpoints currently recompute scores as they scan the upload.
- All 14 backend tests passed. Live FastAPI checks using temporary SQLite with UTC handling and the saved detector verified a 502-minute event across scoring batches and a separate two-minute event after a gap. Verified access restrictions, redaction, boundaries, ordering, counts, pagination, missing timestamps, unprocessed uploads and existing scoring and feature routes. Synthetic test data was removed. Local PostgreSQL still timed out after a stalled container restart attempt.

## Knowledge base document ingestion and management

Completed on 2026-12-31.

- Verified the previously pending grouped events and evidence checks on a disposable loopback PostgreSQL 17.12 server. The live authenticated API passed event grouping across 502 minutes, a separate two-minute episode, redaction, access restrictions, chronological boundaries, UTC offsets and pagination. The usual Docker service on port 5432 was still timing out.
- Added admin-only upload, list, detail, metadata update, chunk preview and deletion routes under `/knowledge/documents`. Categories are `technical_documentation`, `incident_report`, `troubleshooting_guide`, `api_documentation` and `runbook`.
- The first ingestion version accepts UTF-8 Markdown and plain text up to 1 MiB. It normalizes Unicode and line endings, applies the existing pattern-based redaction before chunking and stores the processed text as ordered chunks. Original document bytes are discarded. Use only synthetic or public material. Treat chunk content as untrusted text.
- Each chunk contains at most 1,200 characters, with 150 characters of overlap. Prefer paragraph, line and word boundaries. Each chunk carries a document ID, one-based sequence and character offsets into the normalized text, with an exclusive end. Duplicate normalized, redacted content returns HTTP 409. Document metadata and chunks commit together. Removing the document cascades to its chunks.
- Tested PostgreSQL upgrade, downgrade and re-upgrade for revision `e4cb9bb75f1b` in isolation. Alembic reported no drift. All 17 backend tests passed. Live checks covered all six operations, auth, metadata changes, invalid input, redaction, duplicate races and cascading deletion. Removed synthetic records. No new application dependency was added.

After Docker PostgreSQL is healthy, apply the migration from the repository root with `.\backend\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade head`. As an admin, send multipart fields `title`, `category` and `file` to `POST /knowledge/documents`. Inspect `GET /knowledge/documents/{document_id}/chunks` using the returned ID.

## Knowledge chunk embeddings and vector storage

2026-12-31

- Store a nullable 384-dimensional pgvector value and model revision together on each chunk. Existing uploads start pending. Local CPU inference pools token segments for long chunks and normalizes the result.
- Admin POST and GET at `/knowledge/documents/{document_id}/embeddings` generate a batch and read progress respectively. POST defaults to 32 chunks, accepts `limit` from 1 to 64 and skips current vectors. Repeat until `remaining_count` reaches zero.
- From the root, install both requirements files with `.\backend\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt -r ml/requirements.txt`. Run `docker compose up -d --wait postgres` for the pgvector image, then `.\backend\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade head`. From backend, run `.\.venv\Scripts\python.exe -m app.modules.knowledge.embeddings` once to cache the pinned model.
- All 17 tests and pip check passed. Disposable PostgreSQL 17 with pgvector passed migration round trip and Alembic check. Direct route calls verified model failure, batch progress, retry, unit vectors and cascading deletion. Docker startup and authenticated HTTP checks remain unverified.

## Next milestone

Retrieve similar knowledge chunks by semantic similarity with source references.
