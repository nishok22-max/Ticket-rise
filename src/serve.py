"""API container: loads the model from the shared volume, serves predictions.

Starts up, loads /models/model.joblib, then stays running. Two endpoints:
  GET  /health   -> reports not-ok until the model is genuinely in memory
  POST /predict  -> {queue, priority, confidence}

Designed to survive hostile input (Part 6.7): empty strings, 50k-char bodies,
malformed JSON and wrong field names all get a clean response, never a crash.
Runs identically under `uvicorn src.serve:app` (no Docker) and inside the
container -- the code does not know or care which.
"""

import os
import threading

import joblib
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

import db

MODEL_PATH = os.path.join(os.environ.get("MODEL_DIR", "models"), "model.joblib")
MAX_CHARS = 20_000            # cap huge bodies before they hit the vectorizer
LOW_CONF = float(os.environ.get("LOW_CONF", "0.35"))

app = FastAPI(title="Ticket Triage")

# Model is loaded in a background thread so /health can honestly report
# "loading" during the seconds the load takes (Part 6.3: started != ready).
_state = {"bundle": None, "error": None}


def _load_model():
    try:
        _state["bundle"] = joblib.load(MODEL_PATH)
    except Exception as exc:  # noqa: BLE001 - report, never crash the server
        _state["error"] = str(exc)


@app.on_event("startup")
def startup():
    if os.path.exists(MODEL_PATH):
        threading.Thread(target=_load_model, daemon=True).start()
    # Optional ticket storage. Runs in a thread so a slow/absent DB never
    # delays model loading or blocks startup.
    threading.Thread(target=db.init, daemon=True).start()


@app.get("/health")
def health():
    loaded = _state["bundle"] is not None
    body = {
        "status": "ok" if loaded else "loading",
        "model_loaded": loaded,
        "storage": "on" if db.enabled() else "off",
    }
    if _state["error"]:
        body["error"] = _state["error"]
    # 200 when ready, 503 while loading -> Docker healthcheck reads the code too
    return JSONResponse(body, status_code=200 if loaded else 503)


class PredictIn(BaseModel):
    text: str = Field(
        ...,
        description="The raw support-ticket text to triage.",
        examples=["I was charged twice for my subscription this month"],
    )


def _predict_one(model, text):
    """Return (label, confidence). predict_proba gives a real confidence."""
    if model is None:
        return None, 0.0
    if hasattr(model, "predict_proba"):
        proba = model.predict_proba([text])[0]
        idx = int(proba.argmax())
        return model.classes_[idx], round(float(proba[idx]), 4)
    # linear SVM fallback: no native probability, use decision margin
    label = model.predict([text])[0]
    return label, None


# Clean error for malformed JSON / wrong field, instead of a stack trace.
# This is what keeps hostile input (Part 6.7) graceful even with a typed body.
@app.exception_handler(RequestValidationError)
async def _bad_body(request, exc):
    return JSONResponse(
        {"error": "expected a JSON object with a string field 'text'"},
        status_code=422,
    )


@app.post("/predict")
def predict(body: PredictIn):
    bundle = _state["bundle"]
    if bundle is None:
        return JSONResponse(
            {"error": "model not loaded yet"}, status_code=503
        )

    text = (body.text or "").strip()
    if not text:
        return JSONResponse({"error": "text is empty"}, status_code=422)
    text = text[:MAX_CHARS]

    queue, q_conf = _predict_one(bundle.get("queue_model"), text)
    priority, p_conf = _predict_one(bundle.get("priority_model"), text)

    confidence = q_conf if q_conf is not None else 0.0
    review = bool(confidence and confidence < LOW_CONF)
    out = {
        "queue": queue,
        "priority": priority,
        "confidence": confidence,
    }
    # Stretch (Part 7.2): flag low-confidence predictions for human review.
    if review:
        out["review"] = True
    # Side-log to Postgres if configured. Never blocks or breaks /predict.
    out["ticket_id"] = db.log_ticket(text, queue, priority, confidence, review)
    return out


@app.get("/tickets")
def tickets(limit: int = 20):
    """Recent triaged tickets from storage -- for the live demo / audit trail."""
    return {"count": db.count(), "storage": db.enabled(), "tickets": db.recent(limit)}


class ReviewIn(BaseModel):
    final_queue: str
    final_priority: str


def _model_labels(model):
    if model is None:
        return set()
    return {str(label) for label in getattr(model, "classes_", [])}


@app.patch("/tickets/{ticket_id}/review")
def review_ticket(ticket_id: int, body: ReviewIn):
    bundle = _state["bundle"]
    if bundle is None:
        return JSONResponse({"error": "model not loaded yet"}, status_code=503)

    queue_labels = _model_labels(bundle.get("queue_model"))
    priority_labels = _model_labels(bundle.get("priority_model"))
    if body.final_queue not in queue_labels:
        return JSONResponse(
            {"error": "final_queue is not a supported model label"},
            status_code=422,
        )
    if body.final_priority not in priority_labels:
        return JSONResponse(
            {"error": "final_priority is not a supported model label"},
            status_code=422,
        )

    try:
        ticket = db.review_ticket(
            ticket_id, body.final_queue, body.final_priority
        )
    except db.StorageUnavailable:
        return JSONResponse(
            {"error": "ticket storage is unavailable"}, status_code=503
        )
    if ticket is None:
        return JSONResponse({"error": "ticket not found"}, status_code=404)
    return ticket


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
