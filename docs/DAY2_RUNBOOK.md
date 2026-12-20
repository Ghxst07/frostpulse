# Day 2 Runbook (Arindol) - everything except Bedrock

Bedrock is parked until access arrives. The template explanation is the live path. Nothing below needs Bedrock.

All commands run from the **repo root** with the virtual environment active and `aws login` valid.

## Step 0. Add the new files

Copy these into the repo (same paths) and commit:

| File | Purpose |
|---|---|
| `data-generator/winter_risk/profiles.py` | user profiles for the vulnerability factor (the bug fix) |
| `data-generator/winter_risk/tests/test_profiles.py` | keeps `profiles.py` and `personas.py` in sync |
| `data-generator/winter_risk/tools/sweep.py` | tuning across 40 seeds |
| `backend/export_scores.py` | DynamoDB scores to dashboard JSON |
| `backend/explain_day.py` | see why one day got its score |
| `backend/compare_weather.py` | optional: DynamoDB weather vs demo weather |
| `backend/check_sync.py` | Lambda copies match the canonical code |
| `backend/upload_readings.py` | send readings through the real API |
| `backend/invoke_lambda.py` | invoke a Lambda from the terminal |
| `backend/roundtrip_test.py` | the Day 2 end-to-end checkpoint |
| `backend/tests/test_day2_tools.py` | offline tests for the tools |

Check they work offline:

```bash
python backend/tests/test_day2_tools.py
python data-generator/winter_risk/tests/test_profiles.py
python data-generator/winter_risk/tests/test_pipeline.py
```

All lines should say `PASS`.

---

## Step 1. Fix the missing-profile bug (most important)

**What we found:** your live scores for Suresh (10.89 and 9.63) equal what the scorer gives when it is called with **no user profile**. With the profile, the same days score 12.11 and 10.40. Riya matches because her multiplier is 1.0 anyway. So the live scoring is treating everyone as "vulnerability 1.0", and the hypertensive and smoker personas lose their weather amplification.

**The fix.** Wherever `score_day(...)` or `score_timeline(...)` is called, pass the user's profile. That is in two places: `run_scores.py` and the `winter-score` Lambda handler.

```python
from profiles import PROFILES

profile = PROFILES.get(user_id)          # unknown users -> None -> vulnerability 1.0
result = score_day(history, today, env, profile)
# or: score_timeline(readings_df, weather_df, profile)
```

Then:

1. Copy `profiles.py` into the `winter-score` Lambda folder (next to `scorer.py` and `prompts.py`).
2. `python backend/check_sync.py` should print `OK` for every copy. Use `--fix` if a copy is stale.
3. Re-run your scoring script (`run_scores.py`). It overwrites `winter-scores`.
4. Verify:

```bash
python backend/explain_day.py suresh_60 2026-11-29
```

You should see `vulnerability=1.7` and a score of about **12.11** (local reference with the default seed). Other reference values: `suresh_60` 2026-11-30 is **10.4**, `anil_45` 2026-12-01 is **7.78**, `riya_25` 2026-11-30 is **7.35** (unchanged).

5. Ask Arushi to **redeploy `winter-score`** with `profiles.py` in the zip.

If the numbers still differ, run the optional weather check:

```bash
python backend/compare_weather.py          # add --fix to overwrite with demo_cold_snap()
```

---

## Step 2. Decide about Riya's 11-30 High

Look at what drove it:

```bash
python backend/explain_day.py riya_25 2026-11-30 --around 3
```

In the local run, her 7.35 is **body signals** (HRV 2.7, heart rate 1.8, blood pressure 1.2), with weather adding only about 0.5. That is a random draw from her own noise, not a strong weather reaction.

Check how typical it is:

```bash
cd data-generator/winter_risk
python tools/sweep.py --breakdown riya_25
cd ../..
```

Expected: over 40 seeds, Riya's cold-snap average is about **2.05** (close to Meera's 1.75) and she reaches High on only about **4%** of cold-snap days. Seed 7 is an unlucky draw.

