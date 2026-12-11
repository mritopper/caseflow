# Caseflow

**ML-assisted case management for fraud and risk teams.** Live demo: **[mritopper.github.io/caseflow](https://mritopper.github.io/caseflow/)**

![Investigator queue](docs/screenshot.png)

Fraud teams in different lines of business usually work separate alert queues, one ticket per alert, ranked by static rules. A fraud ring that hits online orders and digital purchases from six accounts shows up as twenty unrelated tickets in two queues. Caseflow is a working prototype of the platform fix:

1. **One schema, many lines of business.** Each line of business (LOB) maps its raw feed onto a shared schema with a single config file ([`lobs/`](lobs)).
2. **Explainable risk scoring.** Every event gets a score from a logistic-regression model whose output breaks down into plain-language reasons ("Device used by 6 accounts", "Address changed 3h before the order"). A gradient-boosted challenger is reported side by side.
3. **Entity-linked cases.** Alerts that share a device, payment method, or address are merged into one case, across LOBs, with a guard against widely shared entities such as a store-pickup address.
4. **A queue built for investigator time.** Cases are ordered by expected loss per minute of review, tiered P1 to P3 with SLAs set per LOB, and come with a summary and a suggested next step. Decisions are captured as labels for retraining.
5. **Automated user acceptance testing for onboarding.** A new LOB goes live only when 10 acceptance checks pass: mapping complete, fields populated, IDs unique, timestamps valid, every event scored, precision beating the rules baseline, SLAs assigned, case size bounded, and no raw identifiers in the UI export. The checks run in CI on every push.

In the demo, Online Store and Digital purchases are live, and Repair claims is being onboarded through config only.

## Results (synthetic data)

Same investigator budget for every setup: 4 review hours a day over an 18-day evaluation window. Averages across five independently simulated datasets ([`reports/seeds.md`](reports/seeds.md)):

| Setup | Fraud events caught | Fraud $ caught | Good customers touched |
|---|---|---|---|
| Static rules, one ticket per alert | 21% | 21% | 242 |
| ML score, one ticket per alert | 70% | 84% | 144 |
| ML score + linked cases | **88%** | **89%** | 217 |

Linking lets investigators clear more alerts in the same time, so it catches the most fraud. It also touches more good customers than ML tickets alone, because more alerts get reviewed; both ML setups touch fewer than static rules. That trade-off is a policy choice for each LOB owner and is discussed in the [PRD](product/PRD.md). Full single-run report: [`reports/eval.md`](reports/eval.md). Acceptance results: [`reports/uat.md`](reports/uat.md).

**About the data.** Everything is simulated ([`caseflow/simulate.py`](caseflow/simulate.py)) with planted fraud patterns: account takeover, fraud rings that span lines of business, and repair-claim abuse. Legitimate traffic carries the same signals at lower rates (new phones, travel, gifts, families sharing an address). The numbers show the method working end to end; they are not a claim about any real fraud program. No real customer data is used.

## Product docs

- [PRD](product/PRD.md): problem, users, requirements, rollout and migration plan, risks
- [Metrics](product/metrics.md): north star, metric tree, guardrails, adoption
- [Roadmap](product/roadmap.md): now, next, later

## Run it

```bash
python -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m caseflow build                  # simulate, score, build cases, export UI data, write reports
.venv/bin/python -m caseflow uat --lob repair_claims # acceptance checks for one line of business
.venv/bin/python -m caseflow sweep --seeds 5         # repeat the evaluation on new simulated data
.venv/bin/python -m pytest -q                        # 13 tests
python3 -m http.server 8000 --directory docs         # open http://localhost:8000
```

## Layout

```
caseflow/
  simulate.py   synthetic events for three lines of business, with planted fraud
  config.py     canonical schema and LOB config loading
  features.py   canonical mapping, causal cross-LOB entity features, reason text
  model.py      rules baseline, explainable champion, GBM challenger
  cases.py      entity linking, priority, routing, review-time model
  pipeline.py   end-to-end run and queue evaluation at equal investigator time
  uat.py        automated acceptance checks per LOB
  export.py     masked JSON for the investigator UI
lobs/           one YAML file per line of business
docs/           static investigator UI (GitHub Pages)
product/        PRD, metrics, roadmap
reports/        generated evaluation and acceptance reports
```

## License

MIT
