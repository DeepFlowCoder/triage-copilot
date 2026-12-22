"""Fine-tune a small multilingual encoder on CPU under a wall-clock cap (question `ajuste`).

The captain allowed one fine-tune on CPU with a 3-hour cap. The run fits on the train split only,
scores the tuning and confirm folds of the keep-or-revert loop, and saves class probabilities for
every set the cascade is judged on. The test split is never read here. Training stops when the cap
is reached, with the learning rate already decayed to zero by a schedule sized from the measured
speed of the first steps, so the cap never cuts a run mid-schedule.
"""

from __future__ import annotations

import json
import random
import time
from pathlib import Path

import numpy as np

from triage_copilot.evals.config import ROOT

OUT = ROOT / ".run" / "encoder"
BASE = "intfloat/multilingual-e5-small"
MAX_TOKENS = 192
BATCH = 32
LR = 6e-5
WARMUP_STEPS = 30
SPEED_PROBE_STEPS = 12
# Time kept for scoring the folds and the committed sets after training stops.
SCORING_MINUTES = 20


def plan_steps(seconds_per_step: float, budget_s: float, steps_per_epoch: int, epochs: int) -> int:
    """Steps that fit in `budget_s` at the measured speed, never more than `epochs` epochs."""
    return max(1, min(epochs * steps_per_epoch, int(budget_s / seconds_per_step)))


def _encode(tok, texts: list[str]):
    return tok(texts, padding=True, truncation=True, max_length=MAX_TOKENS, return_tensors="pt")


def predict_proba(model, tok, texts: list[str], batch: int = 64) -> np.ndarray:
    import torch

    model.eval()
    order = sorted(range(len(texts)), key=lambda i: len(texts[i]))
    out = np.zeros((len(texts), model.config.num_labels), dtype=np.float32)
    with torch.no_grad():
        for start in range(0, len(order), batch):
            idx = order[start : start + batch]
            logits = model(**_encode(tok, [f"query: {texts[i]}" for i in idx])).logits
            out[idx] = torch.softmax(logits, dim=-1).numpy()
    return out


def train(
    train_records: list[dict],
    classes: list[str],
    hours: float,
    epochs: int = 2,
    seed: int = 20260822,
    out: Path = OUT,
):
    """Returns the fitted model and tokenizer. Passages carry E5's `query:` role prefix."""
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    torch.manual_seed(seed)
    rng = random.Random(seed)
    tok = AutoTokenizer.from_pretrained(BASE)
    model = AutoModelForSequenceClassification.from_pretrained(BASE, num_labels=len(classes))
    index = {c: i for i, c in enumerate(classes)}
    texts = [f"query: {r['narrative']}" for r in train_records]
    labels = [index[r["label"]] for r in train_records]
    per_epoch = len(texts) // BATCH
    deadline = time.monotonic() + hours * 3600 - SCORING_MINUTES * 60
    opt = torch.optim.AdamW(model.parameters(), lr=LR, weight_decay=0.01)
    total, step, started = per_epoch * epochs, 0, time.monotonic()
    model.train()
    order: list[int] = []
    while step < total and time.monotonic() < deadline:
        if not order:
            order = list(range(len(texts)))
            rng.shuffle(order)
        idx, order = order[:BATCH], order[BATCH:]
        batch = _encode(tok, [texts[i] for i in idx])
        loss = torch.nn.functional.cross_entropy(
            model(**batch).logits, torch.tensor([labels[i] for i in idx])
        )
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        if step == SPEED_PROBE_STEPS:
            per_step = (time.monotonic() - started) / SPEED_PROBE_STEPS
            total = plan_steps(
                per_step, deadline - time.monotonic() + step * per_step, per_epoch, epochs
            )
            print(
                f"{per_step:.1f}s per step; training {total} steps ({total / per_epoch:.2f} epochs)"
            )
        scale = min(1.0, (step + 1) / WARMUP_STEPS) * max(0.0, 1 - step / total)
        for group in opt.param_groups:
            group["lr"] = LR * scale
        opt.step()
        opt.zero_grad()
        step += 1
        if step % 50 == 0:
            print(f"step {step}/{total} loss {loss.item():.3f}", flush=True)
    out.mkdir(parents=True, exist_ok=True)
    model.save_pretrained(out / "model")
    tok.save_pretrained(out / "model")
    (out / "train.json").write_text(
        json.dumps({"steps": step, "planned": total, "epochs": step / per_epoch, "base": BASE}),
        encoding="utf-8",
    )
    return model, tok
