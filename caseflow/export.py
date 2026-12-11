"""Export cases and metrics for the investigator UI, with identifiers masked."""
from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from datetime import timedelta
from pathlib import Path

from . import cases as casemod
from .simulate import START

SALT = "caseflow-demo"  # a production system would use a keyed HMAC held in a vault
LINK_LABEL = {"device_id": "device", "payment_id": "payment method", "address_id": "address"}
LOB_SHORT = {"online_store": "Online Store", "digital_purchases": "Digital",
             "repair_claims": "Repair claims"}


def mask(kind: str, value) -> str | None:
    if value is None:
        return None
    digest = hashlib.sha256(f"{SALT}:{kind}:{value}".encode()).hexdigest()[:6]
    return f"{kind}-{digest}"


def _when(hours: float) -> str:
    return (START + timedelta(hours=hours)).strftime("%Y-%m-%d %H:%M UTC")


def playbook(case: casemod.Case) -> str:
    lobs = set(case.lobs)
    if "repair_claims" in lobs and len(case.accounts) > 1:
        return ("Pull repair history for every linked serial number and hold payouts "
                "to the shared payout method until reviewed.")
    if len(case.accounts) >= 3:
        return ("Review the linked accounts together. If confirmed, block the shared "
                "payment method and device, then cancel open orders across all accounts.")
    old = all((a["account_age_days"] or 0) > 180 for a in case.alerts)
    if old:
        return ("Possible account takeover. Contact the account owner through a verified "
                "channel and hold shipments to recently added addresses.")
    return "Verify the purchase with the customer before fulfilment; release if confirmed."


def narrative(case: casemod.Case) -> str:
    n, k = len(case.alerts), len(case.accounts)
    lobs = ", ".join(LOB_SHORT.get(l, l) for l in case.lobs)
    parts = [f"{n} alert{'s' if n != 1 else ''} from {k} account{'s' if k != 1 else ''} in {lobs}"]
    if case.shared:
        links = [f"{len(v)} shared {LINK_LABEL[key]}{'s' if len(v) > 1 else ''}"
                 for key, v in case.shared.items()]
        parts.append("linked by " + " and ".join(links))
    # Group reasons by type (ignoring the numbers) so a case lists distinct signals.
    groups, example = Counter(), {}
    for a in case.alerts:
        for r in a.get("reasons", []):
            key = re.sub(r"[\d,$.]+", "#", r)
            groups[key] += 1
            example.setdefault(key, r)
    top = [example[k] for k, _ in groups.most_common(2)]
    text = ", ".join(parts) + f". ${case.exposure:,.0f} at risk."
    if top:
        text += " Strongest signals: " + "; ".join(top) + "."
    return text


def case_record(case: casemod.Case, configs: dict) -> dict:
    tier = casemod.priority(case)
    sla = min(configs[l].sla_hours[tier] for l in case.lobs)
    alerts = []
    for a in case.alerts:
        alerts.append({
            "lob": a["lob"],
            "when": _when(a["t"]),
            "amount": round(float(a["amount"] or 0), 2),
            "score": round(a["score"], 3),
            "reasons": a.get("reasons", []),
            "account": mask("acct", a["account_id"]),
            "device": mask("dev", a["device_id"]),
            "payment": mask("pay", a["payment_id"]),
            "address": mask("addr", a["address_id"]),
            "signals": {
                "account_age_days": a["account_age_days"],
                "device_age_days": a["device_age_days"],
                "addr_change_hours": a["addr_change_hours"],
                "geo_mismatch": a["geo_mismatch"],
                "burst_count": a["burst_count"],
                "accts_per_device": a["accts_per_device"],
                "accts_per_payment": a["accts_per_payment"],
                "accts_per_address": a["accts_per_address"],
            },
            "truth": a.get("_label_pattern"),
        })
    kind = {"device_id": "dev", "payment_id": "pay", "address_id": "addr"}
    return {
        "id": case.case_id,
        "priority": tier,
        "sla_hours": sla,
        "queue": casemod.route(case),
        "opened": _when(case.opened_t),
        "due": _when(case.opened_t + sla),
        "lobs": case.lobs,
        "accounts": len(case.accounts),
        "exposure": round(case.exposure, 2),
        "expected_loss": round(case.expected_loss, 2),
        "max_score": round(case.max_score, 3),
        "review_minutes": case.review_minutes,
        "shared": {LINK_LABEL[k]: [mask(kind[k], v) for v in vals] for k, vals in case.shared.items()},
        "narrative": narrative(case),
        "playbook": playbook(case),
        "alerts": alerts,
        "truth": {"has_fraud": case.has_fraud,
                  "patterns": sorted({a.get("_label_pattern") for a in case.alerts})},
    }


def export(result, out_dir: str | Path, top_n: int = 200) -> dict:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    records = [case_record(c, result.configs) for c in result.cases[:top_n]]
    lobs = [{"lob": c.lob, "display_name": c.display_name, "status": c.status, "owner": c.owner,
             "mapping": c.mapping, "sla_hours": c.sla_hours, "uat": c.uat}
            for c in result.configs.values()]
    payloads = {"cases.json": {"generated_from": "synthetic data (seeded)",
                               "total_cases": len(result.cases), "cases": records},
                "metrics.json": result.metrics,
                "lobs.json": lobs}
    for name, data in payloads.items():
        indent = None if name == "cases.json" else 1
        (out / name).write_text(json.dumps(data, indent=indent, default=str))
    return payloads
