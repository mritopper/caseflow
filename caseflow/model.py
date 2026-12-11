"""Risk scoring: a rules baseline, an explainable champion, and a challenger.

* Rules baseline: the static per-LOB rules most fraud teams start with.
* Champion: logistic regression on standardized features. Each score breaks
  down into per-feature contributions, which become investigator reason codes.
* Challenger: gradient-boosted trees. Reported side by side so the team can
  decide whether extra accuracy is worth losing per-case explanations.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score

from .features import FEATURES, REASON_TEXT


def rules_score(e: dict, amount_p97: dict[str, float]) -> float:
    """Status-quo static rules. Returns the number of rules hit (0 to 4)."""
    hits = 0
    if (e["amount"] or 0) > amount_p97[e["lob"]]:
        hits += 1
    if (e["device_age_days"] or 999) < 2 and (e["addr_change_hours"] or 9999) < 24:
        hits += 1
    if (e["burst_count"] or 0) >= 4:
        hits += 1
    if e["lob"] == "repair_claims" and (e["burst_count"] or 0) >= 2:
        hits += 1
    return float(hits)


@dataclass
class Scorer:
    lobs: list[str]
    mean: np.ndarray
    std: np.ndarray
    champion: LogisticRegression
    challenger: HistGradientBoostingClassifier

    @property
    def columns(self) -> list[str]:
        return FEATURES + [f"lob={lob}" for lob in self.lobs]

    def _z(self, X: np.ndarray) -> np.ndarray:
        return (X - self.mean) / self.std

    def score(self, X: np.ndarray) -> np.ndarray:
        return self.champion.predict_proba(self._z(X))[:, 1]

    def score_challenger(self, X: np.ndarray) -> np.ndarray:
        return self.challenger.predict_proba(X)[:, 1]

    def contributions(self, x: np.ndarray) -> np.ndarray:
        """Per-feature contribution to the log-odds for one row."""
        return self.champion.coef_[0] * self._z(x.reshape(1, -1))[0]

    def reasons(self, e: dict, x: np.ndarray, k: int = 3) -> list[str]:
        contrib = self.contributions(x)[: len(FEATURES)]
        order = np.argsort(-contrib)
        out = []
        for j in order[:k]:
            if contrib[j] <= 0.15:
                break
            out.append(REASON_TEXT[FEATURES[j]](e))
        return out

    def coefficients(self) -> list[dict]:
        return [{"feature": c, "weight": round(float(w), 3)}
                for c, w in zip(self.columns, self.champion.coef_[0])]


def train(X: np.ndarray, y: np.ndarray, lobs: list[str], seed: int = 7) -> Scorer:
    mean = X.mean(axis=0)
    std = X.std(axis=0)
    std[std == 0] = 1.0
    champ = LogisticRegression(alpha=2.0, max_iter=2000)
    champ.fit((X - mean) / std, y)
    chall = HistGradientBoostingClassifier(max_iter=200, learning_rate=0.08,
                                           random_state=seed)
    chall.fit(X, y)
    return Scorer(lobs=lobs, mean=mean, std=std, champion=champ, challenger=chall)


def pr_auc(y: np.ndarray, s: np.ndarray) -> float:
    return float(average_precision_score(y, s))
