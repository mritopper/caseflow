# PRD: Caseflow, ML-assisted case management for fraud and risk

Status: prototype built, evaluated on synthetic data
Author: Mridhula Srinivasan

## 1. Problem

Fraud teams in different lines of business (online orders, digital purchases, repair and warranty claims) each run their own alert queues. Three problems follow:

1. **One alert, one ticket.** A fraud ring that places 20 orders across 6 accounts shows up as 20 separate tickets, often in two or three different queues. Investigators rebuild the links by hand, or never see them.
2. **Static rules drive the queue.** Rules such as "order over the 97th percentile" or "new device plus new address" are easy to explain but noisy. Investigators spend most of their time clearing good customers, and those customers feel the friction (held orders, verification calls).
3. **Every new line of business is a custom build.** Each team that wants case management negotiates its own data feed, its own queue, and its own testing. Onboarding takes months and quality varies.

## 2. Users

| User | Job to be done | What they need from the platform |
|---|---|---|
| Fraud investigator | Decide quickly and correctly on each case | The whole picture in one case, plain-language reasons, a suggested next step, an SLA |
| Investigation lead | Hit SLAs with a fixed team | A queue ordered by value per minute, workload by queue, decisions that feed back into models |
| LOB fraud strategy owner | Cut losses without hurting good customers | Loss caught, good-customer friction, and precision for their line of business |
| Data scientist | Ship better models safely | One schema across LOBs, labeled outcomes, champion and challenger comparison |
| Platform engineer | Onboard new LOBs without custom work | Config-driven mapping and an automated acceptance suite |

## 3. Goals and non-goals

Goals
- Catch more fraud with the same investigator hours.
- Touch fewer good customers than the static-rules queue.
- Onboard a new line of business with a config file and an automated acceptance run, not a project.
- Explain every score in plain language.

Non-goals (this phase)
- Real-time blocking decisions at checkout. Caseflow works the post-alert queue.
- Replacing LOB-specific rules. Rules stay as inputs and as a fallback.
- Automated adverse actions. A person decides every case.

## 4. Requirements

### Must have
| ID | Requirement | How the prototype meets it |
|---|---|---|
| R1 | Map each LOB's raw events onto one canonical schema | `lobs/*.yaml` mapping, `caseflow/config.py` |
| R2 | Score every event with a calibrated, explainable model | Logistic regression champion with per-feature reason codes |
| R3 | Link alerts that share a device, payment method, or address into one case | Union-find over shared entities, `caseflow/cases.py` |
| R4 | Guard against runaway cases from widely shared entities | Entities used by more than 25 accounts are not used for linking |
| R5 | Prioritize by expected loss per minute of review, with SLA by tier and LOB | P1 to P3 tiers, SLA hours set per LOB in config |
| R6 | Give investigators a summary, reasons, and a suggested next step | Generated case narrative and playbook in the UI |
| R7 | Capture decisions as labels for retraining | Decisions stored per case and exportable as JSON |
| R8 | Block go-live of a new LOB until acceptance checks pass | `caseflow/uat.py`, 10 checks per LOB, run in CI |
| R9 | Never expose raw customer identifiers in the investigator UI export | Masked identifiers, verified by an acceptance check |

### Should have (next)
- Model monitoring: score drift and precision by LOB, alerting the owner when either moves.
- Case reassignment and merge or split by investigators, with an audit log.
- GenAI case summary with source citations to the underlying alerts (see roadmap).

## 5. Success metrics

North star: **fraud dollars caught per investigator hour**, with a guardrail on good customers touched. Full metric tree in `metrics.md`.

Prototype results on synthetic data (five simulated datasets, same 4 review hours per day):

| Setup | Fraud events caught | Fraud $ caught | Good customers touched |
|---|---|---|---|
| Static rules, one ticket per alert | 21% | 21% | 242 |
| ML score, one ticket per alert | 70% | 84% | 144 |
| ML score + linked cases | 88% | 89% | 217 |

Reading the trade-off: linked cases let investigators clear more alerts in the same time, so they catch the most fraud. They also touch more good customers than ML tickets alone, because more alerts get reviewed. Both ML setups touch fewer good customers than static rules. The launch decision is a policy choice for each LOB owner: a minimum expected-loss threshold for opening a case would trade some recall back for less friction.

## 6. Rollout and migration

1. **Shadow (2 weeks per LOB).** Caseflow scores and builds cases next to the existing queue. Investigators keep working the old queue. Compare what each would have caught.
2. **Assisted (4 weeks).** Investigators work Caseflow cases; the old queue stays available. Track time per decision, SLA adherence, and overturn rate.
3. **Primary.** Caseflow becomes the queue of record. The old queue is retired after a two-week overlap with no SLA misses.
4. **Next LOB.** Repeat with the acceptance suite as the entry gate. Repair claims is the first LOB onboarded through config only.

User acceptance testing at each stage: the automated suite covers data and model checks. A scripted session with 3 to 5 investigators per LOB covers the workflow (can they reach a correct decision on 20 seeded cases within the SLA).

## 7. Risks and open questions

| Risk | Mitigation |
|---|---|
| Linking merges unrelated customers (families, shared addresses) | Degree cap on shared entities; investigators can split cases; merge rules reviewed per LOB |
| Explainable model leaves accuracy on the table (challenger PR-AUC is higher) | Run the challenger in shadow; explore monotonic GBM with SHAP reasons before switching |
| Labels are biased toward what was reviewed | Random audit sample of unalerted events each week |
| Privacy: investigators see more linked data than before | Masked identifiers by default, reveal on demand with audit logging |
| Different SLAs and policies by LOB and region | SLA and thresholds live in each LOB config, owned by that LOB |

Open questions
- Which LOB owners must sign off on cross-LOB cases, and who owns the decision?
- What regional data rules limit linking across regions?
- What review-time budget per case do investigators actually see today? (The prototype assumes 15 minutes plus 5 per linked alert.)
