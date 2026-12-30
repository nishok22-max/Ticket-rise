"""Trainer: reads ./data (mounted), trains, writes /models/model.joblib, exits.

Runs once and exits cleanly. Serving is a separate container on a separate
schedule - that separation is the point of the exercise (Part 6.4).
"""

import json
import os
import random
import time

import joblib
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline

from common import SEED, env, find_csv, load_dataset, majority_baseline, split

MODEL_DIR = env("MODEL_DIR", "/models")
MODEL_PATH = os.path.join(MODEL_DIR, "model.joblib")
DATA_DIR = env("DATA_DIR", "/data")

random.seed(SEED)
np.random.seed(SEED)


def build_pipeline():
    """TF-IDF + logistic regression. Boring on purpose (Part 6.1).

    class_weight="balanced" is the one non-default choice: ticket categories are
    lopsided, and macro-F1 punishes a model that ignores the rare classes.
    """
    return Pipeline([
        ("tfidf", TfidfVectorizer(
            lowercase=True,
            sublinear_tf=True,
            ngram_range=(1, 2),
            min_df=2,
            max_features=200_000,
            strip_accents="unicode",
        )),
        ("clf", LogisticRegression(
            max_iter=1000,
            C=4.0,
            class_weight="balanced",
            random_state=SEED,
        )),
    ])


def train_target(train_rows, field):
    texts = [r["text"] for r in train_rows]
    labels = [r[field] for r in train_rows]
    if len(set(labels)) < 2:
        print(f"[train] skipping '{field}': fewer than 2 classes", flush=True)
        return None
    started = time.time()
    pipe = build_pipeline()
    pipe.fit(texts, labels)
    print(
        f"[train] {field}: {len(texts)} rows, {len(set(labels))} classes, "
        f"{time.time() - started:.1f}s",
        flush=True,
    )
    return pipe


def main():
    os.makedirs(MODEL_DIR, exist_ok=True)

    # Stretch goal: a second `docker compose up` does not retrain.
    # Set RETRAIN=1 to force it.
    if os.path.exists(MODEL_PATH) and env("RETRAIN", "0") != "1":
        print(f"[train] {MODEL_PATH} already exists, skipping retrain "
              f"(set RETRAIN=1 to force)", flush=True)
        return

    rows, cols, target = load_dataset(find_csv(DATA_DIR))
    train_rows, eval_rows = split(rows)
    print(f"[train] split: {len(train_rows)} train / {len(eval_rows)} held out "
          f"(trainer never touches the held-out rows)", flush=True)
    if not train_rows:
        raise SystemExit("[train] no usable training rows")

    bundle = {
        "queue_model": train_target(train_rows, "queue") if cols["queue"] else None,
        "priority_model": train_target(train_rows, "priority") if cols["priority"] else None,
        "target": target,
        "columns": {k: v for k, v in cols.items()},
        "n_train": len(train_rows),
        "n_eval": len(eval_rows),
        "seed": SEED,
        "trained_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    for field in ("queue", "priority"):
        if bundle[f"{field}_model"] is not None:
            base, label, counts = majority_baseline(train_rows, field)
            bundle[f"{field}_baseline_train"] = base
            bundle[f"{field}_majority_label"] = label
            bundle[f"{field}_train_distribution"] = counts

    # Write then rename: the API never sees a half-written file.
    tmp = MODEL_PATH + ".tmp"
    joblib.dump(bundle, tmp, compress=3)
    os.replace(tmp, MODEL_PATH)
    size_mb = os.path.getsize(MODEL_PATH) / 1e6

    with open(os.path.join(MODEL_DIR, "train_summary.json"), "w") as fh:
        json.dump({k: v for k, v in bundle.items() if not k.endswith("_model")},
                  fh, indent=2)

    print(f"[train] wrote {MODEL_PATH} ({size_mb:.1f} MB). Trainer exiting.", flush=True)


if __name__ == "__main__":
    main()
