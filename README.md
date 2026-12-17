# FrostPulse

An AWS hackathon project (winter theme). It gives each person a daily "winter strain" score that combines their own heart rate, heart-rate variability (HRV), blood pressure and sleep with the day's cold and air quality, then sends a plain-language morning nudge.

> **Important:** This is a wellness-awareness demo. It is **not** a medical device and gives **no diagnosis or medical advice**. All wearable data is **simulated**. Weather and air quality can be real (Open-Meteo) or come from a built-in demo scenario.

---

## 1. The idea in 30 seconds

Cold snaps and smog often hit on the same mornings, especially in North India. The same weather affects people differently: a healthy 25-year-old barely notices, while someone with high blood pressure may be under real strain.

So for each person we:

1. Learn their own normal from their last 14 days (median-based baseline).
2. Compare today's resting HR, HRV and blood pressure to that baseline (z-scores).
3. Add the cold (sudden temperature drop, cold overnight low) and smog (PM2.5), plus a small "cold and smog together" term, scaled up for people with known risk factors.
4. Return a score, a level (Normal, Elevated, High), and **how much each factor contributed**.
5. Have Bedrock turn those numbers into a short, soft-worded nudge.

No model is trained. The score is a transparent rule-based formula, which is easy to explain and defend.

## 2. Architecture

```mermaid
flowchart LR
    GEN[Data generator<br/>simulated wearables] -->|POST /readings| APIGW[API Gateway<br/>HTTP API]
    EB[EventBridge Scheduler<br/>hourly / morning] --> WX[Lambda: weather + AQI]
    WX --> DDBW[(DynamoDB<br/>winter-weather)]
    APIGW --> ING[Lambda: ingest]
    ING --> DDBR[(DynamoDB<br/>winter-readings)]
    EB --> SC[Lambda: score]
    DDBR --> SC
    DDBW --> SC
    SC -->|numbers only| BR[Bedrock<br/>explanation]
    SC --> DDBS[(DynamoDB<br/>winter-scores)]
    SC -->|High level| SNS[SNS<br/>morning alert]
    DDBS --> API[Lambda: GET /risk, /history]
    APIGW --> API
    API --> FE[Dashboard<br/>Amplify / S3]
```

| Piece | AWS service | Job |
|---|---|---|
| Receive readings | API Gateway (HTTP API) + Lambda | Public URL that stores wearable data |
| Hourly weather and AQI | EventBridge Scheduler + Lambda | Pulls weather and PM2.5 |
| Storage | DynamoDB (3 tables) | Readings, weather, scores |
| Scoring | Lambda | Runs the scorer |
| Explanation | Bedrock | Writes the nudge from computed numbers only |
| Alerts | SNS | Email or SMS when level is High |
| Dashboard | Amplify or S3 + CloudFront | Chetnenab's frontend |
| Access and logs | IAM, CloudWatch | Permissions and debugging |

## 3. Repository layout

```
.
├── README.md                this file
├── requirements.txt         laptop dependencies
├── .gitignore
├── backend/                 AWS-facing code (loaders, Lambdas)
│   ├── check_aws.py         confirms your credentials, region, tables
│   └── load_readings.py     loads simulated readings into DynamoDB
├── data-generator/
│   └── winter_risk/         generator + scorer package (see its own README)
│       ├── personas.py      4 simulated people
│       ├── generator.py     makes daily HR, HRV, BP, sleep
│       ├── scorer.py        the risk score (pure function, Lambda-ready)
│       ├── prompts.py       Bedrock prompt + fallback text
│       ├── weather.py       demo weather + Open-Meteo fetcher
│       ├── run_demo.py      end-to-end local run
│       └── tests/
├── frontend/                dashboard
├── docs/
│   ├── CONTRACT.md          the team's agreements (keys, API, shapes)
│   └── (sample JSON, architecture diagram)
└── infra/
    ├── NOTES.md             live URLs, ARNs, table names
    └── create_tables.sh     commands that created the tables
```

Read `docs/CONTRACT.md` before writing any code. It defines table keys, API routes and JSON shapes. If you change something, edit it there and tell the others.

## 4. Team and ownership

| Person | Owns | First task |
|---|---|---|
| **Arindol** | Data generator, scoring logic, Bedrock prompt, DynamoDB loaders | Load simulated data into DynamoDB, run the scorer locally |
| **Arushi** | AWS plumbing: API Gateway, Lambdas, EventBridge, SNS, Bedrock integration | HTTP API, `POST /readings`, Lambda writes a row to DynamoDB |
| **Chetnenab** | Dashboard | Build the main chart page from sample JSON (no AWS needed yet) |

## 5. Shared AWS facts

| Item | Value |
|---|---|
| Region | `ap-south-1` (Mumbai). **Always check the region selector in the console.** |
| Prefix | `winter-` on every resource, so we can find and delete everything at the end |
| Tables | `winter-readings`, `winter-weather`, `winter-scores` (on-demand) |
| Lambda runtime | Python 3.12 |
| Lambda role | `winter-lambda-role` (shared; choose "use existing role") |
| Pandas and numpy in Lambda | AWS-managed "AWS SDK for pandas" layer for our region |
| Bedrock model | see `docs/CONTRACT.md` (fill in once confirmed) |

