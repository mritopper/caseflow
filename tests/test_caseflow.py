import copy
import json
import warnings

import pytest

warnings.filterwarnings("ignore", category=FutureWarning)

from caseflow import cases as casemod  # noqa: E402
from caseflow.config import CANONICAL_FIELDS, load_all, to_canonical  # noqa: E402
from caseflow.export import export  # noqa: E402
from caseflow.pipeline import run  # noqa: E402
from caseflow.simulate import simulate  # noqa: E402
from caseflow.uat import run_all, run_uat  # noqa: E402


@pytest.fixture(scope="module")
def result():
    return run(seed=3)


def _alert(i, acct, device=None, payment=None, address=None, amount=100.0, score=0.9, t=0.0):
    return {"event_id": f"E{i}", "account_id": acct, "device_id": device, "payment_id": payment,
            "address_id": address, "amount": amount, "score": score, "t": t, "lob": "online_store",
            "account_age_days": 10}


def test_simulation_is_deterministic():
    a, b = simulate(seed=11), simulate(seed=11)
    assert a["online_store"][:50] == b["online_store"][:50]
    assert simulate(seed=12)["online_store"][:50] != a["online_store"][:50]


def test_fraud_rate_is_realistic():
    raw = simulate(seed=5)
    rows = [r for rs in raw.values() for r in rs]
    rate = sum(r["_label_fraud"] for r in rows) / len(rows)
    assert 0.01 < rate < 0.05


def test_every_lob_maps_to_full_canonical_schema():
    configs = load_all()
    raw = simulate(seed=2)
    for lob, cfg in configs.items():
        assert cfg.missing_fields() == []
        e = to_canonical(raw[lob][0], cfg)
        assert set(CANONICAL_FIELDS) <= set(e)


def test_shared_entities_link_alerts_into_one_case():
    alerts = [_alert(1, "a1", device="d1"), _alert(2, "a2", device="d1", payment="p9"),
              _alert(3, "a3", payment="p9"), _alert(4, "a4", device="d7")]
    cases = casemod.build_cases(alerts)
    sizes = sorted(len(c.alerts) for c in cases)
    assert sizes == [1, 3]
    ring = next(c for c in cases if len(c.alerts) == 3)
    assert ring.shared == {"device_id": ["d1"], "payment_id": ["p9"]}


def test_super_node_guard_stops_runaway_cases():
    # 30 unrelated accounts that only share a busy pickup address.
    alerts = [_alert(i, f"a{i}", address="pickup") for i in range(30)]
    assert len(casemod.build_cases(alerts, max_entity_degree=25)) == 30
    assert len(casemod.build_cases(alerts, max_entity_degree=10**9)) == 1


def test_same_account_alerts_stay_together():
    alerts = [_alert(1, "a1", device="d1"), _alert(2, "a1", device="d2")]
    assert len(casemod.build_cases(alerts)) == 1


def test_model_beats_static_rules(result):
    q = result.metrics["queues"]
    assert result.metrics["pr_auc"]["champion_logreg"] > result.metrics["pr_auc"]["rules"] + 0.3
    assert q["ml_plus_cases"]["fraud_event_recall"] > q["status_quo_rules"]["fraud_event_recall"]
    assert q["ml_plus_cases"]["good_accounts_touched"] < q["status_quo_rules"]["good_accounts_touched"]


def test_queues_respect_the_review_budget(result):
    budget = result.metrics["review_budget_minutes"]
    for q in result.metrics["queues"].values():
        assert q["minutes_used"] <= budget


def test_training_window_does_not_leak_into_test(result):
    assert all(e["t"] >= result.metrics["train_days"] * 24 for e in result.test)


def test_reason_codes_are_plain_language(result):
    reasons = [r for c in result.cases[:20] for a in c.alerts for r in a.get("reasons", [])]
    assert reasons and all(isinstance(r, str) and "log_" not in r for r in reasons)


def test_export_masks_identifiers(tmp_path, result):
    payloads = export(result, tmp_path, top_n=50)
    text = json.dumps(payloads["cases.json"])
    raw_ids = {c.alerts[0]["account_id"] for c in result.cases[:50]}
    assert raw_ids and not any(f'"{rid}"' in text for rid in raw_ids)


def test_uat_passes_for_shipped_configs(tmp_path, result):
    payloads = export(result, tmp_path)
    checks = run_all(result, json.dumps(payloads["cases.json"]))
    failed = [f"{c.lob}.{c.check}: {c.detail}" for c in checks if not c.passed]
    assert failed == []


def test_uat_blocks_a_broken_onboarding(result):
    cfg = copy.deepcopy(result.configs["repair_claims"])
    del cfg.mapping["amount"]                      # forgot to map a required field
    cfg.mapping["device_id"] = "serial_number"     # typo: field not in the feed
    checks = {c.check: c for c in run_uat(cfg, result.raw["repair_claims"], result)}
    assert not checks["mapping_complete"].passed
    assert "amount" in checks["mapping_complete"].detail
    assert not checks["fields_populated"].passed
    assert "serial_number" in checks["fields_populated"].detail
