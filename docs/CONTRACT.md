# Team Contract: Winter Risk

Agreed by Arindol, Arushi, Chetnenab. Last updated: 2026-12-17.

If something here is wrong, change this file and tell the others. Do not silently diverge.

Wellness-awareness project. All wearable data is simulated. Not medical advice.

## 1. Basics

| Item | Decision |
|---|---|
| AWS region | **`ap-south-1`** (Mumbai). Everyone uses this region only. Check the console region selector every time. |
| Bedrock model | **`TODO-fill-in`** (model ID, confirmed working in the playground in `ap-south-1`) |
| Resource prefix | `winter-` on everything (tables, functions, topic, API, schedules, role) |
| Demo location | `lucknow` (lat 26.85, lon 80.95) |
| Demo users | `riya_25`, `suresh_60`, `anil_45`, `meera_52` |
| Lambda runtime | Python 3.12 |
| Pandas/numpy | AWS-managed **AWS SDK for pandas** layer for `ap-south-1` (pick it in the Lambda layer picker; do not build our own). `boto3` is already in Lambda; do not bundle it. |
| Shared Lambda role | `winter-lambda-role` (logs, DynamoDB read/write on `winter-*` tables, `sns:Publish`, `bedrock:InvokeModel`). Everyone picks "use existing role". |
| Weather data for the demo | Built-in demo scenario by default (loaded from Arindol's laptop). Real Open-Meteo data is optional. |

Why the prefix: at the end we search `winter-` and delete everything.

## 2. Access and tools

| Item | Decision |
|---|---|
| IAM identities | Two: `hackathon-admin` (admin permissions) and a dev identity with `PowerUserAccess`. **Use the dev identity for daily work; use admin only for IAM tasks.** |
| Who can create IAM roles | Admin only (PowerUser cannot). Arindol creates `winter-lambda-role` once. |
| Local login | `aws login` (temporary credentials, valid up to 12 hours; run it again if you see `ExpiredToken`) |
| AWS CLI | v2, version **2.32.0 or later** |
| Policy needed for `aws login` | `SignInLocalDevelopmentAccess` attached to each user, role or group |
| Fallback login | Access keys via `aws configure`. Never commit or share them. Delete them after the hackathon. |
| CLI setup | `aws configure set region ap-south-1` and `aws configure set cli_pager ""` |
| Python | virtual environment (`.venv`), `pip install -r requirements.txt` |
| Deployment style | Console and zip uploads (CloudShell if a terminal on AWS is needed). No CI/CD. |
| Budget alert | Billing, Budgets, about $10 (see open items) |

## 3. DynamoDB tables

Created from the CLI (commands saved in `infra/create_tables.sh`). All tables: **on-demand** billing. Dates are strings `YYYY-MM-DD`. Numbers written from Python must be `Decimal`, not `float` (DynamoDB rejects floats). When reading, convert `Decimal` back to numbers before returning JSON.

### `winter-readings`
Simulated wearable reading, one per user per day.

| Key | Name | Type |
|---|---|---|
| Partition | `user_id` | String |
| Sort | `date` | String |

Attributes: `resting_hr` (bpm), `hrv_rmssd` (ms), `bp_sys`, `bp_dia` (mmHg), `sleep_hours`.

Note: the API field is `hrv`; it is stored as `hrv_rmssd`. `bp_dia` is stored but not used in the score.

### `winter-weather`
Daily weather and air quality for a location.

| Key | Name | Type |
|---|---|---|
| Partition | `location` | String (e.g. `lucknow`) |
| Sort | `date` | String |

Attributes: `tmean` (C), `tmin` (C), `pm25` (ug/m3).

The scorer also needs the **previous day's** `tmean` (to compute the 24h temperature drop), so the scoring Lambda reads the weather row for the date and the day before.

### `winter-scores`
One scored result per user per day.

| Key | Name | Type |
|---|---|---|
| Partition | `user_id` | String |
| Sort | `date` | String |

Attributes: `status` (`ok` or `calibrating`), `score` (number, absent while calibrating), `level`, `factors` (list), `env` (map), `baseline` (map), `vulnerability` (number), `explanation` (string). While calibrating: also `days_of_history` and `days_needed`. Shape matches the scorer output (section 6).

## 4. Lambda functions, triggers and settings

| Function | Purpose | Trigger | Timeout / memory | Layer | Owner |
|---|---|---|---|---|---|
| `winter-ingest` | store one reading | `POST /readings` | 10 s / 128 MB | none | Arushi |
| `winter-weather` | fetch weather + PM2.5, write to `winter-weather` | EventBridge Scheduler, hourly (or loaded by hand for the demo) | 30 s / 256 MB | pandas layer only if it reuses `weather.py` | Arushi |
| `winter-score` | read last 14 days, score, call Bedrock, save, alert | EventBridge Scheduler, every morning, plus manual runs | 60 s / 512 MB | AWS SDK for pandas | Arushi, with Arindol's code |
| `winter-api` | `GET /risk/{user_id}`, `GET /history/{user_id}` | API Gateway | 10 s / 256 MB | none | Arushi |

Rules:
- `winter-score` ships with `scorer.py` and `prompts.py` copied from `data-generator/winter_risk/` into the zip. `scorer.py` is a pure function and must not import the generator or personas.
- Lambdas use the execution role. Never put credentials in code.
- Bedrock failure must not break scoring: fall back to `template_explanation()` from `prompts.py`.
- Debug with CloudWatch log groups `/aws/lambda/<function-name>`.

## 5. API (API Gateway **HTTP API**, name `winter-api`)

Base URL goes into `infra/NOTES.md` as soon as it exists. Stage: `$default` with auto-deploy.

**CORS must be on** (HTTP API settings): allow origin `*` (hackathon only), methods `GET, POST, OPTIONS`, header `content-type`. Without it the browser blocks Chetnenab's frontend. Re-check CORS after adding the GET routes.

All responses are JSON. Errors: `{"error": "short message"}` with a 4xx/5xx status.

### `POST /readings`
Stores one reading. Lambda derives `date` from `timestamp`.

Request body:
```json
{
  "user_id": "suresh_60",
  "timestamp": "2026-11-29T07:00:00",
  "resting_hr": 88.0,
  "hrv": 17.0,
  "bp_sys": 176,
  "bp_dia": 99,
  "sleep_hours": 6.1
}
```

Response: `200 {"ok": true, "user_id": "suresh_60", "date": "2026-11-29"}`. Missing or invalid fields return `400 {"error": "bad request"}`.

### `GET /risk/{user_id}`
Latest scored day for the user.

```json
{
  "user_id": "suresh_60",
  "date": "2026-11-29",
  "status": "ok",
  "score": 12.11,
  "level": "High",
  "factors": [
    {"name": "Blood pressure", "contribution": 4.0, "detail": "176 mmHg vs your usual 151"}
  ],
  "env": {"tmean": 5.8, "tmin": -2.1, "pm25": 273.0, "temp_drop": 7.5},
  "baseline": {"resting_hr": 78.0, "hrv": 24.8, "bp_sys": 151.0, "sleep_hours": 6.3},
  "vulnerability": 1.7,
  "explanation": "Suresh, your winter strain level is high today, ..."
}
```

### `GET /history/{user_id}?days=45`
Daily results, oldest first, default 45 days. Same fields per entry as above.

```json
{"user_id": "suresh_60", "days": [ { "date": "...", "status": "...", "score": 0.0, "level": "..." } ] }
```

## 6. Result shape (scorer output)

This is what `score_day()` returns, plus `date` and `explanation`. The frontend relies only on these fields.

| Field | Meaning |
|---|---|
| `status` | `ok`, or `calibrating` for a user's first 7 days |
| `score` | number, or `null` while calibrating |
| `level` | `Normal`, `Elevated`, `High`, or `Calibrating` |
| `factors` | list of `{name, contribution, detail}`, biggest first. A negative contribution means calmer than usual. |
| `env` | `tmean`, `tmin`, `pm25`, `temp_drop` |
| `baseline` | the user's usual `resting_hr`, `hrv`, `bp_sys`, `sleep_hours` |
| `vulnerability` | multiplier applied to the weather terms (1.0 or more) |
| `explanation` | 2 to 3 sentence text (Bedrock, or template fallback) |

Calibrating example: `{"status": "calibrating", "score": null, "level": "Calibrating", "days_of_history": 3, "days_needed": 7, "factors": [], "env": {...}}`

Factor names used: `Resting heart rate`, `HRV`, `Blood pressure`, `Short sleep`, `Cold`, `Smog (PM2.5)`, `Cold + smog together`.

## 7. Scoring rules (frozen unless Arindol announces a change)

- Baseline: median and MAD-based spread of the user's previous 14 days. First **7 days are Calibrating** (no score).
- Body signals: z-scores for resting HR (up = strain), HRV on a log scale (down = strain), systolic BP (up = strain). Signed and capped at 4, so better-than-usual readings offset worse ones.
- Short sleep versus the user's own norm adds a small amount.
- Environment: 24h temperature drop, cold overnight low, PM2.5 above 60 ug/m3, and a small cold-plus-smog term. Multiplied by a vulnerability factor (age 55 or more, hypertension, smoker, cardiac history).
- Levels: **Normal below 3, Elevated 3 to 6, High 6 and above.**
- No model is trained. Weights are set by judgment. We do not quote accuracy.

## 8. Bedrock explanation rules

- Input: only computed numbers, level and first name (`build_bedrock_prompt()`), with `SYSTEM_PROMPT` as the system message.
- Output rules: use only the numbers provided, no diagnosis, no disease names, soft wording ("consider", "you may want to"), maximum 3 sentences, ends with "This is wellness information, not medical advice."
- If the call fails or times out: use `template_explanation()`.

## 9. Alerts and schedules

| Item | Decision |
|---|---|
| SNS topic | `winter-alerts` (Standard), email subscription(s) confirmed from the confirmation email |
| When an alert fires | when a day's level is `High` |
| Schedules (EventBridge Scheduler) | `winter-weather-hourly`, `winter-score-morning`. May be disabled until the demo; manual runs are fine. |

## 10. Frontend conventions (Chetnenab)

- All data loading goes through **one module** (`getHistory(userId)`, `getLatest(userId)`). Switching from sample data to the real API changes only that module.
- Keep a **mock-data fallback switch** for the demo (internet or API failure).
- Sample data: `docs/sample/risk_timelines.json`, also copied into `frontend/src/mock/`.
- Must handle `status: "calibrating"` (`score` is null) without crashing: show "Still learning your normal pattern (X of 7 days)."
- Level colors: Normal green, Elevated orange, High red, Calibrating grey.
- Score chart shows threshold lines at 3 and 6. Show a visible line: "Simulated wearable data. Wellness information, not medical advice."
- Screens: main timeline (temperature, PM2.5, score), persona switcher, "why is my risk high?" factor bars, alert preview card, optional "play the cold snap" stepper.
- Hosting: Amplify, or S3 with CloudFront.

## 11. Repo layout

```
README.md             setup guide for everyone
requirements.txt      boto3, pandas, numpy, matplotlib
.gitignore            __pycache__/, .venv/, node_modules/, out/, .env
backend/              check_aws.py, load_readings.py, Lambda code
data-generator/       winter_risk package (generator, scorer, prompts, weather)
frontend/             dashboard
docs/                 CONTRACT.md, TEAM_PLAN.md, sample JSON, architecture diagram
infra/NOTES.md        live URLs, ARNs, resource names as created
infra/create_tables.sh  the commands that created the tables
```

Rules:
- Never commit keys, passwords, `.env` files or saved CLI output that contains account details.
- Small commits, push often. Branch only if two people edit the same file.
- Say in the group chat what you pushed.

## 12. Owners

| Person | Owns |
|---|---|
| Arindol | generator, scorer, Bedrock prompt, data loaders, `winter-lambda-role`, Bedrock access, pitch |
| Arushi | API Gateway, `winter-ingest`, `winter-weather`, `winter-score`, `winter-api`, SNS, EventBridge, architecture diagram |
| Chetnenab | dashboard, hosting, demo walkthrough |

## 13. Schedule checkpoints

- **End of day 1:** one reading goes from `curl` through API Gateway and `winter-ingest` into `winter-readings`. Scorer runs locally. Dashboard shows charts from sample data.
- **End of day 2:** scores computed in the cloud, Bedrock (or fallback) explanation works, an SNS alert email arrives, dashboard shows live data.
- **Day 3 midday:** feature freeze. Only fixes after that. Backup demo video recorded.

## 14. Known limitations (say them in the pitch)

- Wearable data is simulated. Sensitivities are our assumptions. No clinical validation, so no accuracy claims.
- Some Elevated or High days appear without bad weather. They come from simulated bad-sleep nights and are intentional false alarms.
- The Open-Meteo fetcher in `weather.py` has not been tested yet.

## 15. Open items

- [x] Region confirmed: `ap-south-1`
- [x] `winter-readings` table created
- [ ] `winter-weather` and `winter-scores` tables created and listed in `aws dynamodb list-tables`
- [ ] `winter-lambda-role` created (Arindol)
- [ ] Bedrock model ID confirmed in the playground and written in section 1
- [ ] Budget alert set
- [ ] SNS alert recipient emails
- [ ] Open-Meteo fetcher tested (or decided to use the demo weather only)

## 16. Change log

- Region set to `ap-south-1`.
- Added access setup: two IAM identities, `aws login`, CLI version and policy.
- Added the Lambda table: names, triggers, timeouts, layers, owners.
- Added scoring rules, Bedrock rules and the fallback explanation.
- Added alerts, schedules and SNS topic name.
- Added frontend conventions (single data module, mock fallback, calibrating state, level colors).
- Added `vulnerability`, `days_of_history` and `days_needed` to the result shape.
- Noted that scoring needs the previous day's weather row.
- Updated repo layout (README, requirements, infra scripts, sample data).
