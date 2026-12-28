# Hosted suite watchdogs

A hosted shard already times verification of its shared compiler, including
`check-library`. [The gate](../tools/check.sh) uses this successful step to
estimate how fast that shard runs. In 29 first attempts below, all six
timeouts occurred when verification took over 24 seconds. No passing sample
took that long to verify.

At the [hosted scale](../.github/workflows/check.yml) of four, allow three
times the estimated suite duration. Estimate it by multiplying verification
time (rounded up to milliseconds) by the median passing suite/verification
ratio (rounded up to 53 for `std-cow`, 97 for `checked-units`). The margin
covers the roughly twofold observed spread in runner speed with room for
load to change after verification. Round the deadline up to seconds.

`VALVALIA_GATE_WATCHDOG_SCALE` (1–99, default 1) scales the estimate by
`scale / 4` before the final rounding. Keep at least the ordinary budgets of
600 and 900 seconds times the scale. Local bootstrap, handoff and nonpositive
clock deltas get those ordinary budgets. A refused compiler stops the gate.
Inner limits, ten-second kill grace and the hosted job limit still apply.

## Calibration

Use the `ok bootstrap` and `ok SUITE` times in seconds from the same
`gate-shard` job in attempt 1 of each check run. Divide each suite time by
its paired verification time, sort by ratio within each suite and take the
middle value (mean of the middle two for an even count). The 11 and 12
passing samples give 52.087 and 96.103 respectively. Status 124 only gives
a lower bound. Exclude timeouts and missing observations. Refresh the pairs
when the suites or verification work change. The gate reads no historical
logs at run time.

| Check run | Shard 7 verify | std-cow | Shard 12 verify | checked-units |
| --- | ---: | ---: | ---: | ---: |
| 52249499103 | 22.168 | 1126.164 | 15.517 | 1389.912 |
| 52259136882 | 17.240 | 850.298 | 22.640 | 2174.131 |
| 52262141196 | 22.110 | 1114.175 | 13.059 | 1089.624 |
| 52272232757 | 20.805 | 1131.309 | 12.247 | 1156.555 |
| 52275596307 | 12.692 | 731.076 | 20.842 | 2004.485 |
| 52280497558 | 24.417 | timeout | 16.088 | 1600.522 |
| 52294885338 | 16.674 | 925.791 | 20.939 | 2085.690 |
| 52300587868 | 24.679 | timeout | 16.789 | 1587.652 |
| 52306856035 | 14.231 | 741.245 | 24.537 | timeout |
| 52311179893 | 24.118 | timeout | 16.056 | 1570.776 |
| 52316861253 | 14.235 | 713.558 | 14.034 | 1248.279 |
| 52323070175 | 14.230 | 730.229 | 24.051 | timeout |
| 52327059458 | 24.552 | timeout | 16.105 | 1582.765 |
| 52333527013 | 12.392 | 700.678 | 12.355 | 1245.650 |
| 52337826045 | 16.333 | 915.742 | – | – |

Run `bash tools/bootstrap-shared-test.sh` to check the deadlines on a
synthetic clock, including a failing suite. Run `bash tools/gate-plan-test.sh`
to check the shard partition.
