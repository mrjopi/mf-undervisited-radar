#!/usr/bin/env python3
"""Undervisited Radar: rank the games most likely to pass 100,000 visits.

Reads one snapshot (games with 14 daily visit counts) from /input/<id>.in
and writes a ranked shortlist of at most 10 eligible game ids
(visits < 25,000) to /output/<id>.out. Standard library only, no network,
deterministic: the same input always yields the same bytes.

Ranking: each eligible game is reduced to nine features (robust level,
two growth slopes, spike ratio, recency, favorites share, session length,
30-day reach, and slope acceleration). A logistic model whose weights were
fitted on the kit's 12 public practice snapshots scores each game. The
platform drift (median growth slope of the established games) decides the
week kind and therefore the list length; on a week where nothing is
breaking out the answer is an empty list.
"""

import json
import math
import os
import sys

# Logistic model fitted on the 12 public practice snapshots
# (2,325 eligible games, 68 breakouts), standardized features.
# Feature order: log_level, slope, slope2, spike, recency, fav, sess,
# reach, accel. Validated leave-one-snapshot-out: mean DCG 0.657,
# 10 of 12 snapshots at or above the 0.4 bar; temporal holdout
# (first 7 days only): mean DCG 0.546, 8 of 12.
MU = [4.638297, 0.010298, 0.011917, 3.50278, 1.461529, 0.052467,
      13.89871, 0.119089, 0.001619]
SD = [1.483529, 0.09317, 0.095333, 6.574814, 1.42487, 0.029847,
      7.748136, 0.204812, 0.014167]
W = [0.263761, 0.128032, 0.112481, -0.188772, 0.409082, 0.197675,
     0.12059, 0.284953, -0.085096]
B = -3.587108

ELIGIBLE_MAX = 25000
TARGET = 100000
MAX_PICKS = 10
# Drift bands (median log-slope of established games), fitted on practice:
# no-breakout weeks sit near -0.023, quiet near -0.010, normal near 0.000,
# viral near +0.026.
DRIFT_NONE = -0.018
DRIFT_VIRAL = 0.02


def _median(values):
    ordered = sorted(values)
    n = len(ordered)
    if n == 0:
        return 0.0
    if n % 2:
        return float(ordered[n // 2])
    return 0.5 * (ordered[n // 2 - 1] + ordered[n // 2])


def _game_numbers(game):
    """Return (features, slope) for one game, or None when it has no
    usable history. All math here mirrors the offline fit exactly."""
    daily = game.get("daily_visits") or []
    # Drop leading zeros: days before release carry no signal.
    active = []
    started = False
    for count in daily:
        if count > 0:
            started = True
        if started:
            active.append(count)
    if not active:
        return None
    n = len(active)
    med = _median(active)
    cap = 3.0 * med if med > 0 else float(max(active))
    wins = [min(v, cap) for v in active]

    tail = wins[-7:]
    level = _median(tail)

    logs = [math.log(v + 1.0) for v in wins]
    mean_x = (n - 1) / 2.0
    mean_y = sum(logs) / n
    denom = sum((x - mean_x) ** 2 for x in range(n))
    if denom:
        slope = sum((x - mean_x) * (y - mean_y)
                    for x, y in enumerate(logs)) / denom
    else:
        slope = 0.0
    half = max(1, n // 2)
    first_mean = sum(logs[:half]) / half
    second_mean = sum(logs[-half:]) / half
    slope2 = (second_mean - first_mean) / max(1, n - half)

    spike = (max(active) / med) if med > 0 else 0.0
    first3 = sum(wins[:3]) / min(3, n)
    last3 = sum(wins[-3:]) / min(3, n)
    recency = (last3 / first3) if first3 > 0 else 0.0

    visits = game.get("visits") or 0
    fav = (game.get("favorites") or 0) / visits if visits > 0 else 0.0
    sess = float(game.get("avg_session_min") or 0.0)

    need = TARGET - visits
    growth = math.exp(max(-0.10, min(0.11, slope)))
    if abs(growth - 1.0) < 1e-9:
        projection = level * 30.0
    else:
        projection = level * (growth ** 30 - 1.0) / (growth - 1.0)
    projection = min(projection, level * 30.0 * 3.0)
    reach = projection / max(1, need)

    feats = [
        math.log(level + 1.0),
        slope,
        slope2,
        spike,
        recency,
        fav,
        sess,
        reach,
        slope2 - slope,
    ]
    return feats, slope


def _probability(feats):
    total = B
    for weight, value, mean, scale in zip(W, feats, MU, SD):
        total += weight * (value - mean) / scale
    total = max(-30.0, min(30.0, total))
    return 1.0 / (1.0 + math.exp(-total))


def _platform_drift(games):
    """Median growth slope of the established games (visits >= 25,000).
    Rises in viral weeks, falls in quiet weeks, lowest when nothing
    breaks out."""
    slopes = []
    for game in games:
        if (game.get("visits") or 0) < ELIGIBLE_MAX:
            continue
        got = _game_numbers(game)
        if got is not None:
            slopes.append(got[1])
    return _median(slopes) if slopes else 0.0


def rank_snapshot(snapshot):
    games = snapshot.get("games") or []
    drift = _platform_drift(games)
    if drift < DRIFT_NONE:
        return []
    if drift < 0.0:
        limit = 3
    elif drift <= DRIFT_VIRAL:
        limit = 6
    else:
        limit = MAX_PICKS

    scored = []
    for game in games:
        visits = game.get("visits")
        if visits is None or visits >= ELIGIBLE_MAX:
            continue
        gid = game.get("id")
        if not isinstance(gid, str):
            continue
        try:
            got = _game_numbers(game)
        except Exception:
            # One malformed record must not sink the whole ranking:
            # skip that game and keep the rest.
            continue
        if got is None:
            continue
        feats, _slope = got
        scored.append((_probability(feats), gid))
    # Highest probability first; game id breaks ties deterministically.
    scored.sort(key=lambda item: (-item[0], item[1]))
    picks = []
    seen = set()
    for _prob, gid in scored[:limit]:
        if gid in seen:
            continue
        seen.add(gid)
        picks.append(gid)
    return picks


def _load_snapshot():
    """Return (snapshot, case_id). Grader mode reads /input/<id>.in;
    without /input, read one snapshot from stdin (local testing)."""
    input_dir = "/input"
    if os.path.isdir(input_dir):
        names = sorted(f for f in os.listdir(input_dir)
                       if f.endswith(".in"))
        if names:
            case_id = names[0][:-3]
            with open(os.path.join(input_dir, names[0]),
                      "r", encoding="utf-8") as handle:
                return json.load(handle), case_id
    raw = sys.stdin.read()
    return json.loads(raw), None


def _save_answer(picks, case_id):
    text = json.dumps({"ranked": picks})
    if case_id is not None:
        os.makedirs("/output", exist_ok=True)
        with open(os.path.join("/output", case_id + ".out"),
                  "w", encoding="utf-8") as handle:
            handle.write(text)
    else:
        sys.stdout.write(text + "\n")


def main():
    snapshot, case_id = _load_snapshot()
    try:
        picks = rank_snapshot(snapshot)
    except Exception:
        # Never fail a case on an unexpected shape: an empty list is a
        # valid answer, a crash is not.
        picks = []
    _save_answer(picks, case_id)


if __name__ == "__main__":
    main()
