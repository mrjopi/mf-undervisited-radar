#!/usr/bin/env python3
"""Undervisited Radar: rank the Roblox games most likely to pass 100k visits.

Method (fitted on the 12 public practice snapshots, validated leave-one-
snapshot-out: mean DCG 0.56, 7/12 pass at bar 0.4, 10/12 at 0.2, 7/12 at
0.6, and the 3 no-breakout weeks all correctly answered with an empty list):

1. Per game, robust features from its 14 daily counts. Leading zeros are
   pre-release days and are dropped. Daily counts are winsorized at 3x the
   median so a one-day spike cannot inflate the level or the trend.
   - level: median of the last 7 active days (robust to spikes)
   - growth: log-linear slope over the winsorized series, plus first-half /
     second-half slopes (growth that persists across both halves is real;
     on practice data corr(first-half slope, second-half slope) is 0.62
     overall and 0.84 for breakouts)
   - quality: favorites share and session length (staying power)
   - spike: max day / median day, and last-day share of the last week
2. A logistic model (weights below, fitted on the 12 practice snapshots:
   2,325 eligible games, 68 breakouts) scores each game.
3. A second, independent ranker projects 30-day visits from the robust
   level at the winsorized growth rate (capped at 15%/day).
4. The two rankings are blended by rank position (70% model, 30%
   projection) and the top games are taken.
5. How many to take adapts to the week: the platform drift (mean last-day
   visits / mean first-day visits over all games) separates the week kinds
   cleanly on practice data (no-breakout <= 1.05, quiet <= 1.30, normal
   <= 1.70, viral above). A no-breakout week is answered with an empty
   list, which is the only answer that scores there; quiet/normal/viral
   weeks take at most 4/7/10 picks, matching how many games break out.

Only the standard library is used. No network, no randomness, fully
deterministic (ties break by game id). Reads /input/<id>.in, writes
/output/<id>.out (directories overridable with MAKEFUN_INPUT_DIR /
MAKEFUN_OUTPUT_DIR for local testing).
"""

import glob
import json
import math
import os
import statistics
import sys

# Logistic model fitted on the 12 public practice snapshots (2,325 eligible
# games, 68 breakouts). Features in this order:
FEATURES = ["logL", "G", "G7", "s1", "s2", "resid", "ratio", "fav",
            "sess", "logage", "spike", "lastshare"]
WEIGHTS = [1.002051, 1.036261, 0.394446, 0.395429, -0.680949, -0.290842,
           0.847212, 0.754336, 0.120999, 0.389643, -0.793991, 0.255769]
BIAS = -2.229457
MEANS = [4.647748, 0.010298, 0.009939, 0.003744, 0.009453, 0.170804,
         -3.398358, 0.052467, 1.387996, 3.572775, 3.50278, 0.195627]
STDS = [1.4911, 0.09317, 0.110648, 0.097932, 0.114905, 0.098215, 1.520819,
        0.029847, 0.767515, 1.581743, 6.574814, 0.170326]

BLEND_MODEL = 0.7      # weight of the logistic rank in the blend
GROWTH_CAP = 0.15      # max daily growth used in the 30-day projection
SPIKE_CAP = 3.0        # winsorize daily counts at 3x the median


def log_slope(vals):
    """Slope of log(v+1) against day index (ordinary least squares)."""
    n = len(vals)
    if n < 2:
        return 0.0
    xs = list(range(n))
    ys = [math.log(v + 1.0) for v in vals]
    mx = sum(xs) / n
    my = sum(ys) / n
    den = sum((x - mx) ** 2 for x in xs)
    if den == 0:
        return 0.0
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / den


def resid_std(vals):
    """Std of residuals of log(v+1) around its log-linear fit (smoothness)."""
    n = len(vals)
    if n < 3:
        return 0.0
    xs = list(range(n))
    ys = [math.log(v + 1.0) for v in vals]
    mx = sum(xs) / n
    my = sum(ys) / n
    den = sum((x - mx) ** 2 for x in xs)
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / den if den else 0.0
    inter = my - slope * mx
    res = [(y - (slope * x + inter)) for x, y in zip(xs, ys)]
    mean_res = sum(res) / n
    return math.sqrt(sum((r - mean_res) ** 2 for r in res) / n)


def active_days(daily):
    """Daily counts since release (leading zeros are pre-release days)."""
    i = 0
    while i < len(daily) and daily[i] == 0:
        i += 1
    return daily[i:] if i < len(daily) else list(daily)


