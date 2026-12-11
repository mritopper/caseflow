# Evaluation report

Synthetic data, seed 7: 37,931 events across three lines of business.
Trained on days 1 to 42, evaluated on the last 18 days (11,417 events, 2.6% fraud).

Every queue gets the same investigator budget: 240 minutes a day (4,320 minutes over the test window). A ticket or the first alert in a case takes 15 minutes; each extra linked alert takes 5.

## Queue comparison at equal investigator time

| Queue | Units worked | Alerts reviewed | Fraud events caught | Fraud $ caught | $ caught per review hour | Fraud rings touched | Good customers touched |
|---|---|---|---|---|---|---|---|
| Static rules, one ticket per alert | 288 | 288 | 12% | 13% | $272 | 44% | 249 |
| ML score, one ticket per alert | 288 | 288 | 56% | 81% | $1,705 | 80% | 120 |
| ML score + linked cases | 198 | 468 | 92% | 90% | $1,887 | 86% | 179 |

Alerting at the top 5% of events produced 570 alerts, which linked into 297 cases (48% fewer items to open). Largest case: 25 alerts.

## Model quality (PR-AUC on the test window)

| Model | PR-AUC |
|---|---|
| Static rules | 0.116 |
| Champion: logistic regression (explainable) | 0.890 |
| Challenger: gradient-boosted trees | 0.936 |

The challenger scores higher. The champion stays in production for now because every score breaks down into plain-language reason codes that investigators see on each alert. See `product/roadmap.md` for the plan to close the gap.

## By line of business

| LOB | Test events | Fraud rate | PR-AUC champion | PR-AUC challenger | Precision at alert volume, model | Same, rules |
|---|---|---|---|---|---|---|
| digital_purchases | 6,220 | 1.9% | 0.936 | 0.960 | 37% | 20% |
| online_store | 4,285 | 3.3% | 0.884 | 0.928 | 59% | 7% |
| repair_claims | 912 | 3.8% | 0.720 | 0.849 | 53% | 13% |

## Champion weights (standardized)

| Feature | Weight |
|---|---|
| log_amount | +1.87 |
| log_account_age | -0.14 |
| new_account | +0.40 |
| new_device | +0.73 |
| addr_changed_48h | +0.54 |
| geo_mismatch | +0.42 |
| burst_count | +0.77 |
| log_accts_per_device | +0.79 |
| log_accts_per_payment | +0.69 |
| log_accts_per_address | -0.32 |
| lob=digital_purchases | +0.19 |
| lob=online_store | -0.48 |
| lob=repair_claims | +0.49 |

All numbers come from simulated data with planted fraud patterns. They show the method works end to end; they are not a claim about any real fraud program.
