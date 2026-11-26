"""A/B analysis on the dbt mart.

Unit of randomisation and analysis: player (one row per player in fct_player_experiment).
Outcomes (USD per player, 14-day post period):
  - post_ngr : net gaming revenue (bets - wins). The business metric.
  - post_bet : total bets (volume). Decomposes NGR = volume x house edge.
Checks:
  - A/A on the pre-period (no treatment yet): any gap there is pure randomisation noise.
  - Winsorised NGR (1st/99th percentile) to test sensitivity to jackpots.
  - Cluster-robust SE on player-day rows (several rows per player).
Writes reports/results.md and prints a summary.
"""
import os
import duckdb
import numpy as np
import pandas as pd
from scipy import stats
import statsmodels.formula.api as smf

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DB_PATH = os.environ.get("IGAMING_DB", os.path.join(ROOT, "igaming_analytics.duckdb"))
REPORT_PATH = os.path.join(ROOT, "reports", "results.md")
Z = 1.959964  # two-sided 95%


def welch_effect(control, treatment):
    """Difference in means (treatment - control), Welch SE, 95% CI, p-value."""
    diff = treatment.mean() - control.mean()
    se = np.sqrt(control.var(ddof=1) / len(control) + treatment.var(ddof=1) / len(treatment))
    _, p = stats.ttest_ind(treatment, control, equal_var=False)
    return {"control_mean": control.mean(), "treatment_mean": treatment.mean(), "effect": diff,
            "ci_low": diff - Z * se, "ci_high": diff + Z * se, "p_value": p, "se": se}


def cuped(y, x):
    """Y_cuped = Y - theta*(X - mean X), theta = Cov(Y,X)/Var(X). X must be pre-treatment."""
    theta = np.cov(y, x, ddof=1)[0, 1] / np.var(x, ddof=1)
    adj = y - theta * (x - x.mean())
    var_red = 100 * (1 - adj.var() / y.var())
    return adj, theta, var_red


def winsorise(s, lo=0.01, hi=0.99):
    return s.clip(lower=s.quantile(lo), upper=s.quantile(hi))


def permutation_p(a, b, n_perm=5000, seed=0):
    """Two-sided permutation p-value for the difference in means (b - a).
    Makes no normality assumption, so it is the honest check for heavy-tailed outcomes."""
    rng = np.random.default_rng(seed)
    observed = abs(b.mean() - a.mean())
    pool = np.concatenate([a, b])
    n_a = len(a)
    hits = 0
    for _ in range(n_perm):
        rng.shuffle(pool)
        hits += abs(pool[n_a:].mean() - pool[:n_a].mean()) >= observed
    return (hits + 1) / (n_perm + 1)


def required_n_per_arm(sd, delta, power=0.80, alpha=0.05):
    z_a = stats.norm.ppf(1 - alpha / 2)
    z_b = stats.norm.ppf(power)
    return int(np.ceil(2 * (z_a + z_b) ** 2 * sd ** 2 / delta ** 2))


