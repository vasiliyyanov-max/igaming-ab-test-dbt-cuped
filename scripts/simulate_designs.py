"""Compare randomisation designs over many independent simulations.

Design A: complete randomisation (50/50, no stratification).
Design B: stratified randomisation on pre-period bet volume (quintile strata),
          50/50 within each stratum, analysed with a stratum-weighted estimator.

Both designs use the same players and the same pre-period for a given seed,
so differences come from assignment only. The true post-period effect is +8% bet volume
for treatment; expected NGR effect is 8% of control bets times the house edge.
"""
import os
import numpy as np
from scipy import stats
from data_generator import win_multiplier, BASE_ROUNDS_PER_DAY, TREATMENT_VOLUME_LIFT, N_PLAYERS

N_SEEDS = int(os.environ.get("N_SEEDS", 30))
PRE_DAYS, POST_DAYS = 14, 14
Z = 1.959964


def gen_period(rng, lam_players, bet_mu):
    """lam_players: (days, players) expected rounds. Returns per-player bets and NGR sums."""
    n_players = lam_players.shape[1]
    counts = rng.poisson(lam_players)
    player_rep = np.repeat(np.tile(np.arange(n_players), lam_players.shape[0]), counts.ravel())
    n = len(player_rep)
    bet = np.maximum(np.round(rng.lognormal(bet_mu[player_rep], 0.5), 2), 0.5)
    win = bet * win_multiplier(rng, n)
    bets = np.bincount(player_rep, weights=bet, minlength=n_players)
    ngr = np.bincount(player_rep, weights=bet - win, minlength=n_players)
    return bets, ngr


def welch(c, t):
    diff = t.mean() - c.mean()
    se = np.sqrt(c.var(ddof=1) / len(c) + t.var(ddof=1) / len(t))
    p = stats.ttest_ind(t, c, equal_var=False).pvalue
    return diff, diff - Z * se, diff + Z * se, p


def cuped_effect(y, x, trt, ctrl):
    theta = np.cov(y, x, ddof=1)[0, 1] / np.var(x, ddof=1)
    adj = y - theta * (x - x.mean())
    return welch(adj[ctrl], adj[trt])


def stratified_effect(y, strata, trt):
    """Stratum-weighted difference in means (weights = stratum sizes)."""
    total, est = 0, 0.0
    for s in np.unique(strata):
        m = strata == s
        c, t = y[m & ~trt], y[m & trt]
        if len(c) > 1 and len(t) > 1:
            est += m.sum() * (t.mean() - c.mean())
            total += m.sum()
    return est / total


def run_seed(seed):
    rng = np.random.default_rng(seed)
    n = N_PLAYERS
    activity = rng.lognormal(0.0, 0.6, n)
    bet_tendency = rng.lognormal(0.0, 0.5, n)
    bet_mu = 2.1 + np.log(bet_tendency)
    base = BASE_ROUNDS_PER_DAY * np.tile(activity, (PRE_DAYS, 1))

    # Pre-period: same for both designs (no treatment yet)
    pre_bets, pre_ngr = gen_period(rng, base, bet_mu)

    # Design A: complete randomisation
    trt_a = rng.random(n) < 0.5
    # Design B: stratified on pre-period bets quintiles, 50/50 within each stratum
    edges = np.quantile(pre_bets, [0.2, 0.4, 0.6, 0.8])
    strata = np.digitize(pre_bets, edges)
    trt_b = np.zeros(n, bool)
    for s in np.unique(strata):
        idx = rng.permutation(np.where(strata == s)[0])
        trt_b[idx[: len(idx) // 2]] = True

    rows = []
    for name, trt in [("A_complete", trt_a), ("B_stratified", trt_b)]:
        post_lam = BASE_ROUNDS_PER_DAY * np.tile(activity, (POST_DAYS, 1))
        post_lam[:, trt] *= 1.0 + TREATMENT_VOLUME_LIFT
        post_bets, post_ngr = gen_period(rng, post_lam, bet_mu)
        ctrl = ~trt
        # Pre-period balance (relative for bets, absolute for NGR)
        bal_bet_rel = (pre_bets[trt].mean() - pre_bets[ctrl].mean()) / pre_bets[ctrl].mean()
        bal_ngr = pre_ngr[trt].mean() - pre_ngr[ctrl].mean()
        # NGR: naive and stratified (strata from pre-period bets)
        ngr_eff, _, _, ngr_p = welch(post_ngr[ctrl], post_ngr[trt])
        ngr_strat = stratified_effect(post_ngr, strata, trt)
        # Bets: CUPED on pre-period bets, relative lift
        b_eff, b_lo, b_hi, _ = cuped_effect(post_bets, pre_bets, trt, ctrl)
        rows.append({"design": name, "bal_bet_rel": bal_bet_rel, "bal_ngr_pre": bal_ngr,
                     "ngr_effect": ngr_eff, "ngr_p": ngr_p, "ngr_effect_strat": ngr_strat,
                     "bet_rel_lift": b_eff / post_bets[ctrl].mean(),
                     "bet_ci_covers_8pct": (b_lo <= 0.08 * post_bets[ctrl].mean() <= b_hi),
                     "bet_ci_width_rel": (b_hi - b_lo) / post_bets[ctrl].mean(),
                     "ngr_mean_ctrl": post_ngr[ctrl].mean()})
    return rows


def main():
    import pandas as pd
    all_rows = []
    for seed in range(1, N_SEEDS + 1):
        for r in run_seed(seed):
            r["seed"] = seed
            all_rows.append(r)
        print(f"seed {seed}/{N_SEEDS} done", flush=True)
    df = pd.DataFrame(all_rows)
    df.to_csv(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "reports", "design_simulation.csv"), index=False)

    summary = []
    for name, g in df.groupby("design"):
        true_ngr_eff = 0.08 * g.ngr_mean_ctrl.mean() * 0  # placeholder, replaced below
        summary.append({
            "design": name,
            "|pre bet imbalance| %": 100 * g.bal_bet_rel.abs().mean(),
            "|pre NGR imbalance| $": g.bal_ngr_pre.abs().mean(),
            "NGR naive: mean effect $": g.ngr_effect.mean(),
            "NGR naive: sign-wrong & p<0.05 %": 100 * ((g.ngr_effect < 0) & (g.ngr_p < 0.05)).mean(),
            "NGR naive: significant (either sign) %": 100 * (g.ngr_p < 0.05).mean(),
            "NGR stratified: mean effect $": g.ngr_effect_strat.mean(),
            "NGR stratified: SD $": g.ngr_effect_strat.std(ddof=1),
            "Bets CUPED: mean rel lift %": 100 * g.bet_rel_lift.mean(),
            "Bets CUPED: CI covers 8% %": 100 * g.bet_ci_covers_8pct.mean(),
            "Bets CUPED: mean CI width (rel) %": 100 * g.bet_ci_width_rel.mean(),
        })
    s = pd.DataFrame(summary).set_index("design").T
    print("\n" + s.round(2).to_string())
    s.round(3).to_csv(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "reports", "design_summary.csv"))


if __name__ == "__main__":
    main()
