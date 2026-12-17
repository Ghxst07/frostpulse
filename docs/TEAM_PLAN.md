# Team Plan: 3 Days, Who Does What

Read this top to bottom once. Then keep your own section open while you work.

## The project in plain words

We are building an app that gives each person a daily **"winter strain" score**. The score looks at:

- the person's own body signals (resting heart rate, heart-rate variability, blood pressure, sleep), and
- the weather that day (how cold, how fast it dropped, how smoggy).

We then show it on a dashboard and send a short morning message like "Your blood pressure is higher than usual and it is very cold, consider taking it easy outdoors."

The body data is **simulated** (made up by a program). The weather can be real. This is a wellness demo, not medical advice. Say that out loud every time you present it.

### How the pieces connect (think of a conveyor belt)

1. **Data** arrives (a program sends fake wearable readings).
2. **API Gateway** is the front door. It receives the data.
3. **Lambda** is a small piece of code that runs when something arrives. It saves the data.
4. **DynamoDB** is the database where everything is stored.
5. Another **Lambda** calculates the score and asks **Bedrock** (the AI service) to write the friendly message.
6. **SNS** sends the message as an email.
7. The **dashboard** (the website) reads the scores and draws charts.

### Who owns what

| Person | Owns | In one line |
|---|---|---|
| **Arindol** | data generator, scoring logic, AI message, loading data | the "brain" |
| **Arushi** | AWS: API, Lambdas, schedules, alerts, Bedrock hookup | the "plumbing" |
| **Chetnenab** | the dashboard website | the "face" |

### Rules everyone follows

1. **Region is `ap-south-1` (Mumbai).** Check the region box at the top right of the AWS console every single time. Wrong region is the number one reason things "disappear".
2. **Every AWS thing you create starts with `winter-`** (example: `winter-ingest`). We delete them all at the end.
3. **Read `docs/CONTRACT.md` first.** It lists the exact names, table keys, API routes and data shapes. If you want to change something, change the file and tell the others.
4. **Never put passwords or access keys in the code or in Git.**
5. **If you are stuck for more than 30 minutes, say so in the group chat.** Being stuck quietly costs us the most time.
6. **Commit and push small changes often.** Say what you pushed in the chat.

---

## Before day 1 starts (everyone, 20 minutes)

Do this once. Follow **section 6 of the root README**. In short:

1. Clone the repo, create the virtual environment, run `pip install -r requirements.txt`.
2. Install the AWS CLI (version 2.32 or newer).
3. Sign in to the AWS console in your browser, then run `aws login` in the terminal. Use region `ap-south-1`.
4. Run `aws sts get-caller-identity`. If it prints your account and your name, you are connected.
5. Run `aws configure set cli_pager ""` so the terminal stops getting stuck on `(END)`.

**You are done when:** `python backend/check_aws.py` prints the region and lists the DynamoDB tables.

**Arindol must also do before Arushi starts Lambdas:**
- Create the shared role `winter-lambda-role` (the role that Lambdas use to read and write the database, send alerts and call Bedrock). Normal developer logins are not allowed to create roles, so only the admin can do this.
- Open Bedrock in the console (region `ap-south-1`), run one test prompt, and write the working model name into `docs/CONTRACT.md`. If it asks for access, request it right now.
- Make sure all three DynamoDB tables exist.

---

# DAY 1: Get one piece of data all the way through

**Goal of day 1:** one fake reading travels from a command on your laptop, through the API, into the database. And the dashboard shows charts from sample data.

Do not try to do everything today. One working path beats five half-working ones.

## Arushi, Day 1

### Morning: the front door and the first Lambda

**Step 1. Understand what you are building (10 min).**
You are building the path "someone sends a reading, we save it." Three pieces: an **API** (the front door), a **Lambda** (the code), a **table** (the storage). The table `winter-readings` already exists.

**Step 2. Create the Lambda `winter-ingest`.**
1. AWS console, **Lambda**, **Create function**, **Author from scratch**.
2. Name: `winter-ingest`. Runtime: **Python 3.12**.
3. Under permissions, choose **Use an existing role** and pick `winter-lambda-role`.
4. Create it.

**Step 3. Paste this code** and click **Deploy**:

