# Pitch outline (about 3 minutes + demo)

Written so it stays true whether or not Bedrock access arrives. Pick the matching line at the end.

## Slides

1. **Problem.** Cold snaps and smog hit the same mornings in North India, and the same weather affects people very differently. Existing apps show weather or air quality. None relate it to your own body's baseline.
2. **Idea.** A daily "winter strain" score: your resting heart rate, HRV, blood pressure and sleep compared with *your own* last 14 days, plus the cold and smog, with extra weight for people with known risk factors.
3. **How the score works (one diagram).** Personal baseline (robust median), signed z-scores, weather terms scaled by vulnerability, three levels. Every factor's contribution is visible: the score explains itself. No model is trained.
4. **Architecture (AWS).** EventBridge Scheduler pulls weather and air quality; API Gateway and Lambda ingest readings; DynamoDB stores readings, weather and scores; a scoring Lambda computes the score and writes the explanation; SNS sends the morning alert; the dashboard is hosted on Amplify or S3 and CloudFront. IAM roles, encryption and throttling around it.
5. **Live demo (2 minutes).** See below.
6. **Honesty slide.** Wearable data is simulated, calibrated to realistic ranges. Weather and air quality are real or from a realistic scenario. It is wellness information, not a diagnosis. No clinical validation, so we do not quote accuracy. Some days are flagged without bad weather because we simulate bad-sleep nights on purpose, to avoid a score that looks rigged.
7. **What is next.** Real wearables via Health Connect or Apple Health export through the same `POST /readings`; calibrate weights on real patient data; Cognito sign-in with per-user authorization; Bedrock-written messages.

## Demo script

1. Calm day: Suresh and Riya both Normal.
2. Play the cold snap: temperature falls, PM2.5 rises.
3. Switch between Riya and Suresh: same weather, Suresh jumps to High, Riya stays low.
4. Open "why is my risk high?": blood pressure and resting heart rate, with the weather terms.
5. Show the alert email.
6. Show Riya's false alarm day (bad sleep) as the honesty example: the factors say sleep and heart rate, not weather.

## The explanation line (choose one)

- **If Bedrock is not working:** "The morning message is generated from the computed numbers by a template that can only use those numbers. It is built so a foundation model on Amazon Bedrock can replace it, with the template as the fallback."
- **If Bedrock works:** "Amazon Bedrock writes the message from the computed numbers only. We reject any output that contains a number we did not provide, and fall back to a template if the call fails."

Never claim Bedrock writes the messages unless the demo actually does.

## Likely questions

| Question | Answer |
|---|---|
| Is the data real? | Wearable data is simulated; weather and air quality are real or from a realistic scenario. |
| How accurate? | We do not claim accuracy. It is a transparent rule-based score; next step is validation on real data. |
| Why not machine learning? | Explainability, and no training data exists for this combination. Every factor's contribution is visible. |
| Why does a healthy person ever show High? | Simulated bad-sleep nights create false alarms on purpose, and the app shows the cause. |
| Why AWS-native? | Serverless pieces scale to zero cost at rest: API Gateway, Lambda, DynamoDB, EventBridge, SNS. |
| Privacy and security? | Simulated data only in the demo; encryption at rest and in transit, a write secret, validation, throttling. Production adds Cognito and per-user authorization. |
| Why is the API open for reads? | Disposable demo with simulated data. Production would use a JWT authorizer. |
