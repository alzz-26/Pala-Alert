# Pala Alert

**A frost warning call that keeps trying until someone hears it.**

Built for **Winter Hacks 2026 (WeMakeDevs × AWS Builder Center)**.

## Core Backend (AWS SAM + Python 3.11)

- **Frost Engine (`backend/common/frost_model.py`):** Radiative ground-frost scoring over Open-Meteo hourly data (6 PM–8 AM IST) plus bundled Jan 16, 2023 offline replay data (`backend/common/replay_jan2023.json`) and Jan 2023 ERA5 backtest (`backend/common/validation_jan2023.json`).
- **Step Functions Escalation (`statemachine/escalation.asl.json`):** `waitForTaskToken` ladder stepping through `Farmer Attempt 1 -> Retry -> Family Member -> Gurdwara/Temple Loudspeaker Relay -> MarkUnreached`.
- **Voice Layer (`backend/common/voice.py`):** Amazon Polly `Kajal` Neural (`hi-IN` & `en-IN`) cached in S3 (`s3v4` presigned URLs) + Twilio `+91` outbound voice & DTMF callbacks.
- **Storage (`backend/common/db.py`):** DynamoDB tables (`Farmers`, `Alerts`, `Reports`) with idempotent alert writes and 15 seeded farms across Jalandhar, Bharatpur, and Hanumangarh.
- **Infrastructure (`template.yaml`):** AWS SAM deploying EventBridge Scheduler, 6 Lambdas, Step Functions, DynamoDB, S3, Polly, and API Gateway HTTP API in `ap-south-1`.

## Run Backend Tests

```powershell
py -m unittest discover -s tests -v
```

## Deploy Core Stack

```powershell
sam build
sam deploy --guided
py scripts/seed_dynamodb.py --region ap-south-1 --farmers-table pala-alert-farmers
```
