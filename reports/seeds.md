# Seed sweep

Same pipeline on 5 independently simulated datasets (seeds 1 to 5). Mean and range across seeds.

| Queue | Fraud events caught | Fraud $ caught | Good customers touched |
|---|---|---|---|
| Static rules, one ticket per alert | 21% (17% to 26%) | 21% (12% to 27%) | 242 (238 to 251) |
| ML score, one ticket per alert | 70% (64% to 74%) | 84% (79% to 88%) | 144 (131 to 160) |
| ML score + linked cases | 88% (86% to 90%) | 89% (85% to 92%) | 217 (202 to 232) |
