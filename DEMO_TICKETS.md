# DEMO CHEAT-SHEET — Ticket Triage (keep this open during judging)

Open **http://localhost:8000/docs** → click **POST /predict** → **Try it out** →
paste each `text` below → **Execute**. Outputs are the REAL model responses
(verified live), so you know what to expect.

> Say up front: *"This is our containerized triage service. I'll paste real
> support tickets and it decides the queue and priority automatically — no LLM,
> a model we trained ourselves, answering in milliseconds."*

---

## The 5 tickets to show (copy the text inside the quotes)

### 1. Billing — the confident hit (lead with this) ⭐
```json
{ "text": "My invoice shows the wrong amount, please correct the billing." }
```
**Expect:** `Billing and Payments`, priority `medium`, **confidence 0.99**
*Say:* "Almost 99% confident — the word 'invoice' is a strong billing signal."

### 2. Billing / refund — high priority
```json
{ "text": "You charged my credit card twice and I need a refund for the duplicate payment." }
```
**Expect:** `Billing and Payments`, priority `high`, confidence 0.73
*Say:* "Same queue, but now flagged HIGH priority — a payment error is urgent."

### 3. Returns and Exchanges — a different queue
```json
{ "text": "I want to return this defective item and get a refund or exchange." }
```
**Expect:** `Returns and Exchanges`, priority `medium`, confidence 0.71
*Say:* "Different department — it separates a return from a billing dispute."

### 4. Human Resources — shows range
```json
{ "text": "Who do I contact about my payslip and annual leave request as an employee?" }
```
**Expect:** `Human Resources`, priority `medium`, confidence 0.52
*Say:* "It even routes internal HR tickets, not just customer ones."

### 5. IT Support — technical routing
```json
{ "text": "My work laptop cannot connect to the company VPN or network drives." }
```
**Expect:** `IT Support`, priority `medium`, confidence 0.36
*Say:* "Routes to IT. Notice confidence is lower here — the technical queues share
a lot of vocabulary."

---

## 6. The closer — honesty about uncertainty
```json
{ "text": "hello" }
```
**Expect:** low **confidence 0.34** and an extra field **`"review": true`**
*Say:* "Given nonsense input it stays low-confidence and flags the ticket for a
human instead of guessing. A wrong confident answer is worse than admitting doubt."

---

## Then show the two other endpoints

**GET /health** → Execute → `{"status":"ok","model_loaded":true,"storage":"on"}`
*Say:* "Health check — this is what makes the containers start in the right order."

**GET /tickets** → Execute → shows stored tickets + a count in the thousands
*Say:* "Every ticket is saved to our Postgres database — here's the live triage
log. Over 3,000 tickets already stored from our evaluation run."

---

## If a judge asks "how good is it, really?"
- **Macro-F1 0.638 vs a 0.288 baseline** — more than double, on 3,268 held-out
  tickets it never trained on.
- Strong on distinctive queues (Billing 0.80, Service Outages 0.77), weaker where
  queues overlap (IT/Product/Technical Support) because those queues share vocabulary.

## If a judge asks "is this reproducible?"
- *"Run `docker compose down -v` then `docker compose up` — you get the identical
  numbers. Fixed random seed, fixed data split."*

## Backup if the browser/Swagger misbehaves (PowerShell)
```powershell
Invoke-RestMethod -Uri http://localhost:8000/predict -Method Post -ContentType "application/json" -Body '{"text":"My invoice shows the wrong amount"}'
```
