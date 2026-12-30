"""Shared data loading, column detection and the mandatory 80/20 split.

Deliberately uses Python's built-in ``csv`` module instead of pandas: we only
need two or three columns, and pandas would add ~100 MB to the image.
"""

import csv
import os
import sys

SEED = 42

# Column-name candidates, in priority order. Public datasets rename columns
# between versions, so we detect them and print the names at startup.
TEXT_CANDIDATES = [
    "subject", "body", "text", "ticket description", "ticket_description",
    "description", "ticket_text", "message", "content",
]
QUEUE_CANDIDATES = [
    "queue", "ticket type", "ticket_type", "type", "category", "department",
]
PRIORITY_CANDIDATES = ["priority", "ticket priority", "ticket_priority", "urgency"]
LANGUAGE_CANDIDATES = ["language", "lang"]

# Some ticket bodies are enormous; the csv module refuses them by default.
csv.field_size_limit(min(sys.maxsize, 2**31 - 1))


def env(name, default=None):
    value = os.environ.get(name, "").strip()
    return value if value else default


def find_csv(data_dir):
    """Return the single CSV under data_dir, so the team never edits a path."""
    override = env("CSV_PATH")
    if override:
        return override
    candidates = sorted(
        os.path.join(data_dir, f)
        for f in os.listdir(data_dir)
        if f.lower().endswith(".csv")
    )
    if not candidates:
        raise SystemExit(
            f"No CSV found in {data_dir}. Put the Kaggle file in ./data/ "
            f"(it is mounted, never baked into the image)."
        )
    if len(candidates) > 1:
        print(f"[data] {len(candidates)} CSVs found, using {candidates[0]}", flush=True)
    return candidates[0]


def _match(headers, candidates):
    lowered = {h.strip().lower(): h for h in headers}
    for cand in candidates:
        if cand in lowered:
            return lowered[cand]
    return None


def detect_columns(headers):
    """Pick text / queue / priority / language columns from the real header row."""
    text_cols = []
    forced_text = env("TEXT_COLUMNS")
    if forced_text:
        text_cols = [c.strip() for c in forced_text.split(",") if c.strip() in headers]
    else:
        lowered = {h.strip().lower(): h for h in headers}
        # subject + body concatenated beats either alone on this dataset.
        for cand in ("subject", "body"):
            if cand in lowered:
                text_cols.append(lowered[cand])
        if not text_cols:
            hit = _match(headers, TEXT_CANDIDATES)
            if hit:
                text_cols = [hit]

    cols = {
        "text": text_cols,
        "queue": env("QUEUE_COLUMN") or _match(headers, QUEUE_CANDIDATES),
        "priority": env("PRIORITY_COLUMN") or _match(headers, PRIORITY_CANDIDATES),
        "language": env("LANGUAGE_COLUMN") or _match(headers, LANGUAGE_CANDIDATES),
    }
    if not cols["text"]:
        raise SystemExit(f"Could not find a text column in: {headers}")
    if not cols["queue"] and not cols["priority"]:
        raise SystemExit(f"Could not find a label column in: {headers}")
    return cols


def load_dataset(csv_path):
    """Load rows in ORIGINAL FILE ORDER. Order is what the split rule depends on.

    Rows with empty text or an empty target label are dropped before splitting.
    This is deterministic and order-preserving, so every team that drops the
    same junk rows lands on the same split.
    """
    language_filter = (env("FILTER_LANGUAGE", "en") or "").lower()

    with open(csv_path, "r", encoding="utf-8", errors="replace", newline="") as fh:
        reader = csv.DictReader(fh)
        headers = reader.fieldnames or []
        cols = detect_columns(headers)
        target = env("TARGET", "queue")
        if not cols.get(target):
            target = "queue" if cols.get("queue") else "priority"

        rows, dropped, filtered = [], 0, 0
        for raw in reader:
            if cols["language"] and language_filter and language_filter != "all":
                lang = (raw.get(cols["language"]) or "").strip().lower()
                if lang and lang != language_filter:
                    filtered += 1
                    continue
            text = " ".join(
                (raw.get(c) or "").strip() for c in cols["text"]
            ).strip()
            queue = (raw.get(cols["queue"]) or "").strip() if cols["queue"] else ""
            priority = (raw.get(cols["priority"]) or "").strip() if cols["priority"] else ""
            if not text or not (queue if target == "queue" else priority):
                dropped += 1
                continue
            rows.append({"text": text, "queue": queue, "priority": priority})

    print(
        f"[data] file={os.path.basename(csv_path)} headers={headers}\n"
        f"[data] text={cols['text']} queue={cols['queue']} "
        f"priority={cols['priority']} language={cols['language']}\n"
        f"[data] kept={len(rows)} dropped_blank={dropped} "
        f"filtered_by_language={filtered} (filter={language_filter})",
        flush=True,
    )
    return rows, cols, target


def split(rows):
    """PART 5, MANDATORY: first 80% of rows train, last 20% held out.

    No shuffling. The order is the file's order, so the split is identical for
    every team and the trainer can never see an evaluation row.
    """
    cut = int(len(rows) * 0.8)
    return rows[:cut], rows[cut:]


def majority_baseline(rows, field):
    """Share of the single most common class - the number any model must beat."""
    counts = {}
    for r in rows:
        counts[r[field]] = counts.get(r[field], 0) + 1
    if not counts:
        return 0.0, None, {}
    top_label, top_n = max(counts.items(), key=lambda kv: kv[1])
    return top_n / len(rows), top_label, counts
