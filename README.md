# Pala Alert

**A frost warning call that keeps trying until someone hears it.**

Built for **Winter Hacks 2026 (WeMakeDevs × AWS Builder Center)**.

- **Live Dashboard (AWS Amplify, public view-only):** https://pala-alert.amplify.app/
- **GitHub Repository:** https://github.com/alzz-26/Pala-Alert

> In January 2023, a few nights of ground frost destroyed up to 80% of the potato crop in parts of Punjab and damaged about a quarter of Rajasthan's sown mustard. A single light irrigation the evening before reduces the damage. Farmers don't lack the remedy; they lack a warning in time. Pala Alert calls them at 6 PM in Hindi or Indian English and keeps escalating until someone presses 1.

---

## Why Pala Alert Exists (and How It Differs)

Earlier projects in this tour covered related weather alerts:
- **Kisan Mausam** sent a generic cold-wave text when air temperature fell below 4°C.
- **KisanGuard** sent voice alerts for heat and drought.

Pala Alert targets a winter-only failure mode, **radiative ground frost**:
1. **Ground frost physics, not a 4°C air cutoff.** On clear, calm, dry nights, leaves radiate heat and freeze even while 2 m air temperature stays at 4.5–5°C. Overcast nights at 3°C often don't frost at all.
2. **Voice calls that need no literacy and no internet.** Amazon Polly `Kajal` (Neural) speaks Hindi (`hi-IN`) and Indian English (`en-IN`). Audio is cached in S3 and played on any phone.
3. **Escalation until someone confirms.** Step Functions moves from Farmer → Retry → Family member → Gurdwara granthi / temple pujari loudspeaker relay → flagged **Unreached** on the dashboard. Pressing **1** at any step stops the ladder.
4. **A 7 AM ground-truth loop.** Alerted villages get a morning call ("Was there frost last night? Press 1 for Yes, 2 for No"), and the answers are mapped to check and tune the thresholds.

---

## Architecture (7 AWS Services + Twilio `+91` Voice)

```mermaid
flowchart LR
    EB530["EventBridge Scheduler<br/>(5:30 PM IST)"] --> FS["Lambda: FrostScore<br/>(Open-Meteo hourly)"]
    FS --> DDB[("DynamoDB<br/>Farmers · Alerts · Reports")]
    FS --> SFN["Step Functions<br/>waitForTaskToken ladder"]

    SFN -->|"1. Farmer → 2. Retry →<br/>3. Family → 4. Loudspeaker relay"| PC["Lambda: PlaceCall"]
    PC --> POLLY["Amazon Polly Kajal<br/>(hi-IN / en-IN) cached in S3"]
    PC --> TW["Twilio outbound voice (+91)<br/>or Amplify phone simulator"]
    TW -->|"Press 1 (signed DTMF webhook)"| API["API Gateway HTTP API"]
    API --> CB["Lambda: CallCallback<br/>(SendTaskSuccess)"]
    CB --> SFN
    CB --> DDB

    SFN -->|"All 4 steps timed out"| MU["Lambda: MarkUnreached"]
    MU --> DDB

    EB700["EventBridge Scheduler<br/>(7:00 AM IST)"] --> MC["Lambda: MorningCheckin"]
    MC --> TW

    SSM[("SSM SecureString<br/>Twilio credentials")] -.-> PC
    SSM -.-> CB
    SSM -.-> MC

    UI["AWS Amplify React dashboard<br/>(risk map · ladder · Jan 2023 chart)"] <--> API
    API <--> DDB
```

| AWS Service | Role in Pala Alert |
| :--- | :--- |
| **EventBridge Scheduler** | Daily 5:30 PM IST frost scoring and 7:00 AM IST check-in (`Asia/Kolkata`) |
| **AWS Lambda (Python 3.11)** | `FrostScore`, `PlaceCall`, `CallCallback`, `MarkUnreached`, `MorningCheckin`, `DashboardApi` |
| **AWS Step Functions** | Durable `waitForTaskToken` escalation ladder with `TimeoutSecondsPath` (900 s production, 15 s demo) |
| **Amazon Polly + S3** | `Kajal` Neural Hindi and Indian English (falls back to `Aditi`), cached as MP3 in S3 and served through presigned URLs |
| **Amazon DynamoDB** | `Farmers`, `Alerts` (idempotent conditional writes + `date-index` GSI), `Reports` (`villageDate` + `farmerId`) |
| **API Gateway (HTTP API)** | Dashboard REST API plus the Twilio TwiML and DTMF webhooks |
| **AWS Amplify** | Hosts the React + Vite dashboard: Leaflet risk map, escalation ladder, Jan 2023 chart and phone simulator |

