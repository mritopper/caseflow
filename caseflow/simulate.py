"""Synthetic event generator for three lines of business.

Generates realistic-looking raw events, each LOB in its own field format, with
planted fraud patterns and ground-truth labels for offline evaluation:

* account takeover (ATO): an established account suddenly used from a
  fraudster device, shipping to a recently added drop address
* fraud rings: clusters of new accounts sharing devices, stolen cards, and
  drop addresses, active across Online Store and Digital purchases
* claim abuse: groups filing repeat repair claims on the same serial numbers
  and sending them to shared return addresses

Legitimate traffic includes the same signals at lower rates (new phones,
travel, gifts, families sharing an address, a busy store-pickup address), so
the problem is not trivially separable. No real data is used.
"""
from __future__ import annotations

import math
import random
from datetime import datetime, timedelta, timezone

START = datetime(2026, 10, 1, tzinfo=timezone.utc)
DAYS = 60


def _iso(hours: float) -> str:
    return (START + timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _epoch(hours: float) -> int:
    return int((START + timedelta(hours=hours)).timestamp())


class _Ids:
    def __init__(self):
        self.n = {}

    def new(self, prefix: str) -> str:
        self.n[prefix] = self.n.get(prefix, 0) + 1
        return f"{prefix}{self.n[prefix]:06d}"


def simulate(seed: int = 7, n_accounts: int = 12000, days: int = DAYS,
             volumes: dict | None = None) -> dict[str, list[dict]]:
    """Return {lob: [raw records]} with `_label_*` ground-truth fields."""
    rng = random.Random(seed)
    ids = _Ids()
    volumes = volumes or {"online_store": 14000, "digital_purchases": 20000,
                          "repair_claims": 3000}
    horizon = days * 24.0

    # ---- legitimate population ------------------------------------------
    accounts = []
    i = 0
    while i < n_accounts:
        size = 1 if rng.random() < 0.7 else rng.randint(2, 4)  # household
        addr = ids.new("A")
        family_card = ids.new("P") if (size > 1 and rng.random() < 0.15) else None
        family_tablet = (ids.new("D"), rng.randint(60, 900))
        for _ in range(size):
            age = rng.randint(1, 30) if rng.random() < 0.05 else int(rng.expovariate(1 / 700)) + 31
            devs = [(ids.new("D"), rng.randint(20, 900)) for _ in range(rng.choice([1, 1, 2]))]
            if size > 1 and rng.random() < 0.4:
                devs.append(family_tablet)
            pays = [family_card or ids.new("P")]
            if rng.random() < 0.3:
                pays.append(ids.new("P"))
            accounts.append({"id": ids.new("C"), "age": age, "addr": addr,
                             "devices": devs, "payments": pays})
            i += 1
    pickup_addrs = [ids.new("A") for _ in range(3)]  # busy store-pickup points

    out = {lob: [] for lob in volumes}

    def legit_signals(acct, t):
        if rng.random() < 0.12:
            dev, dev_age = ids.new("D"), rng.randint(0, 6)  # new phone
        else:
            dev, dev_age = rng.choice(acct["devices"])
        return dev, dev_age, rng.choice(acct["payments"])

    # ---- legitimate events -------------------------------------------------
    for _ in range(volumes.get("online_store", 0)):
        a = rng.choice(accounts)
        t = rng.uniform(0, horizon)
        dev, dev_age, pay = legit_signals(a, t)
        r = rng.random()
        if r < 0.04:
            ship, chg = rng.choice(pickup_addrs), 9999.0
        elif r < 0.13:
            ship, chg = ids.new("A"), rng.uniform(0.5, 72)  # gift / moved
        else:
            ship, chg = a["addr"], 9999.0
        amt = rng.uniform(500, 3200) if rng.random() < 0.12 else math.exp(rng.gauss(4.8, 0.9))
        out["online_store"].append({
            "order_id": ids.new("O"), "created_at": _iso(t), "customer_id": a["id"],
            "device_fp": dev, "card_token": pay, "ship_to": ship,
            "order_total": round(amt, 2), "acct_age_d": a["age"] + int(t / 24),
            "device_age_d": dev_age, "ship_chg_hrs": round(chg, 1),
            "geo_mismatch": int(rng.random() < 0.06),
            "_label_fraud": 0, "_label_pattern": "legit", "_label_ring": None})

    for _ in range(volumes.get("digital_purchases", 0)):
        a = rng.choice(accounts)
        t = rng.uniform(0, horizon)
        dev, dev_age, pay = legit_signals(a, t)
        amt = rng.choice([25, 50, 100, 200]) if rng.random() < 0.3 else math.exp(rng.gauss(2.6, 1.0))
        out["digital_purchases"].append({
            "txn_id": ids.new("T"), "ts": _epoch(t), "user_id": a["id"],
            "device_id": dev, "payment_ref": pay, "billing_addr": a["addr"],
            "value_usd": round(amt, 2), "account_tenure_days": a["age"] + int(t / 24),
            "device_tenure_days": dev_age,
            "redemptions_24h": rng.choices([1, 2, 3, 4, 5, 6], [70, 16, 7, 4, 2, 1])[0],
            "ip_mismatch": int(rng.random() < 0.07),
            "_label_fraud": 0, "_label_pattern": "legit", "_label_ring": None})

    for _ in range(volumes.get("repair_claims", 0)):
        a = rng.choice(accounts)
        t = rng.uniform(0, horizon)
        dev, _ = rng.choice(a["devices"])
        out["repair_claims"].append({
            "claim_id": ids.new("R"), "submitted_at": _iso(t), "customer_ref": a["id"],
            "serial_no": dev, "payout_method": rng.choice(a["payments"]),
            "return_address": a["addr"], "claim_value": round(rng.uniform(49, 900), 2),
            "customer_tenure_days": a["age"] + int(t / 24),
            "days_since_purchase": rng.randint(3, 60) if rng.random() < 0.15 else rng.randint(20, 900),
            "prior_claims_on_serial": rng.choices([0, 1, 2, 3], [78, 15, 5, 2])[0],
            "_label_fraud": 0, "_label_pattern": "legit", "_label_ring": None})

    # ---- fraud: account takeover ------------------------------------------
    fraud_devices = [ids.new("D") for _ in range(70)]
    drop_addrs = [ids.new("A") for _ in range(45)]
    established = [a for a in accounts if a["age"] > 200]
    for k in range(120):
        ring = f"ato-{k:03d}"
        a = rng.choice(established)
        hijack = rng.random() < 0.35  # session hijack: victim's own device
        dev, dev_age = (rng.choice(a["devices"]) if hijack
                        else (rng.choice(fraud_devices), rng.randint(0, 2)))
        drop = rng.choice(drop_addrs) if rng.random() < 0.75 else a["addr"]
        t0 = rng.uniform(0, horizon - 24)
        for j in range(rng.randint(1, 3)):
            t = t0 + rng.uniform(0, 10)
            if rng.random() < 0.7:
                out["online_store"].append({
                    "order_id": ids.new("O"), "created_at": _iso(t), "customer_id": a["id"],
                    "device_fp": dev, "card_token": rng.choice(a["payments"]), "ship_to": drop,
                    "order_total": round(rng.uniform(150, 2600), 2),
                    "acct_age_d": a["age"] + int(t / 24), "device_age_d": dev_age,
                    "ship_chg_hrs": round(rng.uniform(0.2, 30), 1) if drop != a["addr"] else 9999.0,
                    "geo_mismatch": int(rng.random() < 0.4),
                    "_label_fraud": 1, "_label_pattern": "account_takeover", "_label_ring": ring})
            else:
                out["digital_purchases"].append({
                    "txn_id": ids.new("T"), "ts": _epoch(t), "user_id": a["id"],
                    "device_id": dev, "payment_ref": rng.choice(a["payments"]),
                    "billing_addr": a["addr"], "value_usd": round(rng.uniform(25, 300), 2),
                    "account_tenure_days": a["age"] + int(t / 24),
                    "device_tenure_days": dev_age, "redemptions_24h": rng.randint(1, 5),
                    "ip_mismatch": int(rng.random() < 0.4),
                    "_label_fraud": 1, "_label_pattern": "account_takeover", "_label_ring": ring})

    # ---- fraud: rings across Online Store and Digital ----------------------
    for k in range(30):
        ring = f"ring-{k:03d}"
        devs = [ids.new("D") for _ in range(rng.randint(1, 2))]
        cards = [ids.new("P") for _ in range(rng.randint(1, 2))]
        drops = [ids.new("A") for _ in range(rng.randint(1, 2))]
        t0 = rng.uniform(0, horizon - 96)
        for _ in range(rng.randint(3, 8)):
            acct = ids.new("C")
            age = rng.randint(1, 25) if rng.random() < 0.7 else rng.randint(60, 400)
            for _ in range(rng.randint(2, 4)):
                t = t0 + rng.uniform(0, 96)
                if rng.random() < 0.5:
                    out["online_store"].append({
                        "order_id": ids.new("O"), "created_at": _iso(t), "customer_id": acct,
                        "device_fp": rng.choice(devs), "card_token": rng.choice(cards),
                        "ship_to": rng.choice(drops), "order_total": round(rng.uniform(60, 900), 2),
                        "acct_age_d": age, "device_age_d": rng.randint(0, 30),
                        "ship_chg_hrs": round(rng.choice([9999.0, rng.uniform(1, 48)]), 1),
                        "geo_mismatch": int(rng.random() < 0.2),
                        "_label_fraud": 1, "_label_pattern": "fraud_ring", "_label_ring": ring})
                else:
                    out["digital_purchases"].append({
                        "txn_id": ids.new("T"), "ts": _epoch(t), "user_id": acct,
                        "device_id": rng.choice(devs), "payment_ref": rng.choice(cards),
                        "billing_addr": rng.choice(drops),
                        "value_usd": float(rng.choice([25, 50, 100, 100, 200])),
                        "account_tenure_days": age, "device_tenure_days": rng.randint(0, 30),
                        "redemptions_24h": rng.randint(1, 7),
                        "ip_mismatch": int(rng.random() < 0.2),
                        "_label_fraud": 1, "_label_pattern": "fraud_ring", "_label_ring": ring})

    # ---- fraud: repair claim abuse -------------------------------------------
    for k in range(20):
        ring = f"claims-{k:03d}"
        serials = [ids.new("D") for _ in range(rng.randint(2, 4))]
        ret_addr = ids.new("A")
        payout = ids.new("P")
        t0 = rng.uniform(0, horizon - 240)
        prior = {s: 0 for s in serials}
        for _ in range(rng.randint(2, 6)):
            acct = ids.new("C")
            for _ in range(rng.randint(1, 3)):
                s = rng.choice(serials)
                t = t0 + rng.uniform(0, 240)
                out["repair_claims"].append({
                    "claim_id": ids.new("R"), "submitted_at": _iso(t), "customer_ref": acct,
                    "serial_no": s, "payout_method": payout, "return_address": ret_addr,
                    "claim_value": round(rng.uniform(150, 950), 2),
                    "customer_tenure_days": rng.randint(3, 500),
                    "days_since_purchase": rng.randint(2, 200),
                    "prior_claims_on_serial": prior[s],
                    "_label_fraud": 1, "_label_pattern": "claim_abuse", "_label_ring": ring})
                prior[s] += 1

    for lob in out:
        rng.shuffle(out[lob])
    return out
