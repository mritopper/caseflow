"""Canonicalize raw LOB events and build model features.

Besides the per-event signals each LOB sends, the platform adds cross-LOB
entity features: how many distinct accounts have used this device, payment
instrument, or address so far. They are computed causally (only from earlier
events), so a model trained on them does not see the future.
"""
from __future__ import annotations

import math
from collections import defaultdict
from datetime import datetime, timezone

import numpy as np

from .config import LobConfig, to_canonical
from .simulate import START


def parse_ts(value) -> float | None:
    """Hours since START from an epoch-seconds int or an ISO-8601 string."""
    if value is None:
        return None
    try:
        if isinstance(value, (int, float)):
            dt = datetime.fromtimestamp(float(value), tz=timezone.utc)
        else:
            dt = datetime.strptime(str(value), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except (ValueError, OverflowError, OSError):
        return None
    return (dt - START).total_seconds() / 3600.0


def canonicalize(raw_by_lob: dict[str, list[dict]], configs: dict[str, LobConfig]) -> list[dict]:
    events = []
    for lob, rows in raw_by_lob.items():
        cfg = configs[lob]
        for r in rows:
            e = to_canonical(r, cfg)
            e["t"] = parse_ts(e["ts"])
            events.append(e)
    events.sort(key=lambda e: (e["t"] if e["t"] is not None else math.inf, e["event_id"]))
    return events


def add_entity_features(events: list[dict]) -> None:
    """Distinct accounts per device / payment / address, seen up to this event."""
    seen = {k: defaultdict(set) for k in ("device_id", "payment_id", "address_id")}
    for e in events:
        for k, store in seen.items():
            ent = e.get(k)
            if ent is None:
                e[f"accts_per_{k[:-3]}"] = 1
                continue
            store[ent].add(e["account_id"])
            e[f"accts_per_{k[:-3]}"] = len(store[ent])


FEATURES = [
    "log_amount",
    "log_account_age",
    "new_account",
    "new_device",
    "addr_changed_48h",
    "geo_mismatch",
    "burst_count",
    "log_accts_per_device",
    "log_accts_per_payment",
    "log_accts_per_address",
]

# Plain-language labels for investigator-facing reason codes.
REASON_TEXT = {
    "log_amount": lambda e: f"High value: ${e['amount']:,.0f}",
    "log_account_age": lambda e: f"Account is {int(e['account_age_days'])} days old",
    "new_account": lambda e: f"New account ({int(e['account_age_days'])} days old)",
    "new_device": lambda e: ("Device first seen today" if int(e["device_age_days"]) == 0 else
                             f"Device first seen {int(e['device_age_days'])} "
                             f"day{'s' if int(e['device_age_days']) != 1 else ''} ago"),
    "addr_changed_48h": lambda e: f"Address changed {e['addr_change_hours']:.0f}h before the event",
    "geo_mismatch": lambda e: "IP location does not match account country",
    "burst_count": lambda e: f"Burst: {int(e['burst_count'])} similar events in 24h",
    "log_accts_per_device": lambda e: f"Device used by {e['accts_per_device']} accounts",
    "log_accts_per_payment": lambda e: f"Payment method used by {e['accts_per_payment']} accounts",
    "log_accts_per_address": lambda e: f"Address used by {e['accts_per_address']} accounts",
}


def feature_row(e: dict) -> list[float]:
    amt = float(e["amount"] or 0.0)
    age = float(e["account_age_days"] or 0.0)
    dev_age = float(e["device_age_days"] if e["device_age_days"] is not None else 999)
    chg = float(e["addr_change_hours"] if e["addr_change_hours"] is not None else 9999)
    return [
        math.log1p(amt),
        math.log1p(age),
        1.0 if age < 30 else 0.0,
        1.0 if dev_age < 7 else 0.0,
        1.0 if chg < 48 else 0.0,
        float(e["geo_mismatch"] or 0),
        float(e["burst_count"] or 0),
        math.log(e["accts_per_device"]),
        math.log(e["accts_per_payment"]),
        math.log(e["accts_per_address"]),
    ]


def matrix(events: list[dict], lobs: list[str]) -> np.ndarray:
    """Feature matrix with one-hot LOB columns appended."""
    rows = []
    for e in events:
        onehot = [1.0 if e["lob"] == lob else 0.0 for lob in lobs]
        rows.append(feature_row(e) + onehot)
    return np.asarray(rows, dtype=float)