Twilio credentials live in **SSM Parameter Store** as an encrypted SecureString.

> **Why Twilio for `+91` calls?** New AWS accounts can't place Amazon Connect outbound calls to Indian numbers by default, and SNS SMS to India needs multi-day TRAI DLT registration. Pala Alert dials through Twilio's Voice API, using the same S3/Polly audio and the same API Gateway DTMF → Step Functions `SendTaskSuccess` callback that Amazon Connect would use.

---

## Ground-Frost Model & January 2023 Validation

For each farm, `backend/common/frost_model.py` reads hourly Open-Meteo data from **6 PM to 8 AM IST** and estimates the leaf-level minimum:

```text
clear = 1 - cloud_cover / 100                  # clear skies let heat radiate away
calm  = 1.0 (<6 km/h), 0.7 (<11), 0.4 (<16), 0.2
dry   = 0.45 if WMO fog (45/48), 1.0 if evening (T - dew point) > 2°C, else 0.75

ground_min = Tmin - 4.5 * clear * calm * dry
```

Live forecasts also cross-check `soil_temperature_0cm` and use the colder value. The historical archive has no 0 cm soil temperature, so the backtest uses the formula alone.

The model was checked against **Open-Meteo ERA5 archive data for 1–31 January 2023** (`py scripts/validate_jan2023.py`):

| Location (crop) | Pala Alert HIGH nights | Naive 4°C alerts | Coldest night (air → ground) | Key finding |
| :--- | :---: | :---: | :--- | :--- |
| **Jalandhar, Punjab** (potato) | **3** | 6 | 16 Jan (`0.4°C → -1.96°C`) | Fewer false alarms on cloudy nights |
| **Hoshiarpur, Punjab** (potato) | **2** | 6 | 16 Jan (`4.5°C → 0.0°C`) | **Caught the 16 Jan frost a 4°C rule missed** |
| **Bharatpur, Rajasthan** (mustard) | **3** | 4 | 15 Jan (`2.2°C → -0.95°C`) | Matched the 3-night mustard freeze |
| **Hanumangarh, Rajasthan** (mustard) | **3** | 9 | 14 Jan (`2.1°C → -1.05°C`) | Cut 6 cloudy or windy false-alarm nights |

---

## Quick Start (Local, No AWS Needed)

### 1. Run the local backend

```powershell
py backend/local_server.py
```

The API starts on `http://127.0.0.1:8000` (set `HOST` to change it) with 15 seeded farms across Jalandhar, Bharatpur and Hanumangarh. A built-in emulator runs the Step Functions ladder, and no admin key is needed in local mode.

