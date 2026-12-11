"""End-to-end run: simulate, canonicalize, score, build cases, evaluate."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from . import cases as casemod
from .cases import unit_minutes
from .config import LobConfig, load_all
from .features import add_entity_features, canonicalize, matrix
from .model import Scorer, pr_auc, rules_score, train
from .simulate import DAYS, simulate

TRAIN_DAYS = 42           # train on the first six weeks, evaluate on the rest
ALERT_RATE = 0.05             # share of events the platform alerts on
REVIEW_MINUTES_PER_DAY = 240  # investigator capacity: 4 hours of review per day


@dataclass
class RunResult:
    configs: dict[str, LobConfig]
    raw: dict[str, list[dict]]
    events: list[dict]
    test: list[dict]
    scorer: Scorer
    cases: list[casemod.Case]
    metrics: dict


def _queue_metrics(units: list[list[dict]], budget_minutes: int, total_fraud_amt: float,
                   total_fraud_events: int, rings_total: int) -> dict:
    """Metrics for working a queue in order until the review budget runs out."""
    reviewed, used = [], 0
    for u in units:
        cost = unit_minutes(u)
        if used + cost > budget_minutes:
            break
        reviewed.append(u)
        used += cost
    hit = [u for u in reviewed if any(a.get("_label_fraud") for a in u)]
    fraud_amt = sum(float(a["amount"] or 0) for u in reviewed for a in u if a.get("_label_fraud"))
    fraud_ev = sum(1 for u in reviewed for a in u if a.get("_label_fraud"))
    good_accts = {a["account_id"] for u in reviewed for a in u if not a.get("_label_fraud")}
    rings = {a["_label_ring"] for u in reviewed for a in u if a.get("_label_ring")}
    alerts_reviewed = sum(len(u) for u in reviewed)
    return {
        "units_reviewed": len(reviewed),
        "alerts_reviewed": alerts_reviewed,
        "alert_precision": round(fraud_ev / max(alerts_reviewed, 1), 3),
        "fraud_dollars_per_review_hour": round(fraud_amt / max(used / 60, 1e-9), 2),
        "minutes_used": used,
        "unit_precision": round(len(hit) / max(len(reviewed), 1), 3),
        "fraud_dollars_caught": round(fraud_amt, 2),
        "fraud_dollar_recall": round(fraud_amt / max(total_fraud_amt, 1e-9), 3),
        "fraud_event_recall": round(fraud_ev / max(total_fraud_events, 1), 3),
        "rings_touched": len(rings),
        "ring_coverage": round(len(rings) / max(rings_total, 1), 3),
        "good_accounts_touched": len(good_accts),
    }


def precision_at_k(y: np.ndarray, s: np.ndarray, k: int) -> float:
    order = np.argsort(-s, kind="stable")[:k]
    return float(y[order].mean()) if k else 0.0


def run(seed: int = 7, configs: dict[str, LobConfig] | None = None,
        max_entity_degree: int = 25) -> RunResult:
    configs = configs or load_all()
    raw = simulate(seed=seed)
    raw = {lob: rows for lob, rows in raw.items() if lob in configs}
    events = canonicalize(raw, configs)
    add_entity_features(events)
    lobs = sorted(configs)

    X = matrix(events, lobs)
    y = np.array([e.get("_label_fraud", 0) for e in events])
    t = np.array([e["t"] for e in events])
    tr, te = t < TRAIN_DAYS * 24, t >= TRAIN_DAYS * 24

    scorer = train(X[tr], y[tr], lobs, seed=seed)
    s_champ = scorer.score(X)
    s_chall = scorer.score_challenger(X)

    train_events = [e for e, m in zip(events, tr) if m]
    p97 = {}
    for lob in lobs:
        amts = sorted(float(e["amount"] or 0) for e in train_events if e["lob"] == lob)
        p97[lob] = amts[int(0.97 * (len(amts) - 1))] if amts else float("inf")
    s_rules = np.array([rules_score(e, p97) for e in events])

    for e, sc, x in zip(events, s_champ, X):
        e["score"] = float(sc)
        e["_x"] = x

    test = [e for e, m in zip(events, te) if m]
    yt, st, sct, srt = y[te], s_champ[te], s_chall[te], s_rules[te]
    test_days = DAYS - TRAIN_DAYS
    capacity = REVIEW_MINUTES_PER_DAY * test_days

    # Alerting: the top ALERT_RATE of test events by champion score.
    n_alerts = int(ALERT_RATE * len(test))
    thr = float(np.sort(st)[::-1][n_alerts - 1])
    alerts = [e for e in test if e["score"] >= thr]
    case_list = casemod.build_cases(alerts, max_entity_degree=max_entity_degree)
    for c in case_list:
        for a in c.alerts:
            a["reasons"] = scorer.reasons(a, a["_x"])

    fraud_test = [e for e in test if e.get("_label_fraud")]
    total_fraud_amt = sum(float(e["amount"] or 0) for e in fraud_test)
    rings_total = len({e["_label_ring"] for e in fraud_test})

    # Status quo: every rule hit is its own ticket, worked highest value first.
    rule_hits = [e for e, r in zip(test, srt) if r > 0]
    rule_hits.sort(key=lambda e: (-rules_score(e, p97), -float(e["amount"] or 0)))
    status_quo = _queue_metrics([[e] for e in rule_hits], capacity, total_fraud_amt,
                                len(fraud_test), rings_total)
    # ML scoring alone: one ticket per alert, worked by expected loss.
    ml_tickets = sorted(alerts, key=lambda e: -e["score"] * float(e["amount"] or 0))
    # (cases arrive already ordered by expected loss per review minute)
    ml_only = _queue_metrics([[e] for e in ml_tickets], capacity, total_fraud_amt,
                             len(fraud_test), rings_total)
    # Platform: ML scoring plus entity-linked cases, worked by expected loss.
    platform = _queue_metrics([c.alerts for c in case_list], capacity, total_fraud_amt,
                              len(fraud_test), rings_total)

    per_lob = {}
    for lob in lobs:
        m = np.array([e["lob"] == lob for e in test])
        k = max(int(ALERT_RATE * m.sum()), 1)
        per_lob[lob] = {
            "events": int(m.sum()),
            "fraud_rate": round(float(yt[m].mean()), 4),
            "pr_auc_champion": round(pr_auc(yt[m], st[m]), 3),
            "pr_auc_challenger": round(pr_auc(yt[m], sct[m]), 3),
            "pr_auc_rules": round(pr_auc(yt[m], srt[m] + 1e-6 * np.array(
                [float(e["amount"] or 0) for e, mm in zip(test, m) if mm])), 3),
            "precision_at_alert_rate_champion": round(precision_at_k(yt[m], st[m], k), 3),
            "precision_at_alert_rate_rules": round(precision_at_k(yt[m], srt[m] + 1e-6 * np.array(
                [float(e["amount"] or 0) for e, mm in zip(test, m) if mm]), k), 3),
        }

    biggest = max((len(c.alerts) for c in case_list), default=0)
    metrics = {
        "seed": seed,
        "events_total": len(events),
        "events_test": len(test),
        "fraud_rate_test": round(float(yt.mean()), 4),
        "train_days": TRAIN_DAYS,
        "test_days": test_days,
        "review_budget_minutes": capacity,
        "review_minutes_per_day": REVIEW_MINUTES_PER_DAY,
        "alert_rate": ALERT_RATE,
        "alerts": len(alerts),
        "cases": len(case_list),
        "alert_to_case_compression": round(1 - len(case_list) / max(len(alerts), 1), 3),
        "largest_case_alerts": biggest,
        "max_entity_degree": max_entity_degree,
        "pr_auc": {
            "champion_logreg": round(pr_auc(yt, st), 3),
            "challenger_gbm": round(pr_auc(yt, sct), 3),
            "rules": round(pr_auc(yt, srt + 1e-6 * np.array([float(e["amount"] or 0) for e in test])), 3),
        },
        "queues": {"status_quo_rules": status_quo, "ml_tickets": ml_only,
                   "ml_plus_cases": platform},
        "per_lob": per_lob,
        "coefficients": scorer.coefficients(),
    }
    return RunResult(configs=configs, raw=raw, events=events, test=test, scorer=scorer,
                     cases=case_list, metrics=metrics)
