# Ticket Triage frontend

Start the existing backend from the repository root with Docker Desktop running
and the dataset at `data/tickets.csv`.

```sh
docker compose -f docker-compose.yml -f docker-build.yml up -d --build
```

In another terminal, use Node.js 24 LTS and run:

```sh
cd frontend
npm ci
npm run dev
```

Open the localhost URL printed by Vite. Use relative paths such as `/predict` in
React. Vite forwards those requests to FastAPI on port 8000 during development.
Run `npm run build` to produce the static files in `dist/`.

## Triage and review

Paste a customer message or use the sample, then select **Triage ticket**.
The review panel shows the model’s suggested queue, priority, and confidence.
Choose the final queue and priority and select **Save review**. Reopen the
ticket from **Ticket history** to see both the prediction and the saved decision.
Search and filters apply to the latest 100 stored tickets.

| Endpoint | Behavior |
| --- | --- |
| `POST /predict` | Returns the existing prediction fields plus `ticket_id`. The ID is `null` if ticket storage cannot save the prediction. |
| `GET /tickets` | Each ticket retains `queue`, `priority`, `confidence`, and `review` as model output, and adds `final_queue`, `final_priority`, and `reviewed_at`. The final-decision fields are `null` until review. |
| `PATCH /tickets/{id}/review` | Send `final_queue` and `final_priority`; the response is the updated ticket in the same shape as a history item. Labels must match the loaded model's `queue_model.classes_` and `priority_model.classes_`. Returns 404 for an unknown ID, 422 for an unsupported label, and 503 if storage is unavailable. |

With the checked-in `data/tickets.csv`, the current model supports these
queue labels: `Billing and Payments`, `Customer Service`, `General Inquiry`,
`Human Resources`, `IT Support`, `Product Support`, `Returns and Exchanges`,
`Sales and Pre-Sales`, `Service Outages and Maintenance`, and
`Technical Support`. Priority labels are `high`, `low`, and `medium`. The
currently loaded model is authoritative; send exact values from its
`queue_model.classes_` and `priority_model.classes_`.

A typical prediction response is:

```json
{
  "queue": "Technical Support",
  "priority": "high",
  "confidence": 0.81,
  "ticket_id": 42
}
```

Review a ticket with a different supported queue and priority:

```http
PATCH /tickets/42/review
Content-Type: application/json

{"final_queue": "Billing and Payments", "final_priority": "low"}
```

The response contains the original model prediction alongside the saved
decision:

```json
{
  "id": 42,
  "created_at": "2026-01-15T12:30:00+00:00",
  "text": "I was charged twice for my subscription",
  "queue": "Technical Support",
  "priority": "high",
  "confidence": 0.81,
  "review": false,
  "final_queue": "Billing and Payments",
  "final_priority": "low",
  "reviewed_at": "2026-01-15T12:35:00+00:00"
}
```

If the training data changes, use the labels available from the newly loaded
model rather than relying on this list.