### 2. Run the dashboard

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`, choose **Replay: Jan 16, 2023 Frost** with a 15 s step timeout, and click **Run 6 PM Frost Alert**:
- High-risk villages light up on the map and enter **Step 1: Farmer**.
- Open **Phone Handset**, click **Play Voice**, then press **1 (I heard it)**. The farmer turns green (**Confirmed**).
- Leave another farmer unanswered and watch the ladder move through **Retry → Family → Loudspeaker relay → Unreached**.
- Click **Trigger 7 AM Check-in** and press **1** (frost) or **2** (no frost) to plot ground truth on the map.

---

## Deploy to AWS (`ap-south-1`, Mumbai)

### 1. Store Twilio credentials in SSM (only for real calls)

The credentials never go into Lambda environment variables or CloudFormation. Write them to a temporary file, upload it as a SecureString, then delete the file:

```powershell
'{"accountSid":"ACxxxxxxxx","authToken":"xxxxxxxx","fromNumber":"+1xxxxxxxxxx"}' | Out-File -Encoding ascii twilio.json
aws ssm put-parameter --region ap-south-1 --name /pala-alert/twilio --type SecureString --value file://twilio.json --overwrite
Remove-Item twilio.json
```

### 2. Build and deploy with AWS SAM

```powershell
sam build
sam deploy --guided
```

When prompted, provide:
- `VoiceProvider`: `simulator` for the public demo link, so visitors can't spend Twilio credit. Use `twilio` only while recording real calls.
- `AdminApiKey`: a strong secret, sent as the `X-Admin-Key` header. **Always set it:** without it, the deployed API fails closed and is read-only for everyone.
- `TwilioSsmParameter`: the SecureString name from step 1 (default `/pala-alert/twilio`).
- `TwilioAllowedNumbers`: a comma-separated E.164 allowlist (e.g. `+9198xxxxxxxx,+9199xxxxxxxx`). Twilio will never dial any other number, even with the admin key.
- `DefaultWaitSeconds`: `15` for demo recording, `900` for production.

### 3. Seed the farmers

```powershell
py scripts/seed_dynamodb.py --region ap-south-1 --farmers-table pala-alert-farmers
```

### 4. Host the dashboard on AWS Amplify

Connect this repository in the Amplify console. It reads the root `amplify.yml` (which builds `frontend/` into `dist/`). Add one environment variable:
- `VITE_API_BASE_URL` = the `ApiBaseUrl` output from `sam deploy` (e.g. `https://xxxx.execute-api.ap-south-1.amazonaws.com/prod`)

The public link is **view-only**. Visitors see the map, ladder and validation chart; running alerts needs the admin key, which you enter with **Unlock Admin** in the dashboard. The demo video shows the full flow with real calls.

---

## Security Controls

- **Admin key gate (`X-Admin-Key`, fails closed):** protects `POST /api/farmers`, `PUT /api/farmers/{id}`, `POST /api/run-scoring`, `POST /api/run-checkin`, `POST /api/reset`, `POST /api/seed` and simulator key presses. Without a key, a deployed stack is read-only; only local mode (`PALA_LOCAL_MODE=1`) runs keyless.
- **Phone masking:** public `GET /api/dashboard`, `GET /api/farmers` and `GET /api/simulator/inbox` show `+91••••••0001` and never return Step Functions task tokens.
- **Twilio webhook authentication:** every request to `/api/calls/dtmf` and `/api/calls/twiml` is authenticated via `X-Twilio-Signature` (HMAC-SHA1, constant-time compare) or a per-call HMAC-SHA256 `sig` capability token signed with the SSM Twilio Auth Token (for Twilio Trial accounts that omit the signature header), or it gets `403`. Guessing an alert ID reveals nothing.
- **Twilio secrets in SSM:** read once per Lambda cold start. Only `PlaceCall`, `CallCallback` and `MorningCheckin` get `ssm:GetParameter`, plus `kms:Decrypt` limited to calls made through SSM. If the secret can't be read, no calls go out and webhooks are refused.
- **Number allowlist:** `TWILIO_ALLOWED_NUMBERS` limits who Twilio can ever call.
- **Local server on `127.0.0.1`:** others on the same Wi-Fi can't reach the keyless dev API.

---

## Tests and Validation

```powershell
py -m unittest discover -s tests -v
py scripts/validate_jan2023.py
```

The tests cover the frost model, the escalation flow (idempotent alerts, press 1 completing the task token, Unreached, 7 AM reports), and security (fail-closed admin key, phone masking, valid and forged Twilio signatures, unsigned TwiML, SSM caching and failure, allowlist, offline replay, and the Hindi and English Polly voices).

---

## Advisory Note & AI Tools Disclosure

- **Advisory only:** Pala Alert gives an early warning so farmers can lightly irrigate their fields and cover nurseries the evening before. It doesn't replace local agricultural extension advice.
- **AI coding tools used:** Antigravity / Gemini (scaffolding, AWS SAM templates, frontend components) and Claude Code (code review, security hardening, tests). The team checked the frost-model calibration, the January 2023 validation and the end-to-end runs.
