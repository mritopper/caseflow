"""Automated user acceptance tests (UAT) for onboarding a line of business.

Each LOB config carries its own acceptance thresholds. A LOB goes live only
when every check passes; the same checks re-run on every build so a later
change to a mapping or the model cannot quietly break a live LOB.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

from . import cases as casemod
from .config import CANONICAL_FIELDS, LobConfig
from .simulate import DAYS


@dataclass
class Check:
    lob: str
    check: str
    passed: bool
    detail: str


def run_uat(cfg: LobConfig, raw_rows: list[dict], result, exported_text: str | None = None) -> list[Check]:
    lob = cfg.lob
    th = {"min_non_null_rate": 0.99, "min_precision_lift_vs_rules": 1.2, "max_case_size": 40}
    th.update(cfg.uat or {})
    checks: list[Check] = []

    def add(name, ok, detail):
        checks.append(Check(lob, name, bool(ok), detail))

    missing = cfg.missing_fields()
    add("mapping_complete", not missing,
        "all canonical fields mapped or defaulted" if not missing else f"unmapped: {', '.join(missing)}")

    n = max(len(raw_rows), 1)
    worst, worst_field = 1.0, None
    absent = []
    for f in CANONICAL_FIELDS:
        src = cfg.source_field(f)
        if src is None:
            continue
        rate = sum(1 for r in raw_rows if r.get(src) is not None) / n
        if rate == 0:
            absent.append(src)
        if rate < worst:
            worst, worst_field = rate, src
    ok = not absent and worst >= th["min_non_null_rate"]
    detail = (f"lowest non-null rate {worst:.1%} ({worst_field})" if worst_field
              else "all mapped fields 100% populated")
    if absent:
        detail = f"raw fields missing from feed: {', '.join(absent)}"
    add("fields_populated", ok, detail)

    events = [e for e in result.events if e["lob"] == lob]
    ids = [e["event_id"] for e in events]
    add("event_ids_unique", len(ids) == len(set(ids)), f"{len(ids):,} events, {len(set(ids)):,} unique ids")

    bad_ts = [e for e in events if e["t"] is None or not (0 <= e["t"] <= DAYS * 24)]
    add("timestamps_valid", not bad_ts, f"{len(bad_ts)} unparseable or out-of-window timestamps")

    bad_amt = [e for e in events if not isinstance(e["amount"], (int, float)) or e["amount"] < 0]
    add("amounts_valid", not bad_amt, f"{len(bad_amt)} missing or negative amounts")

    unscored = [e for e in events if not (0.0 <= e.get("score", -1) <= 1.0)]
    add("all_events_scored", not unscored, f"{len(events) - len(unscored):,}/{len(events):,} scored")

    pl = result.metrics["per_lob"].get(lob)
    if pl:
        champ, rules = pl["precision_at_alert_rate_champion"], pl["precision_at_alert_rate_rules"]
        lift = champ / rules if rules else float("inf")
        add("precision_beats_rules", lift >= th["min_precision_lift_vs_rules"],
            f"model precision {champ:.0%} vs rules {rules:.0%} at the same alert volume "
            f"({lift:.1f}x, need {th['min_precision_lift_vs_rules']}x)")
    else:
        add("precision_beats_rules", False, "no evaluation data for this LOB")

    lob_cases = [c for c in result.cases if lob in c.lobs]
    no_sla = [c for c in lob_cases if casemod.priority(c) not in cfg.sla_hours]
    add("sla_assigned", not no_sla, f"{len(lob_cases)} cases, {len(no_sla)} without an SLA tier")

    biggest = max((len(c.alerts) for c in lob_cases), default=0)
    add("case_size_bounded", biggest <= th["max_case_size"],
        f"largest case has {biggest} alerts (limit {th['max_case_size']})")

    if exported_text is not None:
        leaked = []
        for r in raw_rows[:2000]:
            for f in ("account_id", "device_id", "payment_id", "address_id"):
                src = cfg.source_field(f)
                v = r.get(src) if src else None
                if v is not None and f'"{v}"' in exported_text:
                    leaked.append(v)
        add("identifiers_masked", not leaked,
            "no raw identifiers in UI export" if not leaked else f"{len(leaked)} raw ids exposed")
    return checks


def run_all(result, exported_text: str | None = None) -> list[Check]:
    out = []
    for lob, cfg in result.configs.items():
        out += run_uat(cfg, result.raw.get(lob, []), result, exported_text)
    return out


def write_reports(checks: list[Check], configs: dict, json_path: Path, md_path: Path) -> None:
    by_lob = {}
    for c in checks:
        by_lob.setdefault(c.lob, []).append(c)
    summary = []
    for lob, cs in by_lob.items():
        passed = sum(c.passed for c in cs)
        cfg = configs[lob]
        summary.append({"lob": lob, "display_name": cfg.display_name, "status": cfg.status,
                        "passed": passed, "total": len(cs),
                        "ready": passed == len(cs),
                        "checks": [asdict(c) for c in cs]})
    json_path.write_text(json.dumps(summary, indent=1))

    lines = ["# UAT report", "",
             "Generated by `python -m caseflow build`. Each line of business must pass every",
             "check before go-live; the checks re-run on every build.", ""]
    for s in summary:
        verdict = "READY" if s["ready"] else "BLOCKED"
        lines += [f"## {s['display_name']} ({s['status']}): {s['passed']}/{s['total']} passed, {verdict}", "",
                  "| Check | Result | Detail |", "|---|---|---|"]
        for c in s["checks"]:
            lines.append(f"| {c['check']} | {'pass' if c['passed'] else 'FAIL'} | {c['detail']} |")
        lines.append("")
    md_path.write_text("\n".join(lines))
