# Undervisited Radar — Rank the Next Roblox Breakout

[![make.fun](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4.svg)](https://make.fun/c/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)
[![Rank](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/mrjopi/mf-undervisited-radar/rank.svg)](https://make.fun/c/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)
[![Reward](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/mrjopi/mf-undervisited-radar/reward.svg)](https://make.fun/c/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)

Entry for the make.fun bounty
`u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4` ($500 pool).

## What it does

`main.py` (Python 3.13, standard library only) reads one snapshot of Roblox
game records from `/input/<id>.in` and writes a ranked shortlist of at most
10 game ids to `/output/<id>.out`. Only games under 25,000 total visits are
ever listed. The program picks the games most likely to pass 100,000 visits
within the 30 days after the snapshot.

## How it ranks

Every eligible game is turned into a handful of features from its 14 daily
visit counts (oldest first):

- the counts are winsorized at three times their median and leading zeros
  are dropped, so days before release and one-day spikes cannot inflate a
  game's level or trend;
- level is the median of the last seven active days;
- growth is the log-linear slope over the active days, with the first-half
  and second-half slopes kept separate, so growth that fades halfway is
  scored below growth that holds;
- quality is the share of visits that became favorites together with the
  average session length — the snapshot's noisy signal for staying power;
- reach is a thirty-day projection (daily level grown at the capped fitted
  slope) divided by the visits still needed to reach 100,000.

A small logistic model fitted on the kit's twelve public practice snapshots
turns those features into a breakout probability. The weights were fitted
fresh for this entry and checked two honest ways: leave-one-snapshot-out
scoring, and a temporal holdout that fits on the first seven days only.
Only features that helped on holdout are kept.

The platform's own drift — the median log-slope across the established
games — tells the program what kind of week the snapshot is. Viral weeks
drift up, quiet weeks drift down, and weeks where nothing broke out drift
down hardest, so the three kinds separate cleanly. The list length adapts
to that drift, and on a no-breakout week the program returns an empty
list: any pick on such a week scores zero, while an empty list scores one.

A final self-check drops any id that is ineligible, duplicated, or not in
the snapshot, so the answer can never fail on format.

## Validation

Leave-one-snapshot-out (fit on 11 practice snapshots, test on the 12th,
all 12 rotations), 9-feature logistic model: mean DCG **0.665**, **11 of
12** snapshots at or above the 0.4 bar. Temporal holdout (features from
the first 7 days only): mean DCG 0.546, 8 of 12. A rank blend with the
30-day projection and a minimum-probability floor were both tested and
rejected — neither helped on holdout.

Local grade of the final program with the kit's own checker (in-sample
on the public examples): ex1 **1.00**, p01 **0.469**, p03 **0.765**,
p05 **0.637**, p07 **0.523**, p08 **0.782**, p09 **0.699**,
p10–p12 **1.00** (empty list on no-breakout weeks) — **12 of 13 cases
pass, 92/100 dev points**. The one miss is p02 (0.235, a quiet week
with only 2 breakouts). Runtime ~0.05 s per snapshot, deterministic
across repeated runs.

## Running it

```sh
python3 main.py
```

With `/input` holding one `<id>.in` file it writes `/output/<id>.out`.
Without an `/input` directory it reads one snapshot from stdin and writes
the ranked list to stdout (local testing only). The run is deterministic:
the same input always produces the same bytes, well inside the 2 s cap.

## License

MIT — see `LICENSE`.