## 6. Setup (everyone, about 20 minutes)

### 6.1 Prerequisites
- Git
- Python 3.10 or newer (the Lambdas use 3.12)
- **AWS CLI v2, version 2.32.0 or later** (`aws --version`), needed for `aws login`
- A code editor
- Frontend only: Node.js 18+

### 6.2 Clone and create a virtual environment

```bash
git clone <repo-url>
cd <repo-name>

python3 -m venv .venv
source .venv/bin/activate            # Windows PowerShell: .venv\Scripts\Activate.ps1
                                     # Windows cmd:        .venv\Scripts\activate.bat

pip install -r requirements.txt
```

`requirements.txt` should contain at least:

```
boto3
pandas
numpy
matplotlib
```

Always activate the virtual environment before running anything. If you see `ModuleNotFoundError`, you probably forgot.

### 6.3 Connect your terminal to AWS

You will have an IAM user or role created by Arindol (admin for IAM tasks, a power-user dev role for daily coding). Use the **dev** one for coding.

**Recommended: `aws login`** (temporary credentials, no long-term keys):

1. Make sure your IAM identity has the `SignInLocalDevelopmentAccess` managed policy attached (ask Arindol).
2. Sign in to the AWS console in your browser with your user or role.
3. Run:

```bash
aws login
```

4. When asked for a region, enter `ap-south-1`.
5. Verify:

```bash
aws sts get-caller-identity
```

You should see the account ID and your user or role ARN. Sessions last up to 12 hours, so if you later see `ExpiredToken`, run `aws login` again. If Python does not pick up the login, run `pip install --upgrade boto3`.

**Fallback: access keys** (only if `aws login` fails): IAM console, your user, Security credentials, Create access key (CLI). Then run `aws configure`, paste the key and secret, region `ap-south-1`, output `json`. Never commit keys or paste them in chat. Delete the key after the hackathon.

### 6.4 Quality-of-life settings

```bash
aws configure set region ap-south-1
aws configure set cli_pager ""       # stops the "(END)" pager that looks like a hang
```

(If you get stuck in the pager, press `q`.)

### 6.5 Check everything works

```bash
python backend/check_aws.py
```

It should print your region (`ap-south-1`), your identity ARN, and the list of DynamoDB tables.

## 7. Run the data generator and scorer (no AWS needed)

```bash
cd data-generator/winter_risk
python run_demo.py                   # offline demo scenario
python tests/test_pipeline.py        # six sanity tests, all should PASS
cd ../..
```

Outputs appear in `data-generator/winter_risk/out/`:

| File | Use |
|---|---|
| `readings.csv` | simulated wearable readings (loaded into DynamoDB) |
| `post_payloads.json` | bodies for `POST /readings` |
| `risk_timelines.json` | scored days per person (frontend sample data) |
| `scores.csv` | flat table of scores |
| `timeline.png` | chart of weather and scores per person |

To use real weather and air quality instead (needs internet):

```bash
python run_demo.py --real --lat 26.85 --lon 80.95 --start 2025-12-01 --end 2026-01-15
```

> The Open-Meteo fetcher has not been tested yet. Run it once and check the parameter names in the Open-Meteo docs if it errors.

See `data-generator/winter_risk/README.md` for how the score works and its limits.

## 8. AWS setup (one person does this once)

### 8.1 Create the DynamoDB tables

Already created from the CLI. To recreate them, use the commands in `infra/create_tables.sh`:

```bash
aws dynamodb create-table --table-name winter-readings \
  --attribute-definitions AttributeName=user_id,AttributeType=S AttributeName=date,AttributeType=S \
  --key-schema AttributeName=user_id,KeyType=HASH AttributeName=date,KeyType=RANGE \
  --billing-mode PAY_PER_REQUEST --region ap-south-1

aws dynamodb create-table --table-name winter-scores \
  --attribute-definitions AttributeName=user_id,AttributeType=S AttributeName=date,AttributeType=S \
  --key-schema AttributeName=user_id,KeyType=HASH AttributeName=date,KeyType=RANGE \
  --billing-mode PAY_PER_REQUEST --region ap-south-1

aws dynamodb create-table --table-name winter-weather \
  --attribute-definitions AttributeName=location,AttributeType=S AttributeName=date,AttributeType=S \
  --key-schema AttributeName=location,KeyType=HASH AttributeName=date,KeyType=RANGE \
  --billing-mode PAY_PER_REQUEST --region ap-south-1
```

