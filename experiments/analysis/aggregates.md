# Full suite: Flat, Hierarch and Hierarch 50% (cost setting, 600 s limit)

User cost: Σ δ^k over the judgements, with the root counted as known context (the CSV also has the cost as recorded, without the root).

## Repaired within 600 s, and mean PAR2 (all runs)

| group | scenarios | Flat | Hierarch | Hierarch 50% | PAR2 Flat (s) | PAR2 Hierarch (s) | PAR2 Hierarch 50% (s) |
|---|---|---|---|---|---|---|---|
| all | 270 | 270 | 262 | 260 | 1.1 | 71.6 | 66.3 |
| bin <=5 | 90 | 90 | 90 | 90 | 0.7 | 0.8 | 0.8 |
| bin 6-10 | 90 | 90 | 90 | 90 | 0.5 | 21.8 | 18.8 |
| bin 11-15 | 90 | 90 | 82 | 80 | 2.1 | 192.2 | 179.3 |
| nurse | 90 | 90 | 83 | 80 | 1.8 | 165.2 | 192.0 |
| thesis | 90 | 90 | 89 | 90 | 1.0 | 45.6 | 4.6 |
| workforce | 90 | 90 | 90 | 90 | 0.5 | 3.9 | 2.3 |

## Mean user cost, over all runs (a timed-out run counts with its values when it was stopped, so where runs timed out these are lower bounds)

| group | n | Flat δ=2 | Hierarch δ=2 | Hierarch 50% δ=2 | Flat δ=4 | Hierarch δ=4 | Hierarch 50% δ=4 |
|---|---|---|---|---|---|---|---|
| all | 270 | 504 | 130 | 124 | 6164 | 260 | 247 |
| bin <=5 | 90 | 313 | 46 | 46 | 4979 | 92 | 92 |
| bin 6-10 | 90 | 571 | 136 | 130 | 6602 | 272 | 260 |
| bin 11-15 | 90 | 628 | 207 | 195 | 6910 | 415 | 390 |
| nurse | 90 | 218 | 103 | 99 | 2284 | 206 | 199 |
| thesis | 90 | 1013 | 173 | 160 | 10364 | 346 | 320 |
| workforce | 90 | 280 | 114 | 112 | 5843 | 227 | 224 |

## Mean steps, over all runs (a timed-out run counts with its values when it was stopped, so where runs timed out these are lower bounds)

Prune steps count actions; one prune step may prune several constraints or groups.

| group | n | Flat prune | Flat continue | Hierarch explore | commit | prune | backtrack | Hierarch 50% explore | commit | prune | backtrack |
|---|---|---|---|---|---|---|---|---|---|---|---|
| all | 270 | 11.5 | 12.5 | 270.1 | 125.3 | 73.9 | 122.3 | 75.5 | 34.1 | 16.4 | 31.6 |
| bin <=5 | 90 | 8.7 | 9.7 | 10.8 | 4.0 | 3.2 | 1.8 | 9.5 | 3.1 | 3.2 | 1.1 |
| bin 6-10 | 90 | 11.7 | 12.7 | 150.7 | 69.2 | 41.7 | 65.7 | 47.2 | 18.9 | 13.0 | 16.0 |
| bin 11-15 | 90 | 13.9 | 14.9 | 648.9 | 302.6 | 176.8 | 299.4 | 169.8 | 80.3 | 32.9 | 77.6 |
| nurse | 90 | 5.7 | 6.7 | 216.4 | 114.8 | 27.4 | 112.5 | 137.0 | 68.7 | 16.3 | 66.6 |
| thesis | 90 | 22.5 | 23.5 | 475.5 | 211.9 | 162.2 | 208.0 | 47.5 | 18.6 | 21.4 | 15.6 |
| workforce | 90 | 6.2 | 7.2 | 118.5 | 49.1 | 32.1 | 46.3 | 42.1 | 15.0 | 11.6 | 12.5 |

## Median user cost, over all runs (a timed-out run counts with its values when it was stopped, so where runs timed out these are lower bounds)

| group | n | Flat δ=2 | Hierarch δ=2 | Hierarch 50% δ=2 | Flat δ=4 | Hierarch δ=4 | Hierarch 50% δ=4 |
|---|---|---|---|---|---|---|---|
| all | 270 | 317 | 122 | 119 | 4664 | 244 | 238 |
| bin <=5 | 90 | 167 | 43 | 43 | 2628 | 86 | 86 |
| bin 6-10 | 90 | 308 | 126 | 123 | 5232 | 252 | 246 |
| bin 11-15 | 90 | 369 | 181 | 180 | 6980 | 362 | 360 |
| nurse | 90 | 210 | 106 | 99 | 2092 | 212 | 198 |
| thesis | 90 | 1076 | 187 | 178 | 9528 | 374 | 356 |
| workforce | 90 | 294 | 108 | 110 | 5780 | 216 | 220 |

