"""Synthetic iGaming round-level data generator.

Every round is one row. Players are randomised 50/50 into control_A / treatment_B.
Days 1-14 are the pre-experiment period, days 15-28 the post-experiment period.
Treatment adds +8% more rounds per player in the post period (volume effect only;
the per-round win distribution is identical in both arms by design).

Win mechanics are calibrated so the expected return-to-player (RTP) is ~94%,
within the typical range for real-money slots (~92-97%). Multipliers are
heavy-tailed: a Pareto component produces rare jackpots up to 1500x the bet.
"""
import os
import numpy as np
import pandas as pd

SEED = 42
N_PLAYERS = 2000
DAYS = 28
PRE_DAYS = 14
BASE_ROUNDS_PER_DAY = 15
TREATMENT_VOLUME_LIFT = 0.08

# Cumulative thresholds for the win type of a single round
P_ZERO = 0.78    # lost round
P_SMALL = 0.20   # win 0.5x-4x bet
P_MID = 0.0185   # win 5x-30x bet
P_BIG = 0.0015   # Pareto jackpot, capped at 1500x bet (P_ZERO+P_SMALL+P_MID+P_BIG = 1.0)

OUT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "raw_game_rounds.csv")


def win_multiplier(rng, n):
    roll = rng.random(n)
    mult = np.zeros(n)
    small = (roll >= P_ZERO) & (roll < P_ZERO + P_SMALL)
    mid = (roll >= P_ZERO + P_SMALL) & (roll < P_ZERO + P_SMALL + P_MID)
    big = roll >= P_ZERO + P_SMALL + P_MID
    mult[small] = rng.uniform(0.5, 4.0, small.sum())
    mult[mid] = rng.uniform(5.0, 30.0, mid.sum())
    mult[big] = np.minimum(rng.pareto(1.8, big.sum()) * 50.0 + 50.0, 1500.0)
    return mult


def generate_igaming_data(n_players=N_PLAYERS, days=DAYS, seed=SEED, out_path=OUT_PATH):
    rng = np.random.default_rng(seed)

    player_ids = np.array([f"PLR_{10000 + i}" for i in range(n_players)])
    variant = rng.choice(["control_A", "treatment_B"], size=n_players, p=[0.5, 0.5])
    activity = rng.lognormal(mean=0.0, sigma=0.6, size=n_players)
    # Persistent bet-size tendency per player: makes pre- and post-period NGR correlated,
    # which is what CUPED exploits (in real data this is the player's stable betting habit).
    bet_tendency = rng.lognormal(mean=0.0, sigma=0.5, size=n_players)

    # Expected rounds per (day, player); treatment gets a volume lift after day PRE_DAYS
    day_numbers = np.arange(1, days + 1)
    post = day_numbers > PRE_DAYS
    lam = BASE_ROUNDS_PER_DAY * np.tile(activity, (days, 1))
    lam[np.ix_(post, variant == "treatment_B")] *= 1.0 + TREATMENT_VOLUME_LIFT
    counts = rng.poisson(lam)  # shape (days, n_players)

    day_rep = np.repeat(np.repeat(day_numbers, n_players), counts.ravel())
    player_rep = np.repeat(np.tile(np.arange(n_players), days), counts.ravel())
    n_rounds = len(day_rep)

    bet_mu = 2.1 + np.log(bet_tendency)[player_rep]
    bet = np.maximum(np.round(rng.lognormal(bet_mu, 0.5), 2), 0.5)
    win = np.round(bet * win_multiplier(rng, n_rounds), 2)
    ngr = np.round(bet - win, 2)

    df = pd.DataFrame({
        "round_id": [f"RND_{i:08d}" for i in range(1, n_rounds + 1)],
        "player_id": player_ids[player_rep],
        "variant": variant[player_rep],
        "day": day_rep,
        "period": np.where(day_rep > PRE_DAYS, "post_experiment", "pre_experiment"),
        "bet_amount": bet,
        "win_amount": win,
        "ngr_amount": ngr,
    })
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    df.to_csv(out_path, index=False)
    print(f"Generated {len(df):,} rounds for {n_players:,} players -> {os.path.normpath(out_path)}")
    return df


if __name__ == "__main__":
    generate_igaming_data()
