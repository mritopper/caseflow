"""Command line: `python -m caseflow build | uat [--lob NAME] | sweep`."""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import warnings
from pathlib import Path

warnings.filterwarnings("ignore", category=FutureWarning)

from .export import export  # noqa: E402
from .pipeline import run  # noqa: E402
from .uat import run_all, run_uat, write_reports  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "docs" / "data"
REPORTS = ROOT / "reports"

QUEUE_NAMES = {"status_quo_rules": "Static rules, one ticket per alert",
               "ml_tickets": "ML score, one ticket per alert",
               "ml_plus_cases": "ML score + linked cases"}


def eval_markdown(m: dict) -> str:
    q = m["queues"]
    L = ["# Evaluation report", "",
         f"Synthetic data, seed {m['seed']}: {m['events_total']:,} events across three lines of business.",
         f"Trained on days 1 to {m['train_days']}, evaluated on the last {m['test_days']} days "
         f"({m['events_test']:,} events, {m['fraud_rate_test']:.1%} fraud).", "",
         f"Every queue gets the same investigator budget: {m['review_minutes_per_day']} minutes a day "
         f"({m['review_budget_minutes']:,} minutes over the test window). A ticket or the first alert "
         "in a case takes 15 minutes; each extra linked alert takes 5.", "",
         "## Queue comparison at equal investigator time", "",
         "| Queue | Units worked | Alerts reviewed | Fraud events caught | Fraud $ caught | "
         "$ caught per review hour | Fraud rings touched | Good customers touched |",
         "|---|---|---|---|---|---|---|---|"]
    for k, name in QUEUE_NAMES.items():
        r = q[k]
        L.append(f"| {name} | {r['units_reviewed']} | {r['alerts_reviewed']} | "
                 f"{r['fraud_event_recall']:.0%} | {r['fraud_dollar_recall']:.0%} | "
                 f"${r['fraud_dollars_per_review_hour']:,.0f} | {r['ring_coverage']:.0%} | "
                 f"{r['good_accounts_touched']} |")
    L += ["", f"Alerting at the top {m['alert_rate']:.0%} of events produced {m['alerts']} alerts, "
          f"which linked into {m['cases']} cases ({m['alert_to_case_compression']:.0%} fewer items "
          f"to open). Largest case: {m['largest_case_alerts']} alerts.", "",
          "## Model quality (PR-AUC on the test window)", "",
          "| Model | PR-AUC |", "|---|---|",
          f"| Static rules | {m['pr_auc']['rules']:.3f} |",
          f"| Champion: logistic regression (explainable) | {m['pr_auc']['champion_logreg']:.3f} |",
          f"| Challenger: gradient-boosted trees | {m['pr_auc']['challenger_gbm']:.3f} |", "",
          "The challenger scores higher. The champion stays in production for now because every "
          "score breaks down into plain-language reason codes that investigators see on each alert. "
          "See `product/roadmap.md` for the plan to close the gap.", "",
          "## By line of business", "",
          "| LOB | Test events | Fraud rate | PR-AUC champion | PR-AUC challenger | "
          "Precision at alert volume, model | Same, rules |",
          "|---|---|---|---|---|---|---|"]
    for lob, r in m["per_lob"].items():
        L.append(f"| {lob} | {r['events']:,} | {r['fraud_rate']:.1%} | {r['pr_auc_champion']:.3f} | "
                 f"{r['pr_auc_challenger']:.3f} | {r['precision_at_alert_rate_champion']:.0%} | "
                 f"{r['precision_at_alert_rate_rules']:.0%} |")
    L += ["", "## Champion weights (standardized)", "", "| Feature | Weight |", "|---|---|"]
    for c in m["coefficients"]:
        L.append(f"| {c['feature']} | {c['weight']:+.2f} |")
    L += ["", "All numbers come from simulated data with planted fraud patterns. They show the "
          "method works end to end; they are not a claim about any real fraud program.", ""]
    return "\n".join(L)


def cmd_build(args) -> int:
    result = run(seed=args.seed)
    payloads = export(result, DATA)
    exported = json.dumps(payloads["cases.json"])
    checks = run_all(result, exported)
    REPORTS.mkdir(exist_ok=True)
    write_reports(checks, result.configs, DATA / "uat.json", REPORTS / "uat.md")
    (REPORTS / "eval.md").write_text(eval_markdown(result.metrics))
    m = result.metrics
    for k, name in QUEUE_NAMES.items():
        r = m["queues"][k]
        print(f"{name:40s} fraud events {r['fraud_event_recall']:.0%}  fraud $ {r['fraud_dollar_recall']:.0%}"
              f"  good customers touched {r['good_accounts_touched']}")
    failed = [c for c in checks if not c.passed]
    print(f"UAT: {len(checks) - len(failed)}/{len(checks)} checks passed")
    for c in failed:
        print(f"  FAIL {c.lob}.{c.check}: {c.detail}")
    return 1 if failed else 0


def cmd_uat(args) -> int:
    result = run(seed=args.seed)
    targets = [args.lob] if args.lob else list(result.configs)
    code = 0
    for lob in targets:
        cfg = result.configs[lob]
        checks = run_uat(cfg, result.raw.get(lob, []), result)
        print(f"{cfg.display_name} ({cfg.status})")
        for c in checks:
            print(f"  {'pass' if c.passed else 'FAIL'}  {c.check}: {c.detail}")
            code |= 0 if c.passed else 1
    return code


def cmd_sweep(args) -> int:
    rows = []
    for seed in range(1, args.seeds + 1):
        q = run(seed=seed).metrics["queues"]
        rows.append({k: (q[k]["fraud_event_recall"], q[k]["fraud_dollar_recall"],
                         q[k]["good_accounts_touched"]) for k in QUEUE_NAMES})
    L = ["# Seed sweep", "", f"Same pipeline on {args.seeds} independently simulated datasets "
         "(seeds 1 to {0}). Mean and range across seeds.".format(args.seeds), "",
         "| Queue | Fraud events caught | Fraud $ caught | Good customers touched |", "|---|---|---|---|"]
    for k, name in QUEUE_NAMES.items():
        ev = [r[k][0] for r in rows]
        dl = [r[k][1] for r in rows]
        gc = [r[k][2] for r in rows]
        L.append(f"| {name} | {statistics.mean(ev):.0%} ({min(ev):.0%} to {max(ev):.0%}) | "
                 f"{statistics.mean(dl):.0%} ({min(dl):.0%} to {max(dl):.0%}) | "
                 f"{statistics.mean(gc):.0f} ({min(gc)} to {max(gc)}) |")
    REPORTS.mkdir(exist_ok=True)
    (REPORTS / "seeds.md").write_text("\n".join(L) + "\n")
    print("\n".join(L))
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="caseflow")
    sub = p.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="run the pipeline, export UI data, write reports")
    b.add_argument("--seed", type=int, default=7)
    u = sub.add_parser("uat", help="run acceptance checks for one or all lines of business")
    u.add_argument("--lob")
    u.add_argument("--seed", type=int, default=7)
    s = sub.add_parser("sweep", help="repeat the evaluation across simulated datasets")
    s.add_argument("--seeds", type=int, default=5)
    args = p.parse_args(argv)
    return {"build": cmd_build, "uat": cmd_uat, "sweep": cmd_sweep}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