```python
import json
from decimal import Decimal
import boto3

table = boto3.resource("dynamodb").Table("winter-readings")

def lambda_handler(event, context):
    try:
        body = json.loads(event["body"])
        item = {
            "user_id": body["user_id"],
            "date": body["timestamp"][:10],          # "2026-11-29T07:00:00" -> "2026-11-29"
            "resting_hr": Decimal(str(body["resting_hr"])),
            "hrv_rmssd": Decimal(str(body["hrv"])),   # sent as "hrv", stored as "hrv_rmssd"
            "bp_sys": Decimal(str(body["bp_sys"])),
            "bp_dia": Decimal(str(body["bp_dia"])),
            "sleep_hours": Decimal(str(body["sleep_hours"])),
        }
    except (KeyError, ValueError, TypeError, ArithmeticError):
        return {"statusCode": 400, "body": json.dumps({"error": "bad request"})}

    table.put_item(Item=item)
    return {
        "statusCode": 200,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps({"ok": True, "user_id": item["user_id"], "date": item["date"]}),
    }
```

Why `Decimal`? The database refuses normal decimal numbers (floats). It only accepts `Decimal`. Every Lambda that writes numbers must do this.

**Step 4. Test the Lambda by itself.** In the Lambda page, click **Test**, and use this as the event:

```json
{"body": "{\"user_id\":\"test_user\",\"timestamp\":\"2026-11-29T07:00:00\",\"resting_hr\":70,\"hrv\":40,\"bp_sys\":120,\"bp_dia\":80,\"sleep_hours\":7}"}
```

It should say `statusCode: 200`. Then open DynamoDB, **Tables**, `winter-readings`, **Explore items**, and look for the `test_user` row.

### Afternoon: the API

**Step 5. Create an HTTP API.**
1. Console, **API Gateway**, **Create API**, choose **HTTP API** (not REST API).
2. Name: `winter-api`.
3. Add an integration: Lambda, pick `winter-ingest`.
4. Add the route: method `POST`, path `/readings`.
5. Stage: keep `$default` with auto-deploy on.
6. Copy the **Invoke URL**.

**Step 6. Turn on CORS.** In the API, find **CORS** and set:
- Allowed origins: `*`
- Allowed methods: `GET, POST, OPTIONS`
- Allowed headers: `content-type`

If you skip this, Chetnenab's website will be blocked by the browser later and nobody will understand why.

**Step 7. Test with a command** (replace the URL):

```bash
curl -X POST "https://YOUR-URL/readings" \
  -H "content-type: application/json" \
  -d '{"user_id":"suresh_60","timestamp":"2026-11-29T07:00:00","resting_hr":88,"hrv":17,"bp_sys":176,"bp_dia":99,"sleep_hours":6.1}'
```

You should get `{"ok": true, ...}` back, and the row should appear in `winter-readings`.

**Step 8. Tell everyone.** Paste the API URL into `infra/NOTES.md`, push it, and message the group. Chetnenab and Arindol are waiting for this.

### Evening: the weather Lambda (start it)

**Step 9. Create the Lambda `winter-weather`** (same steps as above, same role). It should call the free Open-Meteo service for Lucknow (latitude 26.85, longitude 80.95), and save a row in `winter-weather` with `location="lucknow"`, `date`, `tmean`, `tmin`, `pm25`. The code to call Open-Meteo is in `data-generator/winter_risk/weather.py` (`fetch_open_meteo`). It has not been tested yet, so test it, and if the names are wrong check the Open-Meteo documentation.

Lambda can reach the internet by default, so this works without extra setup. If it is slow, raise the Lambda timeout to 30 seconds (Configuration, General configuration).

For day 1, a simpler fallback is fine: Arindol loads the built-in demo weather into the table from his laptop.

### Arushi's day 1 is done when
- [ ] `curl` to `POST /readings` returns `ok` and a new row is in `winter-readings`
- [ ] CORS is on
- [ ] API URL is in `infra/NOTES.md` and the group knows
- [ ] Weather Lambda is started (does not need to be finished)

**If stuck:** open **CloudWatch**, **Log groups**, `/aws/lambda/winter-ingest`. The error message is almost always there.

