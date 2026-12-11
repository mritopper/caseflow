# Roadmap

## Now (built in this prototype)
- Canonical schema with config-driven LOB onboarding
- Explainable risk score with plain-language reason codes; GBM challenger reported side by side
- Entity-linked cases with a degree cap on shared entities
- Queue ordered by expected loss per review minute, P1 to P3 tiers, SLA per LOB
- Investigator UI: summary, reasons, suggested next step, decisions exported as labels
- Automated acceptance suite (10 checks per LOB) gating go-live, run in CI

## Next (one to two quarters)
| Item | Why | Measure of success |
|---|---|---|
| Retrain loop from investigator decisions | Labels from the queue are the best signal the platform has | PR-AUC lift per retrain, label coverage |
| Close the champion vs challenger gap | Challenger PR-AUC is about 0.05 higher | Monotonic GBM with SHAP-based reason codes that investigators rate as clear |
| Case actions: split, merge, reassign, with audit log | Linking will sometimes be wrong; investigators need to fix it | Share of cases split or merged; time to fix |
| Monitoring: drift and precision by LOB | Fraud adapts; owners need early warning | Time from drift to owner alert |
| Random audit sample of unalerted events | Labels only from reviewed cases are biased | Estimated miss rate with confidence interval |

## Later
| Item | Notes |
|---|---|
| GenAI case summary and investigator assistant | Summaries must cite the alerts they draw on; evaluated against investigator-written summaries before launch; no automated actions |
| Cross-region linking with regional data rules | Needs legal and privacy review per region |
| Self-serve onboarding portal | LOB teams submit a mapping, see acceptance results, and request sign-off without engineering time |
| Policy simulation | Let LOB owners test a threshold or SLA change against last month's cases before shipping it |

## Not planned
- Automated blocking or account actions without a person deciding.