## Median steps, over all runs (a timed-out run counts with its values when it was stopped, so where runs timed out these are lower bounds)

Prune steps count actions; one prune step may prune several constraints or groups.

| group | n | Flat prune | Flat continue | Hierarch explore | commit | prune | backtrack | Hierarch 50% explore | commit | prune | backtrack |
|---|---|---|---|---|---|---|---|---|---|---|---|
| all | 270 | 7.0 | 8.0 | 59.5 | 25.0 | 14.0 | 22.0 | 25.0 | 7.0 | 9.0 | 4.0 |
| bin <=5 | 90 | 5.0 | 6.0 | 10.0 | 3.0 | 3.0 | 0.0 | 9.0 | 3.0 | 3.0 | 0.0 |
| bin 6-10 | 90 | 6.0 | 7.0 | 86.5 | 39.0 | 19.0 | 37.0 | 28.0 | 8.0 | 11.0 | 5.0 |
| bin 11-15 | 90 | 11.0 | 12.0 | 351.0 | 161.0 | 80.0 | 158.5 | 82.5 | 31.0 | 24.0 | 29.0 |
| nurse | 90 | 5.0 | 6.0 | 77.5 | 36.5 | 11.5 | 35.0 | 40.5 | 14.0 | 9.5 | 11.0 |
| thesis | 90 | 23.0 | 24.0 | 110.5 | 55.0 | 46.0 | 48.0 | 25.0 | 6.0 | 15.0 | 2.5 |
| workforce | 90 | 6.0 | 7.0 | 40.0 | 16.0 | 9.5 | 12.5 | 18.5 | 6.0 | 5.0 | 3.0 |

## Mean user cost, over the scenarios all three methods repaired

| group | n | Flat δ=2 | Hierarch δ=2 | Hierarch 50% δ=2 | Flat δ=4 | Hierarch δ=4 | Hierarch 50% δ=4 |
|---|---|---|---|---|---|---|---|
| all | 258 | 506 | 129 | 122 | 6236 | 257 | 244 |
| bin <=5 | 90 | 313 | 46 | 46 | 4979 | 92 | 92 |
| bin 6-10 | 90 | 571 | 136 | 130 | 6602 | 272 | 260 |
| bin 11-15 | 78 | 655 | 215 | 200 | 7264 | 430 | 401 |
| nurse | 79 | 205 | 99 | 94 | 2181 | 197 | 188 |
| thesis | 89 | 1003 | 170 | 157 | 10233 | 341 | 314 |
| workforce | 90 | 280 | 114 | 112 | 5843 | 227 | 224 |

## Mean steps, over the scenarios all three methods repaired

Prune steps count actions; one prune step may prune several constraints or groups.

| group | n | Flat prune | Flat continue | Hierarch explore | commit | prune | backtrack | Hierarch 50% explore | commit | prune | backtrack |
|---|---|---|---|---|---|---|---|---|---|---|---|
| all | 258 | 11.5 | 12.5 | 257.6 | 117.7 | 71.5 | 114.6 | 72.8 | 32.9 | 15.8 | 30.3 |
| bin <=5 | 90 | 8.7 | 9.7 | 10.8 | 4.0 | 3.2 | 1.8 | 9.5 | 3.1 | 3.2 | 1.1 |
| bin 6-10 | 90 | 11.7 | 12.7 | 150.7 | 69.2 | 41.7 | 65.7 | 47.2 | 18.9 | 13.0 | 16.0 |
| bin 11-15 | 78 | 14.6 | 15.6 | 665.8 | 304.7 | 184.8 | 301.3 | 175.4 | 83.3 | 33.6 | 80.4 |
| nurse | 79 | 5.3 | 6.3 | 209.8 | 108.8 | 27.0 | 106.5 | 141.8 | 71.7 | 16.5 | 69.4 |
| thesis | 89 | 22.5 | 23.5 | 440.8 | 194.8 | 150.9 | 190.9 | 42.7 | 16.5 | 19.6 | 13.5 |
| workforce | 90 | 6.2 | 7.2 | 118.5 | 49.1 | 32.1 | 46.3 | 42.1 | 15.0 | 11.6 | 12.5 |

## Median user cost, over the scenarios all three methods repaired