On Windows Command Prompt, put each command on one line and remove the `\` characters. Check with `aws dynamodb list-tables`.

### 8.2 Shared Lambda role

PowerUserAccess cannot create IAM roles, and every Lambda needs one. Arindol (admin) creates `winter-lambda-role` once, with:
- the AWS managed policy `AWSLambdaBasicExecutionRole` (logs),
- permissions for DynamoDB read and write on the three `winter-` tables,
- `sns:Publish` and `bedrock:InvokeModel`.

Everyone then selects "use existing role" when creating a Lambda.

### 8.3 Bedrock

In the Bedrock console, in `ap-south-1`, run one prompt in the playground with the model you plan to use. Some models need a one-time access request, so do this early. Write the working model ID into `docs/CONTRACT.md`.

## 9. Load data into DynamoDB

After generating data (section 7), from the **repo root**:

```bash
python backend/load_readings.py
aws dynamodb scan --table-name winter-readings --max-items 3
```

DynamoDB rejects Python floats, so loaders convert numbers to `Decimal`.

## 10. API reference (summary)

Full details and JSON shapes are in `docs/CONTRACT.md`.

| Route | Purpose |
|---|---|
| `POST /readings` | store one reading (`user_id`, `timestamp`, `resting_hr`, `hrv`, `bp_sys`, `bp_dia`, `sleep_hours`) |
| `GET /risk/{user_id}` | latest scored day |
| `GET /history/{user_id}?days=45` | daily results, oldest first |

The HTTP API must have **CORS enabled** (origin `*`, methods `GET, POST, OPTIONS`, header `content-type`), otherwise the browser blocks the dashboard.

Level bands: **Normal** below 3, **Elevated** 3 to 6, **High** 6 and above. A user's first 7 days are **Calibrating** (no score).

## 11. Demo personas

| ID | Who | What the demo shows |
|---|---|---|
| `riya_25` | healthy 25-year-old | barely reacts to weather |
| `suresh_60` | hypertension, 60 | blood pressure and HR climb sharply in cold |
| `anil_45` | smoker, 45 | most sensitive to smog |
| `meera_52` | non-responder | elevated baseline, almost no weather reaction |

Demo story: a cold snap and smog hit, the same weather moves each person's score differently, and the morning alert fires with a plain-language explanation.

## 12. Working together

- Small commits, push often. Branch only when two people edit the same file.
- Never commit keys, passwords, `.env`, `.venv/` or `out/`.
- Put new URLs, ARNs and resource names in `infra/NOTES.md` as soon as they exist.
- Name every AWS resource with the `winter-` prefix.
- Keep the same region everywhere. If something "disappears", check the region selector first.

### Checkpoints
- **End of day 1:** one reading goes from `curl` through API Gateway and Lambda into `winter-readings`. Scorer runs locally.
- **End of day 2:** dashboard shows live data, Bedrock explanation works, an SNS alert email arrives.
- **Day 3 midday:** feature freeze. Only fixes after that. Record a backup demo video.

## 13. Troubleshooting

| Problem | Likely cause and fix |
|---|---|
| `ModuleNotFoundError` | Virtual environment not active, or `pip install -r requirements.txt` not run |
| `ExpiredToken` / `AccessDeniedException` | Run `aws login` again (sessions end after at most 12 hours) |
| `aws: 'login' is not a command` | AWS CLI is older than 2.32.0; upgrade it |
| Output stuck on `(END)` | Press `q`; run `aws configure set cli_pager ""` |
| Region prints `None` / table not found | `aws configure set region ap-south-1`; check the console region selector |
| `Float types are not supported` | Convert numbers with `Decimal(str(value))` before writing to DynamoDB |
| `AccessDenied` creating a Lambda or role | PowerUser cannot create IAM roles; use `winter-lambda-role` or ask Arindol |
| Browser error "blocked by CORS" | Enable CORS on the HTTP API (section 10) |
| Bedrock `AccessDenied` or model not found | Model access not granted in `ap-south-1`, or wrong model ID; check the playground |
| Lambda cannot import pandas/numpy | Attach the AWS SDK for pandas layer for `ap-south-1`; do not bundle them |
| Lambda logs | CloudWatch, Log groups, `/aws/lambda/<function-name>` |

## 14. Security and privacy notes (for the pitch)

- Health-style data is sensitive. In the design we encrypt at rest (DynamoDB and S3 encryption, KMS) and in transit (HTTPS), partition data per user, and keep retention minimal.
- Lambdas use the execution role, never embedded keys.
- IAM here is deliberately broad for speed. In production we would use least-privilege roles per function.
- Bedrock only receives computed numbers and first names. It is told not to invent numbers or diagnose.

## 15. Honest limitations

- Wearable data is simulated. Cold and smog sensitivities are our assumptions, tuned so the demo is readable. There is no clinical validation, so we do not quote accuracy.
- Some "Elevated" or "High" days appear without bad weather. They come from simulated bad-sleep nights and are intentional false alarms, to avoid a score that looks rigged.
- Path to real data: Health Connect or Apple Health exports uploaded through the same `POST /readings` format, then calibrating weights on real patient data.

## 16. After the hackathon: clean up

Everything is prefixed `winter-`. Delete the tables, Lambdas, API, SNS topic, EventBridge schedules and the role, and delete any access keys you created. Set a budget alert (Billing, Budgets) while you are building.