---

## Chetnenab, Day 1

You do **not** need AWS today. You work from sample data, so you are never waiting for anyone.

### Step 1. Get the sample data (10 min)
Open `data-generator/winter_risk/out/risk_timelines.json` (Arindol will push it, or run `python run_demo.py` in that folder). It has 4 people, each with about 45 days. Each day looks like this:

```json
{
  "date": "2026-11-29",
  "status": "ok",
  "score": 12.1,
  "level": "High",
  "factors": [
    {"name": "Blood pressure", "contribution": 4.0, "detail": "176 mmHg vs your usual 151"},
    {"name": "Resting heart rate", "contribution": 3.2, "detail": "88 bpm vs your usual 78"}
  ],
  "env": {"tmean": 5.8, "tmin": -2.1, "pm25": 273, "temp_drop": 7.5},
  "baseline": {"resting_hr": 78, "hrv": 24.8, "bp_sys": 151, "sleep_hours": 6.3},
  "explanation": "Suresh, your winter strain level is high today, ..."
}
```

Copy this file into `frontend/src/mock/` and also into `docs/sample/`.

### Step 2. Know the rules about this data
- `level` is one of: `Normal`, `Elevated`, `High`, `Calibrating`.
- Each person's **first 7 days are `Calibrating`**: `score` is `null` (empty). Your code must not crash on this. Show "Still learning your normal pattern."
- Colors suggestion: Normal green, Elevated orange, High red, Calibrating grey.
- `factors` can include negative numbers. That means "calmer than usual." Show them in green or hide them.

### Step 3. Create the website project
Any tool you know is fine (React with Vite or Next.js). Put it in the `frontend/` folder.

### Step 4. Build the main screen
One page with:
1. **A header** with the person's name and today's level as a big colored badge.
2. **A timeline chart** with the day on the x-axis, showing temperature, PM2.5 (smog), and the risk score. Use two y-axes or two charts stacked, so the story is clear: the temperature falls, smog rises, the score jumps.
3. **Two horizontal lines on the score chart** at 3 (Elevated) and 6 (High).

Read your data from the file through **one function** like `getHistory(userId)`. Later, you only change that one function to call the real API. This is the most important design choice for you today.

### Chetnenab's day 1 is done when
- [ ] The page runs on your laptop with sample data
- [ ] The timeline chart shows temperature, smog and score for one person
- [ ] The level badge changes color correctly
- [ ] Data loading is in one function (`getHistory`)

---

## Arindol, Day 1 (so everyone knows)

- Create `winter-lambda-role`, confirm Bedrock works, create the 3 tables.
- Run the generator, push the sample data, load the simulated readings and weather into DynamoDB from the laptop (`backend/load_readings.py`, plus a weather loader).
- Write `score_all.py`: reads readings and weather from DynamoDB, runs `scorer.py`, writes to `winter-scores`. This proves scoring works on real database data before it becomes a Lambda.
- Test the Bedrock prompt in the playground with a sample from `risk_timelines.json`.

---

# DAY 2: Connect everything and make it smart

**Goal of day 2:** scores are calculated in the cloud, Bedrock writes the message, an email alert arrives, and the dashboard shows live data.

## Arushi, Day 2

### Morning: the scoring Lambda

**Step 1. Understand it.** The scoring Lambda `winter-score` does this: for one person and one day, it reads the last 14 days of readings, reads that day's weather, calls the scorer, calls Bedrock for the message, and saves the result in `winter-scores`.

**Step 2. Get the code from Arindol.** The scorer is a plain Python function in `data-generator/winter_risk/scorer.py`. Copy `scorer.py` and `prompts.py` into the Lambda package (zip them with your handler file).

**Step 3. Add the pandas layer.** The scorer needs pandas and numpy. In the Lambda, **Layers**, **Add a layer**, **AWS layers**, choose the one named **AWS SDK for pandas** that matches Python 3.12. Do not zip pandas yourself.

**Step 4. Write the handler.** Pseudocode:

