# Native pilot summary

Each recorded pair passed the prefix and first-divergence checks. The two execution orders for one workload are repeated measures. The release clock counts scheduler steps.

Matched pairs: 32. Planned pairs: 32.

| KV blocks | Workload | Repeats | Focal TTFT Δ (ms) | Visible waiting TTFT Δ (request-ms) | Future TTFT Δ (request-ms) | All at-risk TTFT Δ (request-ms) |
| ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 256 | mooncake 0 | 2 | -892.47 | -760.84 | -498.39 | -1230.10 |
| 256 | mooncake 1 | 2 | -1116.80 | -639.30 | +2410.63 | +1824.34 |
| 256 | mooncake 2 | 2 | -17.88 | +367.53 | +4978.54 | +5354.46 |
| 256 | mooncake 3 | 2 | -148.65 | +478.31 | +673.01 | +1153.59 |
| 256 | synthetic 0 | 2 | -54.71 | -57.84 | -10.23 | -68.07 |
| 256 | synthetic 1 | 2 | -53.53 | -47.17 | -1.44 | -48.62 |
| 256 | synthetic 2 | 2 | -59.68 | -76.07 | -119.23 | -195.30 |
| 256 | synthetic 3 | 2 | -60.66 | -61.17 | +93.30 | +32.13 |
| 1024 | mooncake 0 | 2 | -117.06 | -110.86 | +3.42 | -115.02 |
| 1024 | mooncake 1 | 2 | -98.95 | -106.71 | +40.70 | -75.65 |
| 1024 | mooncake 2 | 2 | -138.11 | -209.05 | -100.11 | -311.36 |
| 1024 | mooncake 3 | 2 | -139.77 | -118.62 | -89.82 | -214.97 |
| 1024 | synthetic 0 | 2 | -61.72 | -56.62 | -113.52 | -170.13 |
| 1024 | synthetic 1 | 2 | -55.94 | -59.27 | -42.19 | -101.45 |
| 1024 | synthetic 2 | 2 | -57.21 | -52.18 | -26.49 | -78.67 |
| 1024 | synthetic 3 | 2 | -58.25 | -68.18 | +22.53 | -45.64 |

Allocation-matched repeated controls: 16 of 16.
These comparisons use the baseline policy in both execution orders. They measure replay variability under the pilot's release calendar.
