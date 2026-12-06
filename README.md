# Undervisited Radar

[![make.fun](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4.svg)](https://make.fun/c/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)
[![rank](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/mrjopi/mf-undervisited-radar/rank.svg)](https://make.fun/c/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)
[![reward](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/mrjopi/mf-undervisited-radar/reward.svg)](https://make.fun/c/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)

Entry for the make.fun bounty **Undervisited Radar: Rank the Next Roblox
Breakout** — an offline program that reads one JSON snapshot of Roblox game
records from `/input/<id>.in` and writes a ranked shortlist of the games
under 25,000 total visits most likely to pass 100,000 visits within the
next 30 days to `/output/<id>.out`.

## How it ranks

1. **Robust features, not raw counts.** Leading zeros are pre-release days
   and are dropped. Daily counts are winsorized at 3x the median, so a
   one-day spike (flat for 12 days, then 10,853 visits) cannot inflate a
   game's level or trend — that exact trap fills the top of a naive
   last-3-days ranking and none of those games break out.
2. **Genuine momentum.** Level = median of the last 7 active days.
   Growth = log-linear slope over the winsorized series, plus first-half
   and second-half slopes separately. Growth that persists across both
   halves is real: on the practice data the correlation between
   first-half and second-half slope is 0.62 overall and 0.84 for
   breakouts, while non-breakouts sit at ~0.00.
3. **Staying power.** Favorites share and session length are the
   simulation's noisy signal for how long growth lasts — decisive for
   brand-new launches with only 3–4 days of history.
4. **Two rankers, blended.** A logistic model fitted on the 12 public
   practice snapshots (2,325 eligible games, 68 breakouts) and an
   independent 30-day projection from the robust level at the capped
   growth rate (15%/day), blended 70/30 by rank position.
5. **Adaptive list length.** The platform drift (mean last-day / mean
   first-day visits over all games) separates the week kinds cleanly:
   no-breakout ≤ 1.05, quiet ≤ 1.30, normal ≤ 1.70, viral above. A
   no-breakout week is answered with an empty list — the only answer
   that scores there — and quiet/normal/viral weeks take at most 4/7/10
   picks, matching how many games break out. A self-check gate drops any
   id that is not an eligible game in the snapshot.

## Validation (honest, leave-one-snapshot-out)

Fitted on 11 practice snapshots, tested on the 12th, repeated for all 12:

- Mean DCG **0.56**; pass at bar 0.4 on **7/12**, at 0.2 on **10/12**,
  at 0.6 on **7/12**; the 3 no-breakout weeks are all answered empty
  (score 1.0 each).
- Local grade with the kit's own checker on the final program (trained
  on all 12): ex1 **1.00**, p03 **0.64**, p07 **0.64**, p08 **0.79**,
  p09 **0.79**, p10–p12 **1.00** — 7 of 13 cases pass, 60/100 dev points.
  Quiet weeks (2–3 breakouts among ~200 eligible games) remain the hard
  case: p01/p02 score 0.00.

## Run

```sh
python3 main.py            # reads /input/*.in, writes /output/*.out
```

Standard library only. No network, no randomness, deterministic
(ties break by game id). Runs in ~0.05 s per snapshot, far inside the
2 s cap.

## License

MIT — see [LICENSE](LICENSE).
