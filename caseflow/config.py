"""Line-of-business (LOB) configuration.

Every line of business sends events in its own raw format. A LOB config maps
those raw fields onto one canonical schema, so a single scoring model, case
builder, and investigator UI can serve every line of business. Onboarding a
new LOB means writing one of these files and passing its acceptance tests.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

# Canonical fields every LOB must provide (mapped from a raw field or defaulted).
REQUIRED_FIELDS = ("event_id", "ts", "account_id", "amount")
ENTITY_FIELDS = ("device_id", "payment_id", "address_id")
SIGNAL_FIELDS = (
    "account_age_days",
    "device_age_days",
    "addr_change_hours",
    "geo_mismatch",
    "burst_count",
)
CANONICAL_FIELDS = REQUIRED_FIELDS + ENTITY_FIELDS + SIGNAL_FIELDS

DEFAULT_SLA_HOURS = {"P1": 4, "P2": 24, "P3": 72}

LOB_DIR = Path(__file__).resolve().parent.parent / "lobs"


@dataclass
class LobConfig:
    lob: str
    display_name: str
    status: str  # "live" or "onboarding"
    owner: str
    mapping: dict
    sla_hours: dict = field(default_factory=lambda: dict(DEFAULT_SLA_HOURS))
    uat: dict = field(default_factory=dict)

    def source_field(self, canonical: str):
        """Raw field name for a canonical field, or None if it is defaulted."""
        spec = self.mapping.get(canonical)
        return spec if isinstance(spec, str) else None

    def default(self, canonical: str):
        spec = self.mapping.get(canonical)
        if isinstance(spec, dict) and "default" in spec:
            return spec["default"]
        return None

    def missing_fields(self) -> list[str]:
        """Canonical fields with neither a raw mapping nor a default."""
        out = []
        for f in CANONICAL_FIELDS:
            spec = self.mapping.get(f)
            if spec is None:
                out.append(f)
            elif isinstance(spec, dict) and "default" not in spec:
                out.append(f)
        return out


def load_lob(path: str | Path) -> LobConfig:
    data = yaml.safe_load(Path(path).read_text())
    return LobConfig(
        lob=data["lob"],
        display_name=data.get("display_name", data["lob"]),
        status=data.get("status", "live"),
        owner=data.get("owner", ""),
        mapping=data.get("mapping", {}),
        sla_hours=data.get("sla_hours", dict(DEFAULT_SLA_HOURS)),
        uat=data.get("uat", {}),
    )


def load_all(lob_dir: str | Path = LOB_DIR) -> dict[str, LobConfig]:
    configs = {}
    for p in sorted(Path(lob_dir).glob("*.yaml")):
        cfg = load_lob(p)
        configs[cfg.lob] = cfg
    return configs


def to_canonical(raw: dict, cfg: LobConfig) -> dict:
    """Map one raw LOB record onto the canonical schema."""
    out = {"lob": cfg.lob}
    for f in CANONICAL_FIELDS:
        src = cfg.source_field(f)
        if src is not None:
            out[f] = raw.get(src)
        else:
            out[f] = cfg.default(f)
    # Ground-truth labels travel alongside for offline evaluation only.
    for k in ("_label_fraud", "_label_pattern", "_label_ring"):
        if k in raw:
            out[k] = raw[k]
    return out
