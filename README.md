# Healthcare Revenue Cycle Management (HRCM)

[![Tests](https://github.com/Sanjana1485544/hrcm-project/actions/workflows/ci.yml/badge.svg)](https://github.com/Sanjana1485544/hrcm-project/actions/workflows/ci.yml)

The revenue cycle is how a hospital gets paid: patient visit, bill, insurance claim, payment. This system stores that cycle, reports on it, and uses AI to catch the problems that cost money: claims likely to be denied, unusual bills, broken data feeds and messy medical records.

It uses Django, PostgreSQL, Kafka, Spark and Metabase, with models for claim denial, semantic search over medical notes, and reading scanned lab reports.

![The overview: visits, bills, claims and payments, and why claims are denied](docs/images/app_home.png)

![Following one bill from the visit to the last payment](docs/images/app_bill.png)

**Live site:** [interactive demo](https://healthcare-rcm-pzcy.onrender.com/demo/) and [API documentation](https://healthcare-rcm-pzcy.onrender.com/api/docs/). The Overview and Follow a bill screens read a live PostgreSQL database through the API. It runs on a free server that sleeps when unused, so the first visit can take a minute or two.

**Video:** [an eight-minute tour with subtitles](docs/video/HRCM-demo.mp4), filmed on the running services.

**On your own computer:** `python -m http.server --directory docs/demo`, then open http://localhost:8000. The demo runs in the browser with no installs.

All patients, notes, claims, insurers and lab feeds are synthetic. This is a learning project, not a medical tool.

## What it does

| View | What you can do |
|---|---|
| **Overview** | Follow money from visit to payment, select a stage or a month, and see where unpaid money sits. Read live from PostgreSQL. |
| **Follow a bill** | Trace one bill through its visit, claim and every payment, with what was still owed after each step. Read live from PostgreSQL. |
| **Search patients** | Search "failing heart, not on aspirin", then edit the rules it understood. It asks when it is unsure, and learns your answer straight away. |
| **Code a note** | Paste a messy note and get coded facts (ICD-10-CM, RxNorm, LOINC), converted units, denied symptoms, family history and hidden identifiers |
| **Read a scan** | Tilt, blur or stain a lab report, then watch a CNN read it, hide identifiers and flag doubtful numbers. Select any character to see what the network saw. |
| **Teach the model** | Answer the terms that confuse the model most, then retrain it in the browser |
| **Compare treatments** | See an unfair comparison of two drugs point the wrong way, then correct it |
| **Pipeline crash test** | Crash a raw → clean → ready pipeline, restart it, and trace any value to its source |
| **Feed monitor** | Damage a hospital lab feed and see whether the monitor finds the cause |
| **Predict a denial** | Change a claim and see its denial risk, the reasons, and what would lower it |
| **Test results** | See every measured result, including the weak ones |

## Backend design

```mermaid
flowchart LR
    U[Staff] -->|JWT + role| A[Django API on gunicorn]
    A -->|one transaction| D[(PostgreSQL: record + outbox event)]
    A --> L[(Audit log, locked by a trigger)]
    D --> R[Relay] -->|at least once| K[Kafka]
    K --> S[Spark: score claim]
    S -->|same event id is kept once| D
    D --> M[Metabase]
```

| Problem | What the system does |
|---|---|
| The server crashes after saving a claim but before telling Kafka | The event is saved in the same transaction as the claim (transactional outbox). A relay sends it later, so it cannot be lost. |
| The relay or Spark crashes and repeats work | Every event has an id, and the database keeps one prediction per id. Repeats change nothing. |
| A client times out and sends a payment again | With the same `Idempotency-Key`, it gets the first answer back. A unique constraint makes this safe even when both arrive together. |
| Two payments for one bill arrive together | The bill's row is locked while a payment is added, so they take turns. A payment for more than is still owed is refused, and a database constraint backs this up. |
| Someone edits a payment, so a bill's total is wrong | Payments can be added but never changed, and the paid total cannot be typed in. It only follows from payments. |
| Staff open records they should not see | Each role reaches only its own resources, and clinicians reach only patients assigned to them. Others look as if they do not exist. A new endpoint that names no resource is refused by default. |
| A clinician needs an unassigned patient in an emergency | They give a reason and get access for one hour. The reason and the request are recorded. |
| Someone asks "who looked at this patient?" | Every API and admin request is recorded, including refused ones. PostgreSQL refuses edits and deletes to that log. |
| Someone guesses passwords | Login is limited to about 10 tries a minute per address, counted across all server processes |

`scripts/crash_test.sh` proves the first two on real Kafka, Spark and PostgreSQL: it kills the relay and Spark, makes every event repeat, and checks that each is stored once. It runs on GitHub after every change.

### Roles

| Role | Can read | Can create and update |
|---|---|---|
| Billing | Patients, appointments, providers, predictions, reports | Claims, bills, payments |
| Clinician (assigned patients only) | Providers, note search | Patients, appointments, history, medications, tests |
| Analyst | Reports only | Nothing |
| Auditor | The audit log only | Nothing |
| Demo (visitors to the public site) | Revenue cycle totals and unnamed bills | Nothing |

Only superusers can delete. In the admin site, open a user and add the group to give a role, and use Care assignments to give a clinician their patients.

### How the records link

```mermaid
erDiagram
    PATIENT ||--o{ VISIT : has
    VISIT ||--o{ BILL : "is billed as"
    BILL ||--o{ CLAIM : "is claimed from an insurer"
    BILL ||--o{ PAYMENT : "is paid by"
    CLAIM ||--o{ PREDICTION : "is scored as"
```

A bill must belong to the same patient as its visit, and a claim cannot be larger than its bill. The Overview and Follow a bill screens read `/api/cycle/`, which runs the SQL in `analytics/cycle/`. A visitor gets a five-minute token for the read-only Demo role from `/api/demo-token/`. This works only when `DEMO_ACCESS` is on, and it should never be on beside real patient data.

The other screens (search, notes, scans, teaching and so on) run their models in the browser on purpose, so nothing typed into them leaves the page. The same search also runs on the server at `/api/ai/search/`.

### Load test

<!-- load:start -->
Measured on 2026-12-24 on a GitHub Actions machine with 4 CPUs, shared by the server, PostgreSQL, Metabase and the test itself.

| Request | People at once | Requests per second | Median | 95% finish within | Failed |
|---|---|---|---|---|---|
| List claims | 1 | 190 | 5 ms | 6 ms | 0 |
| List claims | 10 | 454 | 19 ms | 40 ms | 0 |
| List claims | 50 | 452 | 103 ms | 151 ms | 0 |
| Revenue cycle overview | 1 | 53 | 18 ms | 22 ms | 0 |
| Revenue cycle overview | 10 | 121 | 82 ms | 110 ms | 0 |
| Revenue cycle overview | 50 | 112 | 390 ms | 667 ms | 0 |
| Monthly revenue report | 1 | 266 | 4 ms | 4 ms | 0 |
| Monthly revenue report | 10 | 648 | 14 ms | 25 ms | 0 |
| Monthly revenue report | 50 | 670 | 55 ms | 129 ms | 0 |
| Semantic search | 1 | 131 | 6 ms | 14 ms | 0 |
| Semantic search | 10 | 343 | 30 ms | 54 ms | 0 |
| Semantic search | 50 | 349 | 110 ms | 270 ms | 0 |
| Save a payment | 1 | 145 | 7 ms | 8 ms | 0 |
| Save a payment | 10 | 371 | 26 ms | 37 ms | 0 |
| Save a payment | 50 | 366 | 124 ms | 181 ms | 0 |

**Retry test:** the same payment sent 50 times at the same moment. All 50 got an answer; 1 payment was stored.

**Overpayment test:** 50 different payments of ₹1 sent together to one bill of ₹10. 10 were accepted, 40 were refused, and the bill shows ₹10 paid.
<!-- load:end -->

## How the search works

```mermaid
flowchart LR
    A[Question or note] --> B[Split into phrases]
    B --> C{Known name?}
    C -- yes --> E[Concept]
    C -- no --> D[Trained encoder: nearest concept]
    D -- 0.75 or more --> E
    D -- below 0.75 --> F[Ask a person] --> E
    E --> G[Check denial, family history, units]
    G --> H[Match patients on concepts, labs, age, sex]
```

The encoder is trained from scratch in NumPy (`clinical_ai/encoder.py`). It learns a 48-number vector for each word and letter pattern. Contrastive training pulls names of the same concept together and pushes other concepts apart. The model is 393 KB, small enough to run in a browser.

## Measured results

The test names were kept out of training, lookup and threshold choice.

| Match a new name to the right concept (177 names) | Correct |
|---|---|
| Edit distance | 69.5% |
| Character TF-IDF | 85.3% |
| **Trained encoder** | **89.8%** |

The encoder accepts 88% of new names by itself and is right on 97% of those.

| Find patients (156 questions, 600 notes) | First 10 correct |
|---|---|
| Keyword search (BM25) | 44% |
| **This search** | **80%** |
| This search with one click of help | 84% |

| Read a note | F1 score |
|---|---|
| Names it knows, with some typos | 0.997 |
| Names it has never seen | 0.908 |

- **Scans:** 96% to 97% of characters read correctly on three fonts the CNN never saw. Without straightening, tilted pages drop to 12%. Only 251 of 360 lab values were read correctly, but no wrong value passed without a warning. 335 of 360 identifiers were hidden.
- **Teaching:** checking the 45 most confusing of 177 terms finds all 18 model mistakes; a random 45 would find about 5. Retraining lifts misspellings of taught terms from 89% to 99%, and barely changes terms nobody taught.
- **Treatments:** the plain comparison points the wrong way in 200 of 200 simulated studies. After weighting, the average estimate is -10.2 points against a true -10.3, and the 95% range contains the truth in 187 of 200. With kidney disease and earlier admissions hidden, the method fails too.
- **Pipeline:** 38 of 38 crashed and restarted runs match a run that never crashed. Saving the checkpoint separately gives 0 of 38.
- **Monitor:** caught 60 of 60 for each of five sudden faults. One-day 20% shifts are harder: 35 of 60. A five-day check lifts slow 20% drifts caught from 51 to 84 of 100, with 9 false alarms in 1,200 healthy checks.
- **Denials:** a tuned cut-off catches 76 of 97 denied claims, up from 46. The cost is that 162 of 375 claims go to review.

### Limits

The scan reader handles fixed-width print only, not handwriting. Hiding 335 of 360 identifiers is not good enough for real patient data. The notes follow a few sentence patterns, and one author wrote both the training names and the test names. The vocabulary has 59 concepts. On unseen lab names, only 75% of values were read correctly. Real notes would score lower.

Run it yourself:

```bash
python -m clinical_ai.train         # train the encoder, write the notes
python -m clinical_ai.scans         # train and test the scan reader (needs the listed fonts)
python -m clinical_ai.evaluate      # measure everything
python -m clinical_ai.export_demo   # refresh the browser app
```

![Searching patient notes in everyday words](docs/images/app_ask.png)

![Turning a note into coded facts](docs/images/app_clean.png)

![Breaking a lab feed](docs/images/app_break.png)

### Comparing with transformers

The same 177 held-out names, measured on a GitHub Actions machine without a GPU:

| Model | Correct | In top 3 | Time per phrase | Weights |
|---|---|---|---|---|
| HRCM encoder | 89.8% | 95.5% | 0.18 ms | 0.4 million |
| MiniLM (general English) | 93.2% | 96.6% | 9.1 ms | 23 million |
| SapBERT (medical names) | 95.5% | 97.2% | 44.8 ms | 109 million |

The pretrained models are more accurate. This project's encoder is about 280 times smaller than SapBERT and about 250 times faster, and it runs in a browser. A sensible production design would use it first and send only unsure terms to SapBERT; that combination has not been built or measured here.

To repeat it, open the Actions tab and choose "Run workflow", or run `pip install sentence-transformers && python -m scripts.compare_transformers`.

![Reading a damaged scan](docs/images/app_scan.png)

![Correcting an unfair treatment comparison](docs/images/app_treat.png)

![A pipeline after a crash](docs/images/app_pipe.png)

## Technologies

| Area | Technology | Used for |
|---|---|---|
| Backend | Django, Django REST Framework, JWT, gunicorn | Database models, admin, API, login, serving requests |
| API docs | OpenAPI, Swagger UI | Trying the API in the browser |
| Databases | SQLite, PostgreSQL | Local use; the full setup |
| Streaming | Apache Kafka | Carries an event when a record changes |
| Big data | PySpark, Spark MLlib | Scores claim events as they arrive |
| Data work | Python, NumPy, pandas, SQL | Synthetic data, analysis, reports |
| Semantic search | NumPy | Encoder with contrastive training, from scratch |
| Computer vision | NumPy, Pillow | Straightening, character grid, CNN from scratch |
| Classic ML | scikit-learn | Claim denials, unusual bills, baselines |
| Statistics | NumPy | Propensity weighting, Kaplan-Meier curves, bootstrap |
| Interactive app | HTML, CSS, JavaScript, Canvas, SVG | Runs every model in the browser |
| Dashboard | Metabase | Revenue reports |
| Running and testing | Docker Compose, GitHub Actions, pytest, Playwright | Services, automatic tests, screenshots |

## Revenue cycle results

These images come from the seeded data (`python scripts/generate_outcomes.py` recreates them).

### Revenue cycle overview

![Revenue cycle overview](docs/images/analytics_overview.png)

Drawn with matplotlib from the same SQL files that the Metabase dashboard uses.

### Claim approval prediction

![Claim model results](docs/images/claim_model.png)

| Model | ROC AUC | Accuracy | F1 |
|---|---|---|---|
| Always predict "approved" | 0.500 | 74.1% | 0.851 |
| **Logistic regression (used)** | **0.817** | **81.3%** | **0.881** |
| Random forest | 0.800 | 79.2% | 0.868 |

Trained on 1,125 claims and tested on 375 others. Approval outcomes are generated from a known rule plus chance, so these scores show that the model recovers that rule. They do not estimate accuracy on real claims. At the standard 50% cut-off it caught 46 of 97 denied claims, so the app uses a tuned one.

### Unusual bills

![Flagged bills](docs/images/billing_anomalies.png)

The generator made 26 of 1,500 bills about ten times too large, like a slipped decimal point. The Isolation Forest flags 45 bills for review. Looking only at size, it caught 18 of the 26. Comparing each bill with its linked claim, it caught all 26. These mistakes were planted, so real ones would be harder to find.

### Metabase and Django screenshots

<!-- metabase:start -->
Captured from the running containers on 2026-12-24 by `metabase/capture.py`.

**Metabase dashboard**

![Metabase dashboard](docs/images/metabase_dashboard.png)

**Metabase question: Billed and collected by month**

![Metabase question: Billed and collected by month](docs/images/metabase_monthly_revenue.png)

**Metabase question: Approval rate with and without pre-authorisation**

![Metabase question: Approval rate with and without pre-authorisation](docs/images/metabase_approval_by_preauth.png)

**Metabase question: Actual approval rate by predicted probability**

![Metabase question: Actual approval rate by predicted probability](docs/images/metabase_prediction_bands.png)

**Django admin: insurance claims**

![Django admin: insurance claims](docs/images/django_admin_claims.png)

**REST API: approval rate by insurer**

![REST API: approval rate by insurer](docs/images/django_api_analytics.png)

**Interactive API documentation**

![Interactive API documentation](docs/images/api_docs.png)
<!-- metabase:end -->

## Architecture

```mermaid
flowchart LR
    A[Django admin and REST API] --> B[(PostgreSQL)]
    A -- outbox and relay --> C[Kafka topic rcm-topic]
    C --> D[Spark Structured Streaming + MLlib]
    D -- claim predictions --> B
    E[scikit-learn: run_ml] <--> B
    B --> F[Metabase dashboard]
```

| Folder | Contents |
|---|---|
| `rcm_project/` | Settings and URLs |
| `medical_records/` | Models, API, admin, synthetic data, `seed_data` and `run_ml` commands |
| `access/` | Roles, audit log, safe retries, login limits, health checks |
| `kafka_streaming/` | Outbox events, the relay that sends them to Kafka, `publish_events` command |
| `spark_jobs/` | MLlib training and the streaming scorer |
| `clinical_ai/` | Encoder, note reader, search, scan reader, pipeline, treatment study, feed monitor, evaluation and API |
| `docs/demo/` | The browser app; also served by Django at `/demo/` |
| `ml/` | Claim approval model and bill anomaly detection |
| `analytics/queries/` | SQL shared by the API, Metabase and the report script |
| `analytics/cycle/` | SQL behind the live Overview and Follow a bill screens |
| `metabase/` | Dashboard provisioning and screenshot capture |
| `data/` | All the synthetic records as CSV files, one per table |
| `docs/` | Result images, query output and `metrics.json` |

## Run it with Docker

```bash
cp .env.example .env        # then replace every change-me value
docker compose up -d --build --wait db web metabase
python metabase/provision.py
```

| Service | Address |
|---|---|
| App | http://localhost:8000/demo/ |
| Metabase | http://localhost:3000 |
| Django admin | http://localhost:8000/admin/ |
| REST API | http://localhost:8000/api/ |
| Try the API in the browser | http://localhost:8000/api/docs/ |

Sign in with the values from your `.env`. The database is migrated, seeded and scored on first start.

Take the screenshots:

```bash
pip install playwright && playwright install chromium
python metabase/capture.py
```

### Add Kafka and Spark

```bash
KAFKA_ENABLED=true docker compose --profile streaming up -d --build
docker compose exec web python manage.py publish_events --limit 100
docker compose logs -f spark
```

Spark trains the MLlib model on `insurance_claims.csv`, then scores each claim event and stores it with `source = 'spark'`. With `KAFKA_ENABLED=true`, saving a patient, appointment, bill or claim also saves an event for the relay to send. Events leave out names and contact details.

Try to break it: `COMPOSE_PROFILES=streaming bash scripts/crash_test.sh`

## Deploy on Render

[`render.yaml`](render.yaml) describes a free web service and a free PostgreSQL database. In Render, choose **New > Blueprint**, pick this repository, type a strong `DJANGO_SUPERUSER_PASSWORD` when asked, and apply.

- It hosts the Django app, the API and the interactive demo. Kafka, Spark and Metabase need more memory than the free plan has, so they run with Docker Compose.
- A free site sleeps after 15 idle minutes, and the next visitor waits while it starts again.
- A free database expires 30 days after it is created.
- `scripts/check_render.sh` runs in CI and starts the container with the free plan's limits (512 MB, 0.1 CPU).

## Run it without Docker

Uses SQLite and needs Python 3.10 or newer.

```bash
python start.py
```

It creates a virtual environment, installs the packages, builds and fills the database, asks you to choose an admin login, and starts the server.

`python export_insurance_data.py` exports the claims in your database as Spark training data.

## API

Every endpoint needs a login. Get a token, then send it as `Authorization: Bearer <access>`:

```bash
curl -X POST http://localhost:8000/api/token/ -d "username=admin" -d "password=<your password>"
```

- Records: `/api/patients/`, `appointments/`, `medical-history/`, `claims/`, `providers/`, `billing/`, `medications/`, `tests/`, `payments/`
- Emergency access: POST `{"reason": "..."}` to `/api/patients/<id>/emergency-access/`
- Predictions (read only): `/api/claim-predictions/`
- Revenue cycle: `/api/cycle/` and `/api/cycle/bills/<id>/`
- AI: POST `{"question": "..."}` to `/api/ai/search/`, or `{"note": "..."}` to `/api/ai/normalize/`
- Audit log (auditors): `/api/audit/`
- Health: `/healthz` (running) and `/readyz` (database reachable)
- Reports: `/api/analytics/` lists the queries; `/api/analytics/monthly_revenue/` runs one

## Tests

```bash
pip install -r requirements-dev.txt
python manage.py test
python -m pytest tests    # includes a check that the browser and Python engines agree
```

GitHub Actions runs these on each push to `main`. It also tests `start.py` on Windows and Linux, starts the containers, commits the screenshots, and checks that Spark scores events from Kafka.

## Limits

- This is a learning project with synthetic data. It has not been reviewed for real patient records.
- One relay keeps each patient's events in order. Several relays are safe but could reorder them.
- The Django admin site uses Django's own permissions, not the roles above, so give admin access only to administrators.
- Metabase connects with the application's database user. Use a read-only user in production.

## Author

Sanjana Reddy