def run_ab_cuped_analysis(write_report=True):
    con = duckdb.connect(DB_PATH, read_only=True)
    df = con.execute("select * from main.fct_player_experiment").df()
    daily = con.execute("""
        select player_id, variant, day_number, sum(ngr_amount) as day_ngr
        from main.stg_game_rounds where experiment_period = 'post_experiment'
        group by 1, 2, 3
    """).df()
    con.close()

    c_mask = df.variant == "control_A"
    t_mask = df.variant == "treatment_B"
    out = {"n_ctrl": int(c_mask.sum()), "n_trt": int(t_mask.sum())}

    # A/A on pre-period: both arms behave the same before the experiment, so gaps are noise
    out["aa_ngr"] = welch_effect(df.loc[c_mask, "pre_ngr"], df.loc[t_mask, "pre_ngr"])
    out["aa_bet"] = welch_effect(df.loc[c_mask, "pre_bet"], df.loc[t_mask, "pre_bet"])

    # Primary: NGR. Naive vs CUPED (covariate = pre-period NGR) vs winsorised
    out["ngr_naive"] = welch_effect(df.loc[c_mask, "post_ngr"], df.loc[t_mask, "post_ngr"])
    adj, theta, vr = cuped(df.post_ngr, df.pre_ngr)
    df["ngr_cuped"] = adj
    out["ngr_cuped"] = welch_effect(df.loc[c_mask, "ngr_cuped"], df.loc[t_mask, "ngr_cuped"])
    out["ngr_cuped_info"] = {"theta": theta, "var_red": vr,
                             "corr": np.corrcoef(df.post_ngr, df.pre_ngr)[0, 1]}
    df["ngr_wins"] = winsorise(df.post_ngr)
    out["ngr_wins"] = welch_effect(df.loc[c_mask, "ngr_wins"], df.loc[t_mask, "ngr_wins"])

    # Volume: bets. CUPED with pre-period bets is far more effective, because volume is stable
    adj_b, theta_b, vr_b = cuped(df.post_bet, df.pre_bet)
    df["bet_cuped"] = adj_b
    out["bet_naive"] = welch_effect(df.loc[c_mask, "post_bet"], df.loc[t_mask, "post_bet"])
    out["bet_cuped"] = welch_effect(df.loc[c_mask, "bet_cuped"], df.loc[t_mask, "bet_cuped"])
    out["bet_cuped_info"] = {"theta": theta_b, "var_red": vr_b,
                             "corr": np.corrcoef(df.post_bet, df.pre_bet)[0, 1]}

    # Robustness of the NGR result: permutation p-value and diagnostics on rare-event exposure
    out["ngr_perm_p"] = permutation_p(df.loc[c_mask, "post_ngr"].values, df.loc[t_mask, "post_ngr"].values)
    out["aa_perm_p"] = permutation_p(df.loc[c_mask, "pre_ngr"].values, df.loc[t_mask, "pre_ngr"].values)
    out["jackpot_share"] = df.groupby("variant").had_jackpot_post.mean().to_dict()
    top1 = df.post_ngr.abs().quantile(0.99)
    out["extreme_players"] = df.assign(extreme=df.post_ngr.abs() > top1).groupby("variant").extreme.mean().to_dict()

    # Cluster-robust check on player-day rows
    daily["treat"] = (daily.variant == "treatment_B").astype(int)
    groups = daily["player_id"].astype("category").cat.codes
    naive = smf.ols("day_ngr ~ treat", data=daily).fit()
    clus = smf.ols("day_ngr ~ treat", data=daily).fit(cov_type="cluster", cov_kwds={"groups": groups})
    out["cluster"] = {"effect": naive.params["treat"], "se_naive": naive.bse["treat"],
                      "se_clustered": clus.bse["treat"]}

    # Power on NGR: players per arm for 80% power, raw vs CUPED vs winsorised SD
    sd = {"raw": df.loc[c_mask, "post_ngr"].std(ddof=1),
          "cuped": df.loc[c_mask, "ngr_cuped"].std(ddof=1),
          "wins": df.loc[c_mask, "ngr_wins"].std(ddof=1)}
    out["sd"] = sd
    out["power"] = pd.DataFrame([
        {"effect": d, "raw": required_n_per_arm(sd["raw"], d),
         "cuped": required_n_per_arm(sd["cuped"], d), "wins": required_n_per_arm(sd["wins"], d)}
        for d in [1, 2, 5, 10, 20]])

    _print(out)
    if write_report:
        _write_report(out)
    return out


def _row(name, r, fmt="${:,.2f}"):
    return (f"| {name} | {fmt.format(r['control_mean'])} | {fmt.format(r['treatment_mean'])} | "
            f"{r['effect']:+,.2f} | [{r['ci_low']:+,.2f}, {r['ci_high']:+,.2f}] | {r['p_value']:.4f} |")


def _print(o):
    print("=" * 96)
    print(" A/B TEST, 14-day post period, per-player USD")
    print("=" * 96)
    print(f"Players: control {o['n_ctrl']:,}, treatment {o['n_trt']:,}")
    print(f"A/A on PRE period  NGR gap {o['aa_ngr']['effect']:+.2f} (p={o['aa_ngr']['p_value']:.3f}); "
          f"bets gap {o['aa_bet']['effect']:+.2f} (p={o['aa_bet']['p_value']:.3f})")
    print("-" * 96)
    print("NGR (business metric)     control        treatment     effect      95% CI              p")
    for name, key in [("naive", "ngr_naive"), ("CUPED pre-NGR", "ngr_cuped"), ("winsorised 1-99%", "ngr_wins")]:
        r = o[key]
        print(f"{name:24s} ${r['control_mean']:>10,.2f}  ${r['treatment_mean']:>10,.2f}  "
              f"{r['effect']:+9.2f}  [{r['ci_low']:+.2f}, {r['ci_high']:+.2f}]  {r['p_value']:.4f}")
    print(f"  CUPED NGR: corr={o['ngr_cuped_info']['corr']:.3f}, variance reduction {o['ngr_cuped_info']['var_red']:.1f}%")
    print(f"  NGR permutation p = {o['ngr_perm_p']:.4f} (A/A pre-period permutation p = {o['aa_perm_p']:.3f})")
    print(f"  Players with a jackpot in post period: control {o['jackpot_share']['control_A']:.1%}, "
          f"treatment {o['jackpot_share']['treatment_B']:.1%}")
    print("-" * 96)
    print("Bets (volume)")
    for name, key in [("naive", "bet_naive"), ("CUPED pre-bets", "bet_cuped")]:
        r = o[key]
        print(f"{name:24s} ${r['control_mean']:>10,.2f}  ${r['treatment_mean']:>10,.2f}  "
              f"{r['effect']:+9.2f}  [{r['ci_low']:+.2f}, {r['ci_high']:+.2f}]  {r['p_value']:.4f}")
    print(f"  CUPED bets: corr={o['bet_cuped_info']['corr']:.3f}, variance reduction {o['bet_cuped_info']['var_red']:.1f}%")
    print("-" * 96)
    c = o["cluster"]
    print(f"Player-day effect ${c['effect']:+.2f}; SE naive {c['se_naive']:.3f} vs clustered {c['se_clustered']:.3f}")
    print("-" * 96)
    print(f"Player NGR SD: raw ${o['sd']['raw']:,.0f}, CUPED ${o['sd']['cuped']:,.0f}, winsorised ${o['sd']['wins']:,.0f}")
    print("Players per arm for 80% power (alpha 0.05, two-sided), effect in $ NGR per player:")
    print(o["power"].to_string(index=False))
    print("=" * 96)


