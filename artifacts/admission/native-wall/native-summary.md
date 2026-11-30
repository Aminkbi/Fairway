# Native pilot summary

Each recorded pair passed the prefix and first-divergence checks. The two execution orders for one workload are repeated measures. Post-branch offered deadlines follow the same 20 ms per planned step calendar in both arms.

Matched pairs: 32. Planned pairs: 32.

- 1024 control repeats differ in allocation × 7
- 256 control repeats differ in allocation × 8

| KV blocks | Workload | Repeats | Focal TTFT Δ (ms) | Visible waiting TTFT Δ (request-ms) | Future TTFT Δ (request-ms) | All at-risk TTFT Δ (request-ms) |
| ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 256 | mooncake 0 | 2 | -1022.05 | -1006.59 | +847.22 | -170.12 |
| 256 | mooncake 1 | 2 | -1309.54 | -1415.39 | +751.02 | -659.63 |
| 256 | mooncake 2 | 2 | -192.44 | -200.39 | -2002.78 | -2241.98 |
| 256 | mooncake 3 | 2 | -138.37 | +245.93 | +1008.43 | +1251.84 |
| 256 | synthetic 0 | 2 | -62.55 | -56.90 | +684.67 | +627.77 |
| 256 | synthetic 1 | 2 | -67.94 | -75.35 | +7.06 | -68.28 |
| 256 | synthetic 2 | 2 | -58.52 | -59.27 | +199.70 | +140.43 |
| 256 | synthetic 3 | 2 | -62.17 | -54.34 | +194.81 | +140.46 |
| 1024 | mooncake 0 | 2 | -113.31 | -86.06 | +77.40 | -12.41 |
| 1024 | mooncake 1 | 2 | -112.41 | -175.48 | -257.99 | -458.65 |
| 1024 | mooncake 2 | 2 | -97.02 | -96.36 | -86.70 | -184.63 |
| 1024 | mooncake 3 | 2 | -83.63 | +116.15 | +111.43 | +255.12 |
| 1024 | synthetic 0 | 2 | -58.98 | -57.80 | +209.81 | +152.01 |
| 1024 | synthetic 1 | 2 | -60.00 | -49.36 | +145.89 | +96.53 |
| 1024 | synthetic 2 | 2 | -63.63 | -62.55 | -102.40 | -164.95 |
| 1024 | synthetic 3 | 2 | -56.95 | -63.90 | -5.85 | -69.76 |

Allocation-matched repeated controls: 1 of 16.
These comparisons use the baseline policy in both execution orders. They measure replay variability under the pilot's release calendar.
