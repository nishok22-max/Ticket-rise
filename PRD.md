# PRD — Containerized Ticket Triage Service

Sections 4 and 5 define the shared service contracts.

- **Event:** IT happens @ RAALE hackathon · 10:00–13:00 (2h30 build + 30 min report)
- **Team:** 3 people, 3 laptops, Docker on one laptop
- **Freeze:** 12:25 hard. Report 12:25–13:00.

---

## 1. Problem & goal

A support team hand-sorts thousands of tickets a day, deciding two things per
ticket: **which queue** (Billing / Technical / Account access…) and **how urgent**
(priority). It is slow and does not scale.

**Goal:** a running service that reads a ticket and answers *"this queue, this
priority, this confidence"* automatically — packaged so another team starts it
with **one command** on their own machine, plus **honest evidence** of how good
it is.

**Two ways to fail (avoid both):**
- A model with no service = a science project (useless — nobody can call it).
- A service with no evaluation = a liability (nobody checked if it's any good).

We are marked on **both halves.**

---

## 2. Non-negotiable constraints

| # | Constraint | Why |
|---|---|---|
| C1 | **No LLM anywhere in the service.** No API key, no model download, nothing multi-GB. | Handout Part 1. Breaking this fails the exercise. |
| C2 | **Train our own model from the CSV**, in-session, on CPU. | TF-IDF + Logistic Regression. Trains in seconds. |
| C3 | **CSV mounted from `./data`**, never copied/baked into an image. | Requirement 2 + Part 6.4. |
| C4 | **Model passes trainer → api via a shared volume**, not via the image. | Requirement 3 + Part 6.4. The central design idea. |
| C5 | **80/20 split in original file order, no shuffle.** Trainer never sees the last 20%. | Part 5. Leakage = **zero** on the whole eval component, no partial credit. |
| C6 | **Fixed seeds** everywhere that samples. Two `up` runs → identical metrics. | Part 6.6 + Requirement 10. |
| C7 | **Pinned image tags** (no `latest`), **non-root** containers. | Requirements 8 & 9. |
| C8 | **One command** — `docker compose up` — trains, serves, evaluates, zero manual steps. | Requirement 1. |

---

## 3. Architecture — 3 containers, one compose file

```
        +--------------------------+
        |  shared volume: /models  |
        +----+----------------^----+
   writes |                   | reads
   +------v-----------+  +-----+------------+
./data -> (1) trainer |  |  (2) api         | <- POST /predict
(mounted) runs once,  |  |  long-running    | -> {queue, priority, confidence}
          then exits  |  |  HTTP service    |
   +------------------+  +-----^------------+
                              | waits until healthy
                        +-----+------------+
                        | (3) evaluator    | -> metrics.json
                        | runs once        |
                        +------------------+
```

1. **trainer** — reads training rows from `./data`, trains, writes
   `/models/model.joblib`, **exits cleanly**.
2. **api** — loads that model, **stays running**. Serves `POST /predict` +
   `GET /health`.
3. **evaluator** — waits until `api` is **healthy**, sends every held-out ticket,
   compares to truth, writes `metrics.json`, exits.

Why three? Training and serving run on different schedules (retrain weekly, serve
continuously). Separation = replace the model without touching the service.

---

## 4. Interface contract (API) — FROZEN. Everyone codes to this.

```
POST /predict
Content-Type: application/json
{"text": "I was charged twice for my subscription this month"}
```
```json
{
  "queue": "Billing and Payments",
  "priority": "high",
  "confidence": 0.87
}
```
```
GET /health
```
```json
{"status": "ok", "model_loaded": true}
```

**Rules:**
- `/health` returns **not ok** (`model_loaded: false`) while the model is still
  loading; flips to ok only when the model is genuinely in memory and ready.
- `confidence` is the model's probability for the chosen class (`predict_proba`
  max). If we ever use a linear SVM, note it has no native probability — use
  `decision_function` or a calibration wrapper, and say so in the report.
- **Hostile input must not crash the service** (see §7).

---

## 5. Data contract & the model

### 5.1 Columns (confirm against the REAL downloaded CSV — names change per version)
Record these from the actual file:

| Role | Column name (fill in) |
|---|---|
| Ticket text | `______` (likely `subject` + `body` concatenated) |
| Queue label | `______` (likely `queue` or `type`) |
| Priority label | `______` (likely `priority`) |
| Language | `______` (likely `language`) |

### 5.2 Target
Predict **queue + priority** (two small models, one pipeline each). Priority is
**droppable** — get queue passing first; keep priority only if it's solid.
Predict one well over two badly (Part 12).

### 5.3 Language
**Filter to English (`language == en`).** Report reasoning: TF-IDF treats each
language's vocabulary as a disjoint feature set, so a multilingual corpus splits
the same signal across many tokens and depresses macro-F1. Cost accepted:
English-only coverage. (State this as a Part 9.5 decision.)

