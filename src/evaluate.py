"""Evaluator container: waits for the API, scores the held-out 20%, writes metrics.

Rebuilds the SAME split as the trainer (first 80% train / last 20% eval, original
order) and sends every held-out ticket to the live API, so we measure the real
served system end to end -- not just the model in isolation.

Headline metric is macro-F1 (Part 6.5): it weights every class equally, so a
model that ignores the rare queues is punished. Accuracy and the majority-class
baseline are reported alongside for honest comparison.
"""

import json
import os
import sys
import time

import requests
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
)

# evaluate.py lives in src/, common.py sits beside it
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import find_csv, load_dataset, majority_baseline, split  # noqa: E402

API = os.environ.get("API_URL", "http://localhost:8000").rstrip("/")
DATA_DIR = os.environ.get("DATA_DIR", "data")
MODEL_DIR = os.environ.get("MODEL_DIR", "models")
TARGET = os.environ.get("TARGET", "queue")


def wait_for_api(timeout=180):
    """Retry loop -- an acceptable alternative to compose healthcheck (Part 6.3).

    Under Docker the evaluator also has depends_on: service_healthy, so this is
    belt-and-braces; running locally it is what makes the evaluator robust.
    """
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            r = requests.get(f"{API}/health", timeout=3)
            if r.status_code == 200 and r.json().get("model_loaded"):
                print("[eval] API healthy", flush=True)
                return True
        except Exception:
            pass
        time.sleep(2)
    return False


def main():
    if not wait_for_api():
        raise SystemExit("[eval] API never became healthy")

    rows, cols, target = load_dataset(find_csv(DATA_DIR))
    field = TARGET if cols.get(TARGET) else target
    _, eval_rows = split(rows)
    print(f"[eval] scoring {len(eval_rows)} held-out rows on '{field}'", flush=True)

    y_true, y_pred = [], []
    errors = 0
    for i, r in enumerate(eval_rows):
        try:
            resp = requests.post(f"{API}/predict", json={"text": r["text"]}, timeout=15)
            pred = resp.json().get(field)
        except Exception:
            pred = None
        if pred is None:
            errors += 1
            pred = "__error__"
        y_true.append(r[field])
        y_pred.append(pred)
        if (i + 1) % 500 == 0:
            print(f"[eval] {i + 1}/{len(eval_rows)}", flush=True)

    base, base_label, _ = majority_baseline(eval_rows, field)
    report = classification_report(y_true, y_pred, output_dict=True, zero_division=0)
    per_class = {
        k: {
            "precision": round(v["precision"], 4),
            "recall": round(v["recall"], 4),
            "f1": round(v["f1-score"], 4),
            "support": int(v["support"]),
        }
        for k, v in report.items()
        if isinstance(v, dict) and k not in ("macro avg", "weighted avg", "accuracy")
    }

    labels = sorted(set(y_true) | set(y_pred))
    cm = confusion_matrix(y_true, y_pred, labels=labels).tolist()

    metrics = {
        "target": field,
        "n_eval_rows": len(eval_rows),
        "prediction_errors": errors,
        "baseline_majority_class": round(base, 4),
        "baseline_majority_label": base_label,
        "accuracy": round(accuracy_score(y_true, y_pred), 4),
        "macro_f1": round(f1_score(y_true, y_pred, average="macro", zero_division=0), 4),
        "per_class": per_class,
        "confusion_matrix": {"labels": labels, "matrix": cm},
    }

    os.makedirs(MODEL_DIR, exist_ok=True)
    out_path = os.path.join(MODEL_DIR, "metrics.json")
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(metrics, fh, indent=2)

    # Console summary
    print("\n===== METRICS =====", flush=True)
    print(f"target                 : {field}")
    print(f"n_eval_rows            : {metrics['n_eval_rows']}")
    print(f"baseline (majority {base_label!r}) : {metrics['baseline_majority_class']}")
    print(f"accuracy               : {metrics['accuracy']}")
    print(f"macro_f1  (HEADLINE)   : {metrics['macro_f1']}")
    print(f"prediction_errors      : {errors}")
    print(f"[eval] wrote {out_path}", flush=True)


if __name__ == "__main__":
    main()