```
for the user and date:
    history = last 14 rows of winter-readings before today
    today   = row of winter-readings for the date
    weather = row of winter-weather for the date (and the day before)
    result  = score_day(history, today, env, profile)
    prompt  = build_bedrock_prompt(result, first_name)
    text    = call Bedrock with SYSTEM_PROMPT and prompt
              (if Bedrock fails: text = template_explanation(result, first_name))
    save result + text to winter-scores
    if result level is High: send SNS alert
```

Use the **fallback** `template_explanation` if the Bedrock call fails. A demo with a plain message is better than a demo with a crash.

**Step 5. Raise the timeout.** Lambda default is 3 seconds, too short for Bedrock. Set it to 30 to 60 seconds, and memory to 512 MB.

### Afternoon: alerts and the read routes

**Step 6. SNS alert.** Console, **SNS**, **Create topic** (Standard), name `winter-alerts`. Create a subscription, protocol **Email**, with your own address, then open the confirmation email and confirm. Without confirming, no emails arrive. Use `sns.publish` in the scoring Lambda.

**Step 7. The read routes.** Create a second Lambda `winter-api` and add two routes to `winter-api` (the HTTP API):
- `GET /risk/{user_id}` returns the latest item from `winter-scores`
- `GET /history/{user_id}?days=45` returns the last N items, oldest first, as `{"user_id": "...", "days": [...]}`

Convert `Decimal` back to numbers before returning JSON (a small helper for `json.dumps(..., default=float)` works). The exact shapes are in `docs/CONTRACT.md`. Check CORS again for the new routes.

**Step 8. Schedule it.** Console, **EventBridge**, **Scheduler**, create a schedule that runs `winter-weather` every hour, and one that runs `winter-score` every morning. For the demo it is fine to also trigger scoring by hand.

### Evening
Tell Chetnenab the working GET URLs. Test with:

```bash
curl "https://YOUR-URL/history/suresh_60?days=45"
```

### Arushi's day 2 is done when
- [ ] `winter-score` Lambda produces a score and an explanation
- [ ] A High day sends a real email through SNS
- [ ] `GET /risk/...` and `GET /history/...` return real data
- [ ] Schedules exist (can be disabled until the demo)

---

## Chetnenab, Day 2

### Morning: the other screens

1. **Persona switcher.** A dropdown or tabs: Riya, Suresh, Anil, Meera. Picking one reloads the page for that person. This is the heart of the demo: same weather, different people.
2. **"Why is my risk high?" panel.** A horizontal bar chart from `factors`, biggest first, using `name` and `contribution`, with `detail` underneath (for example "176 mmHg vs your usual 151").
3. **Alert preview card.** A card that looks like a phone notification, showing `explanation` text. Add the line "This is wellness information, not medical advice."
4. **Calibrating state.** For the first 7 days show "Still learning your normal pattern (3 of 7 days)."

### Afternoon: connect the real API
When Arushi gives you the URL:
1. Change only `getHistory` (and `getLatest`) to call the real API.
2. Keep a switch (a setting) to fall back to the mock data. This is your safety net for the demo.
3. If the browser shows a **CORS error**, tell Arushi immediately. It is a one-minute fix on her side.

### Evening: the demo moment
Add a **"play the cold snap"** feature: a slider or a play button that steps through the days, so the audience watches the temperature fall, smog rise, and the scores move. This is what wins the demo.

### Chetnenab's day 2 is done when
- [ ] Persona switcher, factor bars and alert card work
- [ ] The dashboard reads from the real API (with a mock fallback switch)
- [ ] A smooth walkthrough of the cold snap is possible

---

## Arindol, Day 2

- Tune the weights so the personas behave as intended (healthy stays calm, hypertensive jumps in the cold snap).
- Finalise the Bedrock prompt and check the output never invents numbers.
- Help Arushi package `scorer.py` into the Lambda; test locally first.
- Write the upload script that sends `post_payloads.json` to the live API (proves the whole path).
- Start writing the pitch.

---

# DAY 3: Freeze, polish, present

**Goal of day 3:** nothing new. Make what exists reliable, and practise.

**Feature freeze at midday.** After that, only fix bugs. If it is not working by then, cut it.

## Arushi, Day 3

### Morning (finish and harden)
1. Fix anything broken from day 2.
2. **Security checklist** (judges ask):
   - Encryption at rest is on for DynamoDB (it is by default), HTTPS everywhere.
   - No keys in code or Git (search the repo).
   - Mention that roles would be tighter in production.
