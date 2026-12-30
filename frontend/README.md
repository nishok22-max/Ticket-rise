# Ticket Triage frontend

Start the existing backend from the repository root with Docker Desktop running
and the dataset at `data/tickets.csv`.

```sh
docker compose up --build -d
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

## Ticket review handoff

The React starter renders the page title. Implement the form, prediction,
recent tickets, and review action from `src/App.jsx` on the frontend branch.
The backend changes belong in `src/serve.py` and `src/db.py` at the repository root.

| Endpoint | Planned change |
| --- | --- |
| `POST /predict` | Keep the prediction response and add `ticket_id`. Return `null` for the ID if storage is unavailable. |
| `GET /tickets` | Keep the model prediction and add `final_queue`, `final_priority`, and `reviewed_at` to each ticket. These are null until a decision is saved. |
| `PATCH /tickets/{id}/review` | Accept `final_queue` and `final_priority` and return the updated ticket. Use 404 for an unknown ID, 422 for invalid values, and 503 if storage is unavailable. |

Use sample responses while the backend is in progress. After the backend merges,
test by submitting a ticket, saving a different final decision, and refreshing
the page. The original prediction and the saved decision should both be visible.
