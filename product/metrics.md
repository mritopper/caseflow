# Metrics

## North star

**Fraud dollars caught per investigator hour**, held to a guardrail on good customers touched.

Why this one: it moves only when the platform helps investigators spend their time on the right work. Raw "fraud caught" can be bought with more headcount; precision alone can be bought by reviewing less.

## Metric tree

```
Fraud $ caught per investigator hour
├── Detection quality
│   ├── PR-AUC by LOB (model)                      weekly, per model version
│   ├── Precision at alert volume vs static rules  acceptance gate: at least 1.2x
│   └── Score drift by LOB                         daily, alert the owner on shift
├── Queue efficiency
│   ├── Alerts per case (linking)                  higher = fewer items to open
│   ├── Minutes per decision                       from case open to decision
│   └── SLA adherence by tier and LOB              target 95%+ for P1
├── Decision quality
│   ├── Overturn rate (QA re-review)               sampled 5% of decisions
│   └── Label coverage                             share of cases with a recorded decision
└── Guardrails
    ├── Good customers touched per 1,000 orders    must not exceed the rules baseline
    ├── Largest case size                          acceptance gate: 40 alerts
    └── Raw identifiers exposed in UI              must be zero
```

## Platform adoption

| Metric | Why it matters |
|---|---|
| Lines of business live | Platform reach |
| Days from first config to go-live | Onboarding cost; the acceptance suite should make this days, not months |
| Acceptance checks passing on every build | Catches mapping or model changes that would break a live LOB |
| Investigator satisfaction (quarterly pulse, 1 to 5) and top themes from comments | Developer and user experience; feeds the backlog |

## How the prototype measures these

`python -m caseflow build` writes `reports/eval.md` (queue comparison, PR-AUC, by-LOB precision) and `reports/uat.md` (acceptance checks). `python -m caseflow sweep` repeats the evaluation on independently simulated datasets so a single lucky seed cannot carry the result.
