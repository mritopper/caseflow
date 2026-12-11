"""Turn scored alerts into investigator cases.

Alerts that share a device, payment instrument, or address are linked into one
case (union-find over shared entities), so an investigator sees a whole fraud
ring at once instead of one ticket per transaction. Entities shared by too
many accounts (a busy store-pickup address, for example) are not used for
linking; without that guard one such address would merge hundreds of
unrelated alerts into a single unworkable case.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

LINK_KEYS = ("device_id", "payment_id", "address_id")

MINUTES_FIRST_ALERT = 15  # time to work a ticket, or the first alert in a case
MINUTES_EXTRA_ALERT = 5   # each additional linked alert in the same case


def unit_minutes(unit: list[dict]) -> int:
    """Estimated investigator minutes to work a ticket or case."""
    return MINUTES_FIRST_ALERT + MINUTES_EXTRA_ALERT * (len(unit) - 1)


class _UnionFind:
    def __init__(self, n: int):
        self.parent = list(range(n))

    def find(self, i: int) -> int:
        while self.parent[i] != i:
            self.parent[i] = self.parent[self.parent[i]]
            i = self.parent[i]
        return i

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra


@dataclass
class Case:
    case_id: str
    alerts: list[dict]
    shared: dict = field(default_factory=dict)  # link key -> shared entity ids

    @property
    def accounts(self) -> set:
        return {a["account_id"] for a in self.alerts}

    @property
    def lobs(self) -> list[str]:
        return sorted({a["lob"] for a in self.alerts})

    @property
    def exposure(self) -> float:
        return sum(float(a["amount"] or 0) for a in self.alerts)

    @property
    def expected_loss(self) -> float:
        return sum(a["score"] * float(a["amount"] or 0) for a in self.alerts)

    @property
    def max_score(self) -> float:
        return max(a["score"] for a in self.alerts)

    @property
    def opened_t(self) -> float:
        return min(a["t"] for a in self.alerts)

    @property
    def review_minutes(self) -> int:
        return unit_minutes(self.alerts)

    @property
    def value_per_minute(self) -> float:
        return self.expected_loss / self.review_minutes

    @property
    def has_fraud(self) -> bool:
        return any(a.get("_label_fraud") for a in self.alerts)


def entity_degrees(alerts: list[dict]) -> dict[tuple, int]:
    """Distinct accounts per (key, entity) among the alerts."""
    accts = defaultdict(set)
    for a in alerts:
        for k in LINK_KEYS:
            if a.get(k) is not None:
                accts[(k, a[k])].add(a["account_id"])
    return {ke: len(v) for ke, v in accts.items()}


def build_cases(alerts: list[dict], max_entity_degree: int = 25) -> list[Case]:
    """Group alerts into cases via shared entities (with a super-node guard)."""
    uf = _UnionFind(len(alerts))
    degree = entity_degrees(alerts)
    first = {}
    # Alerts from the same account always belong together.
    by_account = {}
    for i, a in enumerate(alerts):
        if a["account_id"] in by_account:
            uf.union(by_account[a["account_id"]], i)
        else:
            by_account[a["account_id"]] = i
        for k in LINK_KEYS:
            ent = a.get(k)
            if ent is None or degree[(k, ent)] > max_entity_degree:
                continue
            if (k, ent) in first:
                uf.union(first[(k, ent)], i)
            else:
                first[(k, ent)] = i

    groups = defaultdict(list)
    for i, a in enumerate(alerts):
        groups[uf.find(i)].append(a)

    cases = []
    for members in groups.values():
        members.sort(key=lambda a: a["t"])
        shared = {}
        for k in LINK_KEYS:
            counts = defaultdict(set)
            for a in members:
                if a.get(k) is not None:
                    counts[a[k]].add(a["account_id"])
            multi = sorted(e for e, s in counts.items() if len(s) > 1)
            if multi:
                shared[k] = multi
        cases.append(Case(case_id="", alerts=members, shared=shared))

    # Queue order: expected loss recovered per minute of investigator time.
    cases.sort(key=lambda c: -c.value_per_minute)
    for n, c in enumerate(cases, 1):
        c.case_id = f"CASE-{n:05d}"
    return cases


def priority(case: Case) -> str:
    if case.expected_loss >= 1500 or (case.max_score >= 0.9 and len(case.accounts) >= 3):
        return "P1"
    if case.expected_loss >= 300:
        return "P2"
    return "P3"


def route(case: Case) -> str:
    """Queue that should own the case."""
    lobs = case.lobs
    return "cross_lob" if len(lobs) > 1 else lobs[0]
