# Recorded descriptive summaries

Runtime is completed algorithm calls, including unknown outcomes, in seconds. Quality statistics use valid schedules only. No process timeout is treated as zero runtime or zero coverage.

| Size | Regime | Algorithm | Completed / attempts | Valid schedules | Time min / median / p95 / max (s) | Coverage mean / median (%) | Retention mean / median (%) | Coverage / retention proof rate (%) | Unknown overall | External cancellations | Validation failures |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| large | constrained | fresh | 12/12 | 2 | 4.508 / 5.006 / 5.009 / 5.009 | 81.75 / 81.75 | 5.00 / 5.00 | 16.7 / — | 10 | 0 | 0 |
| large | constrained | greedy | 12/12 | 12 | 5.861 / 6.313 / 7.204 / 7.276 | 84.72 / 85.47 | 5.66 / 5.80 | — / — | 0 | 0 | 0 |
| large | constrained | recovery | 12/12 | 12 | 2.504 / 2.978 / 3.032 / 3.044 | 81.52 / 84.78 | 93.11 / 96.50 | 0.0 / 0.0 | 0 | 0 | 0 |
| large | easy | fresh | 18/18 | 0 | 4.486 / 4.785 / 5.276 / 5.337 | — / — | — / — | 0.0 / — | 18 | 0 | 0 |
| large | easy | greedy | 18/18 | 18 | 2.782 / 3.115 / 3.784 / 4.064 | 100.00 / 100.00 | 3.34 / 3.08 | — / — | 0 | 0 | 0 |
| large | easy | recovery | 18/18 | 18 | 3.911 / 4.059 / 4.545 / 4.633 | 94.70 / 96.80 | 94.70 / 96.80 | 0.0 / 0.0 | 0 | 0 | 0 |
| medium | constrained | fresh | 12/12 | 12 | 0.135 / 0.164 / 0.175 / 0.176 | 82.87 / 83.02 | 38.95 / 27.09 | 100.0 / — | 0 | 0 | 0 |
| medium | constrained | greedy | 12/12 | 12 | 0.252 / 0.282 / 0.347 / 0.374 | 79.66 / 79.62 | 19.61 / 20.16 | — / — | 0 | 0 | 0 |
| medium | constrained | recovery | 12/12 | 12 | 0.305 / 0.426 / 0.500 / 0.513 | 82.87 / 83.02 | 92.11 / 95.11 | 100.0 / 100.0 | 0 | 0 | 0 |
| medium | easy | fresh | 18/18 | 18 | 0.427 / 0.541 / 0.645 / 0.668 | 100.00 / 100.00 | 28.51 / 13.43 | 100.0 / — | 0 | 0 | 0 |
| medium | easy | greedy | 18/18 | 18 | 0.113 / 0.146 / 0.171 / 0.192 | 100.00 / 100.00 | 12.45 / 12.13 | — / — | 0 | 0 | 0 |
| medium | easy | recovery | 18/18 | 18 | 0.944 / 1.187 / 1.476 / 1.764 | 100.00 / 100.00 | 93.12 / 95.90 | 100.0 / 100.0 | 0 | 0 | 0 |
| small | constrained | fresh | 12/12 | 12 | 0.007 / 0.009 / 0.014 / 0.014 | 78.68 / 76.99 | 72.67 / 70.45 | 100.0 / — | 0 | 0 | 0 |
| small | constrained | greedy | 12/12 | 12 | 0.004 / 0.005 / 0.007 / 0.007 | 77.38 / 75.86 | 47.84 / 50.00 | — / — | 0 | 0 | 0 |
| small | constrained | recovery | 12/12 | 12 | 0.015 / 0.018 / 0.026 / 0.030 | 78.68 / 76.99 | 89.88 / 88.64 | 100.0 / 100.0 | 0 | 0 | 0 |
| small | easy | fresh | 18/18 | 18 | 0.014 / 0.018 / 0.022 / 0.028 | 100.00 / 100.00 | 57.61 / 50.00 | 100.0 / — | 0 | 0 | 0 |
| small | easy | greedy | 18/18 | 18 | 0.002 / 0.003 / 0.004 / 0.005 | 100.00 / 100.00 | 11.53 / 9.38 | — / — | 0 | 0 | 0 |
| small | easy | recovery | 18/18 | 18 | 0.032 / 0.036 / 0.045 / 0.047 | 100.00 / 100.00 | 90.13 / 92.59 | 100.0 / 100.0 | 0 | 0 | 0 |

p95: type 7, interpolation at `(n-1)*0.95`. Retention above is descriptive for available schedules; use the matched comparisons below to compare stability. Proof rates use completed calls (including unknown outcomes); greedy proof rates are not applicable.

| Size | Baseline | Both valid / attempted pairs | Recovery coverage wins / ties / losses | Equal-coverage pairs | Retention wins / ties / losses | Mean retention baseline → recovery (%) at equal coverage |
| --- | --- | --- | --- | --- | --- | --- |
| large | fresh | 2/30 | 0 / 0 / 2 | 0 | 0 / 0 / 0 | — |
| large | greedy | 30/30 | 5 / 3 / 22 | 3 | 3 / 0 / 0 | 3.28 → 100.00 |
| medium | fresh | 30/30 | 0 / 30 / 0 | 30 | 25 / 5 / 0 | 32.69 → 92.72 |
| medium | greedy | 30/30 | 12 / 18 / 0 | 18 | 18 / 0 / 0 | 12.45 → 93.12 |
| small | fresh | 30/30 | 0 / 30 / 0 | 30 | 24 / 6 / 0 | 63.64 → 90.03 |
| small | greedy | 30/30 | 5 / 25 / 0 | 25 | 25 / 0 / 0 | 21.98 → 90.18 |

Unavailable solutions are not counted as a coverage win or loss. A retention win requires equal filled-position counts and two independently valid schedules.