Your options, all honest:
1. **Keep the data and tell the truth.** Present Riya's 11-30 as a false alarm: "her own readings were unusual that day, and the app shows it was heart rate and HRV, not the weather." Judges like this.
2. **Tune the assumptions** (lower Riya's `hrv_ln_sd` or the `cold_*` values in `personas.py`), rerun `sweep.py`, and keep changes only if the averages still make sense. Then regenerate and reload everything (see "Retune pipeline" below).
3. **Do not** change the seed until Riya looks good. That is cherry-picking.

### Retune pipeline (only if you change personas or weights)

```bash
cd data-generator/winter_risk && python run_demo.py && cd ../..   # new readings.csv and post_payloads.json
python backend/load_readings.py                                    # or upload through the API (Step 5)
python run_scores.py                                               # re-score (use your script's path)
python backend/export_scores.py
```

Then copy the changed `scorer.py`, `prompts.py` or `profiles.py` into the Lambda folder, run `check_sync.py`, and ask Arushi to redeploy.

---

## Step 3. Export scores for the dashboard

DynamoDB is the source of truth, so the dashboard's mock data must come from it.

```bash
python backend/export_scores.py                       # writes docs/sample/risk_timelines.json
cp docs/sample/risk_timelines.json frontend/src/mock/risk_timelines.json
git add docs/sample frontend/src/mock
git commit -m "Refresh sample data from live scores"
git push
```

Message Chetnenab: "new sample file, numbers now match the live API."

Update the example in `CONTRACT.md` section 5 to use a live number (for example Suresh 11-29 about 12.11 after the fix).

---

## Step 4. Send readings through the real API

You need from Arushi: the **API URL** and, if she added the guard, the **INGEST_KEY**.

```bash
export WINTER_API_URL="https://xxxx.execute-api.ap-south-1.amazonaws.com"   # no /readings at the end
export INGEST_KEY="..."            # only if winter-ingest checks x-api-key

python backend/upload_readings.py --dry-run
python backend/upload_readings.py --user suresh_60 --limit 5     # small test
aws dynamodb scan --table-name winter-readings --max-items 3 --region ap-south-1
python backend/upload_readings.py                                # all 180
```

Re-running is safe: the same user and date just overwrites the row.

| Result | Meaning |
|---|---|
| `401` | missing or wrong `x-api-key` |
| `400` | validation failed (unknown `user_id`, or a value outside the allowed range) |
| `0` | cannot connect: check the URL |
| `403` / `404` | route not created or wrong stage URL |

---

## Step 5. Test the SNS alert (independent of the Lambda first)

1. Find the topic and check the subscription is confirmed:

```bash
aws sns list-topics --region ap-south-1
aws sns list-subscriptions-by-topic --topic-arn <TOPIC_ARN> --region ap-south-1 \
  --query "Subscriptions[].[Endpoint,SubscriptionArn]"
```

If the second column says `PendingConfirmation`, open the confirmation email and click the link. No emails arrive until then.

2. Send a plain test message:

```bash
aws sns publish --topic-arn <TOPIC_ARN> --region ap-south-1 \
  --subject "winter test" --message "SNS works"
```

3. Now trigger the scoring Lambda for a known High day. First open the `winter-score` handler and find the keys it reads from `event`. Then:

```bash
python backend/invoke_lambda.py winter-score '{"user_id": "suresh_60", "date": "2026-11-29"}'
```

Adjust the keys to match the handler. If your handler only sends alerts when an option is set (your backfill showed `alert_sent` False), set that option in the event. Then check your inbox and:

```bash
python backend/explain_day.py suresh_60 2026-11-29       # alert_sent should now be True
```

If the Lambda errors, read the log tail that `invoke_lambda.py` prints.

---

## Step 6. Day 2 checkpoint: one reading through the whole live system

```bash
python backend/roundtrip_test.py --restore \
  --event-template '{"user_id": "{user_id}", "date": "{date}"}'
```

Edit `--event-template` to match the handler's event keys. It will:
1. POST an extreme reading for `suresh_60` on 2026-12-15 through the API.
2. Run `winter-score` for that day.
3. Call `GET /risk/suresh_60` and require the new day with a High-looking score.
4. With `--restore`, put the original reading back. Then run `winter-score` once more for 2026-12-15 so the stored score matches the restored reading.

`RESULT: PASS` means: API Gateway, `winter-ingest`, DynamoDB, scoring and the read route all work together.

---

## Step 7. Paperwork

1. Merge `docs/CONTRACT_PATCH.md` into `docs/CONTRACT.md` (security section, Bedrock note, profile decision, change log).
2. Add the broad Bedrock and Lambda permissions you gave Arushi to the cleanup list.
3. Outline the pitch with `docs/PITCH_OUTLINE.md`.

---

## When Bedrock finally works (do not do this today)

Per your summary, the code already falls back to the template when there is no model ID or the call fails, and rejects output with invented numbers. So turning Bedrock on should only need: the model ID on the `winter-score` Lambda (as that code expects it), the Marketplace and `bedrock:InvokeModel` permissions (including inference profile ARNs if you use one), and a short client timeout. Test it first on one day with `invoke_lambda.py`, and keep the fallback as the safety net.

---

## If something fails

| Symptom | Check |
|---|---|
| `ModuleNotFoundError: boto3` | virtual environment not active |
| `ExpiredToken` | run `aws login` again |
| Scores still differ from the reference | Step 1 not deployed: `check_sync.py`, redeploy, re-score |
| Scoring Lambda says `KeyError` | the event keys do not match the handler: open the handler |
| `GET /risk` returns an old day | the scoring Lambda wrote another date, or scoring has not run |
| `winter-score` times out | raise timeout to 60 s and memory to 512 MB; check the pandas layer |
| Emails never arrive | subscription still `PendingConfirmation`, or spam folder |