def _write_report(o):
    L = [
        "# A/B test results",
        "",
        "Generated by `scripts/ab_analysis.py` from the dbt mart `fct_player_experiment`.",
        "Unit: player. Window: 14 days pre, 14 days post. All money in USD per player.",
        "",
        f"Players: control {o['n_ctrl']:,}, treatment {o['n_trt']:,}.",
        "",
        "## 1. Validity check: A/A on the pre-period",
        "",
        "Before the experiment both arms should look the same. Gaps here are randomisation noise.",
        "",
        "| Metric | Control | Treatment | Gap | 95% CI | p-value |",
        "|---|---|---|---|---|---|",
        _row("Pre-period NGR", o["aa_ngr"]),
        _row("Pre-period bets", o["aa_bet"]),
        "",
        "## 2. NGR (business metric), post-period",
        "",
        "| Method | Control | Treatment | Effect (USD/player) | 95% CI | p-value |",
        "|---|---|---|---|---|---|",
        _row("Naive difference", o["ngr_naive"]),
        _row("CUPED (pre-period NGR)", o["ngr_cuped"]),
        _row("Winsorised 1st-99th pct", o["ngr_wins"]),
        "",
        f"CUPED on NGR: corr(pre, post) = {o['ngr_cuped_info']['corr']:.3f}, "
        f"variance reduction {o['ngr_cuped_info']['var_red']:.1f}%. NGR is dominated by rare jackpots, "
        "so the pre-period signal is weak and CUPED helps little.",
        "",
        f"Robustness: permutation p-value for the NGR difference = {o['ngr_perm_p']:.4f} "
        f"(A/A on pre-period: {o['aa_perm_p']:.3f}). Players with a jackpot in the post period: "
        f"control {o['jackpot_share']['control_A']:.1%}, treatment {o['jackpot_share']['treatment_B']:.1%}. "
        "Heavy-tailed NGR can be moved by a few rare events, so balance of jackpot exposure must be checked "
        "before reading the NGR effect.",
        "",
        "## 3. Volume (bets), post-period",
        "",
        "| Method | Control | Treatment | Effect (USD/player) | 95% CI | p-value |",
        "|---|---|---|---|---|---|",
        _row("Naive difference", o["bet_naive"]),
        _row("CUPED (pre-period bets)", o["bet_cuped"]),
        "",
        f"CUPED on bets: corr(pre, post) = {o['bet_cuped_info']['corr']:.3f}, "
        f"variance reduction {o['bet_cuped_info']['var_red']:.1f}%. Volume is stable across periods, "
        "so it is the right covariate.",
        "",
        "## 4. Cluster-robust check (player-day rows)",
        "",
        f"Effect per player per day: ${o['cluster']['effect']:+.2f}. "
        f"SE naive ${o['cluster']['se_naive']:.3f}, clustered by player ${o['cluster']['se_clustered']:.3f}.",
        "",
        "## 5. Sample size for 80% power (alpha 0.05, two-sided)",
        "",
        f"NGR SD per player: raw ${o['sd']['raw']:,.0f}, CUPED ${o['sd']['cuped']:,.0f}, "
        f"winsorised ${o['sd']['wins']:,.0f}.",
        "",
        "| Effect (USD NGR per player) | Players per arm, raw | CUPED | Winsorised |",
        "|---|---|---|---|",
    ]
    for _, r in o["power"].iterrows():
        L.append(f"| ${r.effect:,.0f} | {r.raw:,} | {r.cuped:,} | {r.wins:,} |")
    L.append("")
    os.makedirs(os.path.dirname(REPORT_PATH), exist_ok=True)
    with open(REPORT_PATH, "w", encoding="utf-8") as f:
        f.write("\n".join(L))
    print(f"Report written to {os.path.normpath(REPORT_PATH)}")


if __name__ == "__main__":
    run_ab_cuped_analysis()