### 5.4 Model
**TF-IDF (`TfidfVectorizer`) + `LogisticRegression`.** Boring on purpose
(Part 6.1). `class_weight="balanced"` because classes are lopsided. Save with
`joblib` (one line to save, one to load). Model file = a few MB of word weights;
the api loads it and scores each ticket.

### 5.5 Split (MANDATORY — C5)
```
rows in original file order
first 80%  -> training
last  20%  -> held-out evaluation   (trainer NEVER touches these)
```
Subsample (if needed for speed) **inside the training split only.**

---

## 6. Metrics — what the evaluator writes

`metrics.json`, shape:
```json
{
  "n_eval_rows": 4000,
  "baseline_majority_class": 0.41,
  "accuracy": 0.78,
  "macro_f1": 0.63,
  "per_class": { "Billing": {"precision": 0.81, "recall": 0.76, "f1": 0.78} }
}
```
- **Headline metric = macro-F1** (scores every class equally; punishes ignoring
  rare classes). Report accuracy too.
- **baseline_majority_class** = share of the most common class. Any model that
  doesn't clearly beat this has learned nothing.
- Stretch: confusion matrix in the output.

---

## 7. Hostile input (must survive — Part 6.7)
Throw these at `/predict`; a clean error message passes, a stack trace / dead
container fails:
- empty string
- 50,000 characters of text
- malformed JSON
- wrong field name
- text in an untrained language

---

## 8. Acceptance criteria (Part 7.1 — this is the PASS)

| # | Requirement | Owner |
|---|---|---|
| 1 | `docker compose up` on a clean machine trains, serves, evaluates — zero manual steps | A |
| 2 | CSV **mounted** from `./data`, never copied into an image | A |
| 3 | Model file reaches the API **via a volume**, not by rebuilding an image | A/B |
| 4 | `GET /health` reports unhealthy until model is genuinely loaded | B |
| 5 | Evaluator does not start until the API is healthy | A/C |
| 6 | `POST /predict` follows the §4 contract | B |
| 7 | `metrics.json` has accuracy, macro-F1, per-class, majority baseline | C |
| 8 | All base images pinned to a version — no `latest` | A |
| 9 | Containers run as a non-root user | A |
| 10 | Two clean runs produce identical metrics | B/A |

### Stretch (Part 7.2 — this is how you WIN)
- API image < 400 MB · p95 predict latency < 100 ms (measured, method stated)
- Low-confidence predictions flagged for human review, not guessed
- Survives every hostile input
- Confusion matrix in evaluator output
- Second `docker compose up` skips retraining if model already exists
- Multi-stage build (build tools never ship in runtime image)

---

## 9. File layout (shared repo)
```
Ticket-Triage-System/
├─ data/                  # CSV here, .gitignored, mounted (NOT committed)
├─ models/                # shared volume target (model.joblib) — gitignored
├─ src/
│  ├─ common.py           # data load, column detect, 80/20 split (shared)
│  ├─ train.py            # trainer container entrypoint
│  ├─ serve.py            # api container (FastAPI + uvicorn)
│  └─ evaluate.py         # evaluator container entrypoint
├─ Dockerfile            # one image, shared by all three services
├─ docker-compose.yml    # the one command
├─ requirements.txt      # pinned libs
├─ .gitignore            # data/, models/, .venv/, __pycache__
└─ PRD.md                # this file
```

---

## 10. Report (Part 9 — 30 marks). Sections in this order:
1. **9.1 What we built** — 5 sentences + architecture; honest about what works.
2. **9.2 The data** — exact columns found, which used, row counts, split,
   language filter, class distribution.
3. **9.3 Methods** — one line each: Model / Text representation / How model
   reaches API / How evaluator knows API is ready — Chosen vs Rejected + reason.
4. **9.4 Results** — macro-F1 + accuracy vs baseline, per-class table, **and
   WHY the weak classes are weak** (this paragraph outscores the numbers).
5. **9.5 How we worked** — ownership, planned vs actual per checkpoint; two
   decisions (Decision / Options / Chosen because / Cost accepted / Would revisit
   if) + one dead end.
6. **9.6 Limitations & next steps** — specific ("no drift detection", not "add
   monitoring").
7. **9.7 How to run it** — exact commands; a judge runs it from this section alone.

---

## 11. Marking (Part 11) — where the 100 marks live
| Area | Marks |
|---|---|
| `docker compose up` clean, first time, no manual steps | 15 |
| 3-service architecture, model via volume | 10 |
| Healthcheck + startup ordering | 8 |
| Container hygiene (pinned, non-root, no data in image, sane size) | 7 |
| API correctness + input handling | 10 |
| Evaluator correctness + valid metrics | 10 |
| Model quality vs baseline (macro-F1) | 10 |
| Reproducibility (our re-run matches your numbers) | 5 |
| Report: methods & decisions | 12 |
| Report: results interpretation | 8 |
| Report: process & honesty | 5 |

**Engineering + report = 90. Model = 10.** Build the pipe first.