| group | n | Flat δ=2 | Hierarch δ=2 | Hierarch 50% δ=2 | Flat δ=4 | Hierarch δ=4 | Hierarch 50% δ=4 |
|---|---|---|---|---|---|---|---|
| all | 258 | 317 | 122 | 116 | 5168 | 244 | 232 |
| bin <=5 | 90 | 167 | 43 | 43 | 2628 | 86 | 86 |
| bin 6-10 | 90 | 308 | 126 | 123 | 5232 | 252 | 246 |
| bin 11-15 | 78 | 418 | 184 | 181 | 7824 | 368 | 362 |
| nurse | 79 | 174 | 102 | 86 | 2020 | 204 | 172 |
| thesis | 89 | 1072 | 186 | 176 | 9500 | 372 | 352 |
| workforce | 90 | 294 | 108 | 110 | 5780 | 216 | 220 |

## Median steps, over the scenarios all three methods repaired

Prune steps count actions; one prune step may prune several constraints or groups.

| group | n | Flat prune | Flat continue | Hierarch explore | commit | prune | backtrack | Hierarch 50% explore | commit | prune | backtrack |
|---|---|---|---|---|---|---|---|---|---|---|---|
| all | 258 | 7.0 | 8.0 | 58.0 | 23.5 | 13.5 | 22.0 | 24.0 | 7.0 | 8.5 | 4.0 |
| bin <=5 | 90 | 5.0 | 6.0 | 10.0 | 3.0 | 3.0 | 0.0 | 9.0 | 3.0 | 3.0 | 0.0 |
| bin 6-10 | 90 | 6.0 | 7.0 | 86.5 | 39.0 | 19.0 | 37.0 | 28.0 | 8.0 | 11.0 | 5.0 |
| bin 11-15 | 78 | 11.0 | 12.0 | 368.5 | 167.0 | 92.5 | 163.5 | 82.5 | 31.0 | 25.0 | 29.0 |
| nurse | 79 | 5.0 | 6.0 | 58.0 | 25.0 | 11.0 | 22.0 | 34.0 | 12.0 | 7.0 | 9.0 |
| thesis | 89 | 23.0 | 24.0 | 109.0 | 53.0 | 45.0 | 46.0 | 25.0 | 6.0 | 15.0 | 2.0 |
| workforce | 90 | 6.0 | 7.0 | 40.0 | 16.0 | 9.5 | 12.5 | 18.5 | 6.0 | 5.0 | 3.0 |

## Mean judgements per level, over all runs (a timed-out run counts with its values when it was stopped, so where runs timed out these are lower bounds)

Level d: the groups at depth d (level 1: the children of the root). Constraints: the primitive constraints, the leaves, which sit at depth 2 to 5 depending on the instance. Flat judges primitive constraints only. Means only: they add up to the total.

| group | n | Flat constraints | Hierarch level 1 | 2 | 3 | 4 | constraints | total | Hierarch 50% level 1 | 2 | 3 | 4 | constraints | total |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| all | 270 | 63.9 | 2.1 | 7.5 | 11.2 | 2.7 | 41.4 | 64.9 | 2.1 | 7.6 | 10.9 | 2.7 | 38.6 | 61.9 |
| bin <=5 | 90 | 25.1 | 1.8 | 3.9 | 4.1 | 1.9 | 11.4 | 23.1 | 1.9 | 3.8 | 4.0 | 1.8 | 11.6 | 23.1 |
| bin 6-10 | 90 | 73.4 | 2.1 | 8.4 | 11.8 | 2.6 | 43.2 | 68.0 | 2.1 | 8.5 | 11.6 | 2.6 | 40.2 | 65.1 |
| bin 11-15 | 90 | 93.2 | 2.3 | 10.2 | 17.9 | 3.5 | 69.8 | 103.7 | 2.3 | 10.3 | 17.1 | 3.6 | 64.1 | 97.4 |
| nurse | 90 | 31.0 | 3.0 | 11.3 | 9.3 | 0.0 | 27.9 | 51.6 | 3.0 | 11.2 | 8.8 | 0.0 | 26.7 | 49.7 |
| thesis | 90 | 130.6 | 1.6 | 8.5 | 19.2 | 0.0 | 57.1 | 86.4 | 1.6 | 8.7 | 18.8 | 0.0 | 50.8 | 79.9 |
| workforce | 90 | 30.1 | 1.7 | 2.8 | 5.1 | 8.0 | 39.2 | 56.8 | 1.7 | 2.8 | 5.2 | 8.0 | 38.3 | 56.0 |

## Mean judgements per level, over the scenarios all three methods repaired

Level d: the groups at depth d (level 1: the children of the root). Constraints: the primitive constraints, the leaves, which sit at depth 2 to 5 depending on the instance. Flat judges primitive constraints only. Means only: they add up to the total.

