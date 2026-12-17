# Winter Risk: generator + scorer

Wellness-awareness demo. Not a medical device, not a diagnosis. All wearable data is SIMULATED.

## Run it (Python 3.10+, numpy, pandas, matplotlib)

    pip install numpy pandas matplotlib
    python run_demo.py                  # offline synthetic cold-snap scenario
    python tests/test_pipeline.py       # 6 sanity tests
    python run_demo.py --real --lat 26.85 --lon 80.95 --start 2025-12-01 --end 2026-01-15   # real weather/AQI

Outputs go to `out/`: `readings.csv`, `post_payloads.json` (bodies for POST /readings),
`risk_timelines.json` (per-user daily score, level, factor contributions, explanation),
`scores.csv`, `timeline.png`.

## Files

| File | Who | What |
|---|---|---|
| `personas.py` | Arindol | 4 personas: healthy 25, hypertensive 60, smoker 45, non-responder 52 |
| `weather.py` | Arushi | built-in demo scenario + Open-Meteo fetcher (real data) |
| `generator.py` | Arindol | simulates daily HR, HRV, BP, sleep |
| `scorer.py` | Arindol -> Arushi | pure function `score_day(history, today, env, profile)`: paste into a Lambda |
| `prompts.py` | Arindol | Bedrock prompt + no-LLM fallback text |
| `run_demo.py` | all | end-to-end run, charts, summary |

## How the score works

1. Baseline = median and MAD-based spread of the user's previous 14 days (robust, so a multi-day
   cold snap does not drag the baseline up). First 7 days: "Calibrating", no score.
2. Body signals: z-scores for resting HR (up = strain), HRV on a log scale (down = strain),
   systolic BP (up = strain). Signed and capped at 4, so better-than-usual readings offset worse ones.
3. Short sleep vs the user's own norm adds a little.
4. Environment: 24h temperature drop + cold overnight low, PM2.5 above 60 ug/m3, and a small
   cold-AND-smog interaction term. These are multiplied by a vulnerability factor
   (age 55+, hypertension, smoker, cardiac history).
5. Level: Normal < 3, Elevated 3 to 6, High >= 6. Every factor's contribution is returned
   for the "why is my risk high?" bar.

All weights and thresholds are set by judgment (see top of `scorer.py`), not fitted to data.

## Known limitations (say these out loud in the pitch)

- Cold and smog sensitivities in `personas.py` are our assumptions, tuned so the demo is readable.
  No clinical validation. Do not quote accuracy.
- The generator and scorer both depend on temperature, so a response is expected. To reduce
  circularity the generator adds a lagged effect, noisy day-to-day response, random poor-sleep
  nights (false alarms) and a non-responder persona.
- Across 40 random seeds on the demo scenario: healthy persona averages about 2.0 on cold-snap days
  (vs 0.8 otherwise), hypertensive about 4.7, smoker about 4.3, non-responder about 1.8. On ordinary days
  roughly 6 to 15 percent of days are flagged Elevated or High, mostly from simulated bad sleep.
  With the default seed (7) the healthy persona does reach High twice (one bad-sleep day, one cold-snap day).
- `fetch_open_meteo()` was NOT run during development (no internet in the build sandbox). Test it once
  and check parameter names against the Open-Meteo docs.
- DBP is generated and stored but not used in the score.

## Using it in AWS

- Lambda (scoring): load the user's last 14 readings from DynamoDB into a DataFrame, call
  `score_day(...)`, store the result. Put pandas/numpy in a Lambda layer.
- Bedrock: send `build_bedrock_prompt(result, first_name)` with `SYSTEM_PROMPT` as the system message.
  If the call fails, fall back to `template_explanation(result, first_name)`.
- Upload: `post_payloads.json` matches the planned POST /readings body.