3. Check **CloudWatch logs** exist for each Lambda and no errors repeat.
4. Check costs: Billing, no surprises.

### Afternoon
1. **Architecture diagram.** Use the diagram in the root README as the base (draw it in any tool). It must show: API Gateway, Lambda, DynamoDB, EventBridge, Bedrock, SNS, hosting, IAM and encryption.
2. **Backup plan:** save the API responses of the demo scenario as files. If the internet fails, Chetnenab's mock switch still lets the demo run.
3. **Record a backup demo video** of the full flow (screen recording).

### Arushi's day 3 is done when
- [ ] Architecture diagram is finished
- [ ] The end-to-end flow runs 3 times in a row without errors
- [ ] A backup video exists
- [ ] Resource names, URLs and a short "how it works" are in `infra/NOTES.md`

## Chetnenab, Day 3

### Morning
1. Fix bugs, polish layout, test on a phone-size screen.
2. Add a visible line: "Simulated wearable data. Wellness information, not medical advice."
3. **Deploy** the site (Amplify, or S3 with CloudFront). Test the public link on a different device and network.

### Afternoon
1. Rehearse the demo path (below) until it takes under 2 minutes.
2. Prepare screenshots for the slides.

### Chetnenab's day 3 is done when
- [ ] The site is online at a public link and works on a phone
- [ ] The demo path works end to end, and with the mock fallback too

## Arindol, Day 3

- Final pitch script and slides (problem, solution, architecture, demo, honesty slide, next steps).
- Honesty slide: simulated wearable data, real weather and air quality, wellness tool not diagnosis, no clinical validation, path to real data via Health Connect or Apple Health exports.
- Run the full demo twice with the others, and prepare answers to the likely questions below.

---

# The demo, step by step (about 2 minutes)

1. **Problem (15 sec):** "Cold snaps and smog hit the same mornings, and the same weather affects people very differently."
2. **Normal day (15 sec):** show Suresh calm, Riya calm.
3. **Cold snap (30 sec):** play the timeline. Temperature drops, smog rises.
4. **Same weather, different people (30 sec):** switch between Riya (barely moves) and Suresh (jumps to High). Show the "why" bars: blood pressure and heart rate.
5. **The alert (20 sec):** the email arrives, with the Bedrock message.
6. **Honesty (10 sec):** simulated body data, real weather, wellness not diagnosis.

# Questions judges may ask (and honest answers)

| Question | Answer |
|---|---|
| Is the data real? | Body data is simulated, calibrated to realistic ranges. Weather and air quality are real. |
| How accurate is it? | We don't claim accuracy. It is a transparent rule-based score; next step is validation on real data. |
| Why Bedrock? | It turns the computed numbers into a friendly message, and it only sees numbers we give it. A fallback text exists if it fails. |
| Why not machine learning? | Explainability and no need for training data; every factor's contribution is visible. |
| Privacy? | Encrypted at rest and in transit, per-user data, minimal retention. Production would use tighter roles. |
| Why does the healthy person ever show "High"? | Simulated bad-sleep nights create false alarms on purpose, so the score is not rigged. |

---

# Handoffs: who is waiting for whom

| When | From | To | What |
|---|---|---|---|
| Before day 1 | Arindol | Arushi | `winter-lambda-role`, tables, Bedrock model name |
| Day 1 | Arindol | Chetnenab | sample `risk_timelines.json` |
| Day 1 evening | Arushi | everyone | API URL in `infra/NOTES.md` |
| Day 2 morning | Arindol | Arushi | scorer and prompts code, ready to package |
| Day 2 afternoon | Arushi | Chetnenab | working GET URLs |
| Day 3 midday | everyone | everyone | feature freeze |

Checkpoints to compare against:
- **End of day 1:** a reading goes from `curl` into DynamoDB; the dashboard shows charts from sample data.
- **End of day 2:** live dashboard, Bedrock message works, email alert arrives.
- **Midday day 3:** freeze.

If you are behind at a checkpoint, cut something small (for example SMS, the schedule, or the play button) rather than rushing everything.