| group | n | Flat constraints | Hierarch level 1 | 2 | 3 | 4 | constraints | total | Hierarch 50% level 1 | 2 | 3 | 4 | constraints | total |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| all | 258 | 63.8 | 2.0 | 7.3 | 11.0 | 2.8 | 41.2 | 64.3 | 2.1 | 7.3 | 10.7 | 2.8 | 38.2 | 61.0 |
| bin <=5 | 90 | 25.1 | 1.8 | 3.9 | 4.1 | 1.9 | 11.4 | 23.1 | 1.9 | 3.8 | 4.0 | 1.8 | 11.6 | 23.1 |
| bin 6-10 | 90 | 73.4 | 2.1 | 8.4 | 11.8 | 2.6 | 43.2 | 68.0 | 2.1 | 8.5 | 11.6 | 2.6 | 40.2 | 65.1 |
| bin 11-15 | 78 | 97.4 | 2.2 | 9.8 | 18.2 | 4.1 | 73.3 | 107.6 | 2.2 | 9.8 | 17.4 | 4.1 | 66.6 | 100.1 |
| nurse | 79 | 28.1 | 3.0 | 11.1 | 8.7 | 0.0 | 26.6 | 49.3 | 3.0 | 10.8 | 8.2 | 0.0 | 25.1 | 47.1 |
| thesis | 89 | 129.5 | 1.6 | 8.4 | 19.0 | 0.0 | 56.1 | 85.1 | 1.6 | 8.6 | 18.6 | 0.0 | 49.7 | 78.5 |
| workforce | 90 | 30.1 | 1.7 | 2.8 | 5.1 | 8.0 | 39.2 | 56.8 | 1.7 | 2.8 | 5.2 | 8.0 | 38.3 | 56.0 |

## Other numbers: against Flat, over the scenarios all three methods repaired (258)

|  | Hierarch | Hierarch 50% |
|---|---|---|
| scenarios where it costs less than Flat, δ=2 | 254 | 255 |
| scenarios where it costs less than Flat, δ=4 | 258 | 258 |
| Flat's mean cost divided by its mean cost, δ=2 | 3.9 | 4.1 |
| Flat's mean cost divided by its mean cost, δ=4 | 24.3 | 25.5 |
| its mean cost against Hierarch's, δ=2 |  | -5.0% |
| its mean cost against Hierarch's, δ=4 |  | -5.0% |
| scenarios where it makes fewer judgements than Flat | 87 | 89 |
| scenarios where it judges fewer primitive constraints than Flat | 153 | 157 |
| scenarios where it judges more primitive constraints than Flat | 101 | 90 |

## Other numbers: its mean primitive constraints judged against Flat's, over the scenarios all three methods repaired

| group | n | Hierarch | Hierarch 50% |
|---|---|---|---|
| all | 258 | -35% | -40% |
| bin <=5 | 90 | -55% | -54% |
| bin 6-10 | 90 | -41% | -45% |
| bin 11-15 | 78 | -25% | -32% |
| nurse | 79 | -5% | -11% |
| thesis | 89 | -57% | -62% |
| workforce | 90 | +30% | +27% |

## Other numbers: judgements (k counts the root as known context)

|  | Flat | Hierarch | Hierarch 50% |
|---|---|---|---|
| mean judgements, all runs | 63.9 | 64.9 | 61.9 |
| median judgements, all runs | 39 | 61 | 59.5 |
| mean judgements, common scenarios | 63.8 | 64.3 | 61.0 |
| median judgements, common scenarios | 37.5 | 61 | 58 |
| share of the judgements with k = 1, all runs | 18.2% | 100.0% | 100.0% |
| share of the judgements with k = 2, all runs | 22.9% | 0.0% | 0.0% |
| share of the judgements with k = 3, all runs | 39.8% | 0.0% | 0.0% |
| share of the judgements with k = 4, all runs | 16.7% | 0.0% | 0.0% |
| share of the judgements with k = 5, all runs | 2.3% | 0.0% | 0.0% |

Flat runs where continue = prune steps + 1: 270 of 270.

Timeouts (not repaired within 600 s):
- Flat: 0
- Hierarch: 8 (nurse 3/18, nurse 5/3, nurse 5/7, nurse 5/8, nurse 5/12, nurse 5/15, nurse 5/19, thesis 6/4)
- Hierarch 50%: 10 (nurse 5/0, nurse 5/3, nurse 5/5, nurse 5/7, nurse 5/8, nurse 5/11, nurse 5/12, nurse 5/14, nurse 5/15, nurse 5/19)
