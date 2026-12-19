# Contract patch (paste into docs/CONTRACT.md)

## 1. Section 1 (Basics): replace the Bedrock row

| Bedrock model | **Not available yet** (account-level access pending). The **template explanation is the live path**. If Bedrock access arrives, set the model ID on `winter-score`; the code falls back to the template on any failure and rejects output that contains numbers we did not provide. |

## 2. Section 4 (Lambda functions): add under "Rules"

- `winter-score` ships with `scorer.py`, `prompts.py` and `profiles.py`. Run `python backend/check_sync.py` before every deploy so the Lambda copies match `data-generator/winter_risk/`.
- The scorer must always be called **with the user's profile** (`PROFILES.get(user_id)`). Without it every user gets vulnerability 1.0 and the hypertensive and smoker personas lose their weather amplification.
- Source of truth for numbers: **DynamoDB (`winter-scores`)**. Sample JSON for the dashboard is exported from it with `backend/export_scores.py`. Quote live numbers in the pitch.

## 3. Section 5 (API): replace the CORS paragraph with this

### API access and abuse protection

This is a disposable demo API. It holds **simulated data only**. Never send real personal or health data to it. It is deleted after the hackathon.

- **Writes need a shared secret.** `POST /readings` requires the header `x-api-key`, checked inside `winter-ingest` against the Lambda environment variable `INGEST_KEY`. The key is never committed to Git and is shared only in the private team chat.
- **Input is validated.** `user_id` must be one of the 4 demo users and each value must be in a plausible range, otherwise 400.
- **Public routes cannot trigger paid services.** No API route calls Bedrock or SNS. Scoring and alerts run only from EventBridge or a manual run.
- **GET routes are public** and return simulated data. The dashboard cannot keep a secret, so we do not pretend it is protected.
- **Throttling is on** at the API Gateway stage (for example rate 10 requests per second, burst 20). `upload_readings.py` paces itself to stay under this.
- **CORS:** `*` while developing. After the dashboard is deployed, restrict the allowed origin to the dashboard URL (plus `http://localhost:5173` for local work). CORS is a browser rule, not security.
- **Budget alert** at about $10 is mandatory.
- **Production path (pitch):** Cognito sign-in with a JWT authorizer on the HTTP API, authorization so each user can only read their own `user_id`, AWS WAF, and per-user rate limits.

## 4. Section 12 (Owners): add a row or note

Profiles: demo user profiles live in `data-generator/winter_risk/profiles.py` (a plain dict, kept in sync with `personas.py` by a test). A real profile store is future work.

## 5. Section 15 (Open items)

- [x] Region confirmed: `ap-south-1`
- [x] Tables created and loaded (180 readings, 45 weather rows under `lucknow`, 180 scores)
- [ ] `winter-lambda-role` verified: `aws iam get-role --role-name winter-lambda-role` (run as admin)
- [ ] Missing-profile fix deployed to `winter-score` and scores regenerated (expected: Suresh 2026-11-29 about 12.11)
- [ ] SNS subscription confirmed and a test alert received
- [ ] Round-trip test passes (`backend/roundtrip_test.py`)
- [ ] Budget alert set
- [ ] Bedrock access (parked, last integration)
- [ ] Open-Meteo fetcher tested (or decided to use the demo weather only)

## 6. Section 16 (Change log): add

- Bedrock moved to last integration; template explanation is the live path.
- Fixed: scoring now passes user profiles (vulnerability factor) via `profiles.py`.
- Added API abuse protection (shared secret on writes, validation, throttling).
- DynamoDB declared the source of truth for sample data; added `export_scores.py`.
- Added Day 2 tools: `upload_readings.py`, `invoke_lambda.py`, `roundtrip_test.py`, `check_sync.py`, `explain_day.py`, `compare_weather.py`, `tools/sweep.py`.