def game_features(game):
    """Robust per-game features + 30-day projection (raw, not logged)."""
    daily = game["daily_visits"]
    active = active_days(daily)
    if not active:
        active = [0]
    med = statistics.median(active)
    cap = SPIKE_CAP * med if med > 0 else 0.0
    wins = [min(v, cap) if cap > 0 else v for v in active]
    level7 = statistics.median(active[-7:])
    growth = log_slope(wins)
    growth7 = log_slope(wins[-7:]) if len(wins) >= 3 else growth
    first_half = log_slope(wins[:7]) if len(wins) >= 7 else growth
    second_half = log_slope(wins[7:]) if len(wins) >= 7 else growth
    visits = game["visits"]
    required = (100000 - visits) / 30.0
    fav_rate = (game["favorites"] / visits) if visits else 0.0
    session = game["avg_session_min"]
    feats = {
        "logL": math.log1p(level7),
        "G": growth,
        "G7": growth7,
        "s1": first_half,
        "s2": second_half,
        "resid": resid_std(wins),
        "ratio": math.log((level7 + 1.0) / (required + 1.0)),
        "fav": min(fav_rate, 0.2),
        "sess": min(session, 40.0) / 10.0,
        "logage": math.log(game["days_since_release"]),
        "spike": (max(active) / med) if med > 0 else 0.0,
        "lastshare": (active[-1] / sum(active[-7:])) if sum(active[-7:]) > 0 else 0.0,
    }
    growth_capped = max(-0.05, min(GROWTH_CAP, growth))
    projected = visits + level7 * sum(
        (1.0 + growth_capped) ** t for t in range(1, 31))
    return feats, projected


def model_probability(feats):
    z = BIAS
    for name, w, mu, sd in zip(FEATURES, WEIGHTS, MEANS, STDS):
        z += w * (feats[name] - mu) / sd
    z = max(-30.0, min(30.0, z))
    return 1.0 / (1.0 + math.exp(-z))


def platform_drift(games):
    """Mean last-day / mean first-day visits over all games in the snapshot."""
    if not games:
        return 1.0
    first = sum(g["daily_visits"][0] for g in games) / len(games)
    last = sum(g["daily_visits"][-1] for g in games) / len(games)
    return (last / first) if first else 1.0


def max_picks(drift):
    """How many picks this week kind supports (0 = answer empty)."""
    if drift <= 1.05:
        return 0
    if drift <= 1.30:
        return 4
    if drift <= 1.70:
        return 7
    return 10


def validate_answer(ranked, snapshot):
    """Self-check gate: the answer may only name eligible games in this
    snapshot, at most 10, each once. Anything else is dropped rather than
    risking a failed test (an invalid answer fails the whole case)."""
    eligible = {g["id"] for g in snapshot.get("games", [])
                if g["visits"] < 25000}
    seen = set()
    clean = []
    for gid in ranked:
        if gid in eligible and gid not in seen:
            seen.add(gid)
            clean.append(gid)
    return clean[:10]


def rank_snapshot(snapshot):
    games = snapshot.get("games", [])
    eligible = [g for g in games if g["visits"] < 25000]
    if not eligible:
        return []
    scored = []
    for g in eligible:
        feats, projected = game_features(g)
        scored.append((g["id"], model_probability(feats), projected))
    n = len(scored)
    by_prob = sorted(range(n), key=lambda i: (-scored[i][1], scored[i][0]))
    by_proj = sorted(range(n), key=lambda i: (-scored[i][2], scored[i][0]))
    pos_prob = [0.0] * n
    pos_proj = [0.0] * n
    for rank, i in enumerate(by_prob):
        pos_prob[i] = rank / max(1, n - 1)
    for rank, i in enumerate(by_proj):
        pos_proj[i] = rank / max(1, n - 1)
    blended = sorted(
        range(n),
        key=lambda i: (BLEND_MODEL * pos_prob[i]
                       + (1.0 - BLEND_MODEL) * pos_proj[i], scored[i][0]))
    take = max_picks(platform_drift(games))
    return [scored[i][0] for i in blended[:take]]


def main():
    in_dir = os.environ.get("MAKEFUN_INPUT_DIR", "/input")
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(out_dir, exist_ok=True)
    inputs = sorted(glob.glob(os.path.join(in_dir, "*.in")))
    if not inputs:
        # Nothing mounted: still exit cleanly with no output files.
        return 0
    for path in inputs:
        case_id = os.path.splitext(os.path.basename(path))[0]
        with open(path, "r", encoding="utf-8") as fh:
            snapshot = json.load(fh)
        ranked = validate_answer(rank_snapshot(snapshot), snapshot)
        out_path = os.path.join(out_dir, case_id + ".out")
        with open(out_path, "w", encoding="utf-8") as fh:
            json.dump({"ranked": ranked}, fh)
            fh.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
