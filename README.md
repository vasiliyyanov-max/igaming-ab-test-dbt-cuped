# A/B Testing in iGaming: DuckDB + dbt Warehouse, CUPED, and Robustness to Rare Wins

A self-contained demonstration environment built on synthetic data. It generates round-level data for real-money games, builds warehouse layers (staging → marts) with dbt data-quality tests, and evaluates an A/B test on net gaming revenue (NGR) per player in US dollars.

> **Data note.** All data is synthetic. It is generated deterministically (`scripts/data_generator.py`, seed 42). The project contains no real or client data. The goal is to verify the methodology and the pipeline architecture. The +8% effect in the simulation is planted in advance: this checks whether the method recovers a known effect, not a result from real gameplay.

## 1. Business Problem

A product team releases a new game mechanic and wants to know, in money terms: **how much additional NGR does each player generate over 14 days?**

In iGaming this is hard for two reasons:

1. **Heavy tails.** A single jackpot (up to 1500× the stake in the simulation) can change a player's NGR by thousands of dollars. Standard errors and tests that rely on the normal distribution are unreliable under such tails.
2. **Volume and margin are mixed.** NGR = betting volume × margin (house edge). A feature can change volume (a product effect) or payouts (the game's math). These must be measured separately: changing the margin means changing the game's mathematical model, which requires separate sign-off.

## 2. Design Decisions

| Decision | Choice | Why |
|---|---|---|
| Unit of randomization and analysis | Player (`player_id`) | Players are assigned to groups, and rounds within one player are not independent. |
| Unit of effect | USD of NGR per player over 14 days | Understandable to a business owner and comparable to the cost of a feature. |
| Primary metric | NGR per player in the post-period | The business outcome. |
| Decomposition | Stakes (volume) and NGR / stakes (margin) | Separates the product effect from the mathematical effect. |
| Variance reduction | CUPED with a pre-period covariate | A standard unbiased method, cheap to implement. The covariate must be measured before randomization. |
| Robustness | Winsorization, permutation test, cluster-robust error | Heavy tails require checks that do not assume normality. |
| Validity | A/A test on the pre-period | If groups differ before the test starts, the randomization is in question. |
| Randomization design | Complete (v2) and stratified (v3, compared in simulation) | Checks whether balancing on past stakes helps. |
| Warehouse | DuckDB + dbt-duckdb | Runs locally without a server. The same model and test structure transfers to ClickHouse or Snowflake. |

## 3. Architecture

```
scripts/data_generator.py     → data/raw_game_rounds.csv        (synthetic event stream, ~1.04 million rounds)
        ↓ load into the raw schema (in production: Airflow / ELT)
DuckDB  raw.raw_game_rounds
        ↓ dbt
models/staging/stg_game_rounds.sql          (view: types, deduplication, one round = one row)
models/marts/fct_player_experiment.sql      (table: one row per player, pre- and post-period metrics)
        ↓ dbt tests
  unique / not_null / accepted_values on keys and variants
  assert_ngr_identity             NGR = stake − win in every round
  assert_mart_matches_staging     no rounds lost in the mart (reconciliation)
        ↓ Python
scripts/ab_analysis.py              → reports/results.md
scripts/simulate_designs.py         → reports/design_summary.csv (design comparison)
```

Full run: `python run_pipeline.py`. If any dbt test fails, the pipeline stops.

## 4. Methods

### CUPED (Controlled-experiment Using Pre-experiment Data)

For player *i* with outcome Y (NGR in the post-period) and covariate X (NGR or stakes in the pre-period):

```
Y_cuped = Y − θ · (X − mean(X))
θ       = Cov(Y, X) / Var(X)
```

X is measured before randomization, so it is not affected by the treatment. The adjustment does not bias the difference in means, and the variance decreases by approximately (1 − ρ²), where ρ is the correlation between X and Y.

### Permutation Test

We randomly shuffle the group labels 5,000 times and compare the observed difference in means with the differences obtained after shuffling. It does not require normality, so it is an honest check for heavy tails.

### Cluster-Robust Standard Errors

If there are several rows per player ("player-day" data), the standard OLS error assumes independence. Clustering by `player_id` accounts for correlation within each player.

### Stratified Randomization (v3)

Players are split into five strata by quintiles of pre-period stakes. Within each stratum, players are assigned 50/50. The effect estimate is the average across strata, weighted by stratum size. This is checked in a separate simulation (see section 5.3).

### Sample Size

Players per group for 80% power at α = 0.05 (two-sided):

```
n = 2 · (z_{α/2} + z_β)² · σ² / δ²
```

σ is the standard deviation of the outcome per player; δ is the minimum effect in dollars.

## 5. Results

All figures are taken from `reports/results.md` and `reports/design_summary.csv`, which the pipeline generates.

**True effect in the simulation:** the treatment group's betting volume in the post-period is 8% higher. Win rates per stake are identical in both groups. With a margin of about 4.9%, the expected NGR effect is about **+$10 per player** over 14 days.

### 5.1. Validity: A/A on the Pre-Period

| Metric | Control | Test | Difference | 95% CI | p |
|---|---|---|---|---|---|
| Pre-period NGR | $61.37 | $176.16 | +114.79 | [−33.37; +262.95] | 0.129 |
| Pre-period stakes | $2,683.62 | $2,741.74 | +58.11 | [−156.72; +272.94] | 0.596 |

There are no significant differences before the experiment. However, the NGR difference points in the direction opposite to the final effect. This is the first signal that rare events were distributed unevenly between the groups.

### 5.2. Main Results

**Betting volume (reliable result):**

| Method | Control | Test | Effect | 95% CI | p |
|---|---|---|---|---|---|
| Naive difference | $2,688.86 | $2,952.22 | +263.35 | [+38.77; +487.94] | 0.022 |
| CUPED (pre-period stakes) | $2,718.74 | $2,921.85 | **+203.11 (+7.6%)** | [+174.18; +232.04] | < 0.001 |

CUPED on stakes reduces variance by 98.2% (pre/post correlation 0.991). The estimate matches the planted +8%.

**NGR (business metric, unreliable result):**

| Method | Control | Test | Effect | 95% CI | p |
|---|---|---|---|---|---|
| Naive difference | $244.42 | $55.75 | −188.67 | [−317.11; −60.22] | 0.004 |
| CUPED (pre-period NGR) | $249.15 | $50.94 | −198.21 | [−326.05; −70.37] | 0.002 |
| Winsorization 1–99% | $259.44 | $102.17 | −157.27 | [−260.76; −53.77] | 0.003 |

The permutation test gives p = 0.005. However, the share of players with a jackpot in the post-period was 28.9% in control and 36.0% in test. Rare large wins were distributed unevenly by chance. CUPED on NGR reduces variance by only 0.9%: the correlation between pre- and post-period NGR is 0.096, because NGR is driven by jackpots.

**Conclusion:** the NGR result looks significant, but in the simulation the true effect is positive (~+$10). The negative sign comes from an imbalance in rare events. This result must not be used for a decision.

### 5.3. Comparison of Randomization Designs (40 Independent Simulations)

| Metric | Complete randomization | Stratified randomization |
|---|---|---|
| Pre-period stakes imbalance (mean absolute value) | 3.35% | **1.99%** |
| Pre-period NGR imbalance (mean absolute value) | $53.32 | $50.27 |
| Significant NGR with the wrong sign (p < 0.05) | 0 of 40 | 0 of 40 |
| Significant NGR of either sign | 2.5% | 10% |
| CUPED on volume: average lift | 7.86% | 8.00% |
| Share of 95% CIs containing the true 8% | 95% | 95% |

What this means:
- Stratification reduces the volume imbalance by about 40%. This is confirmed across 40 runs.
- It does not remove the NGR imbalance: post-period jackpots cannot be balanced in advance.
- No design produced a falsely significant NGR result with the wrong sign. The result of the main run (seed 42) is a tail event.
- With 40 runs, the standard error of the average NGR estimate is about $11. The differences between designs on NGR are not statistically proven, so stratification should not be described as an improvement in the NGR estimate.

### 5.4. Sample Size for 80% Power

Per-player NGR standard deviation: raw $1,263, after CUPED $1,243, after winsorization $1,096.

| Effect (USD NGR per player) | Players per group, raw | CUPED | Winsorization |
|---|---|---|---|
| $1 | 25,048,749 | 24,242,898 | 18,843,280 |
| $2 | 6,262,188 | 6,060,725 | 4,710,820 |
| $5 | 1,001,950 | 969,716 | 753,732 |
| $10 | 250,488 | 242,429 | 188,433 |
| $20 | 62,622 | 60,608 | 47,109 |

**Business conclusion:** at the current variance, detecting an NGR effect of $10 per player would require about 250,000 players in each group. Therefore NGR cannot be the primary metric for small effects.

### 5.5. Cluster Check

At the player-day level, clustering barely changes the standard error: 4.691 versus 4.683. This is expected: jackpots are independent across rounds, so within-player correlation is weak. On real data with stable player habits, clustering usually increases the error.

## 6. What This Means in Practice

1. **Primary metric: betting volume with CUPED on the pre-period.** Margin (NGR / stakes) is a guardrail with a predefined threshold.
2. **Stratify randomization** by historical stakes. This reduces imbalance on measured characteristics.
3. **Do not draw conclusions from a single NGR result** without checking the balance of rare events.
4. **Define in advance** the metric, the minimum effect in dollars, the sample size, and the analysis plan.
5. **Monitor the share of players with large wins** by group as a data-quality check.

## 7. Limitations

- Synthetic data: player behavior is simplified (no sessions, bonuses, churn, or responsible-gaming limits).
- One mechanic and one 14-day window. No seasonality or novelty effect.
- The margin in the simulation is constant. In reality, margin changes are a separate task that requires regulatory approval.
- Power estimates use a normal approximation and assume independent players. They are a guideline, not a guarantee.
- The stratification simulation: 40 runs are enough to estimate imbalance, but too few for precise NGR effect estimates.

## 8. Quick Start

```bash
pip install -r requirements.txt
python run_pipeline.py
```

Outputs: `igaming_analytics.duckdb` (warehouse) and `reports/results.md` (analysis of the main run).

Design comparison (run separately; takes several minutes):

```bash
cd scripts
N_SEEDS=40 python simulate_designs.py
```

dbt tests on their own:

```bash
cd dbt_project
set DBT_PROFILES_DIR=.
set IGAMING_DB=..\igaming_analytics.duckdb
dbt test
```

On macOS and Linux, use `export` instead of `set`.

## 9. Project Structure

```
├── README.md
├── requirements.txt
├── run_pipeline.py                  # full run: data → dbt → analysis
├── scripts/
│   ├── data_generator.py            # synthetic round-level data
│   ├── ab_analysis.py               # CUPED, permutations, cluster check, power
│   └── simulate_designs.py          # comparison of complete and stratified randomization
├── dbt_project/
│   ├── dbt_project.yml
│   ├── profiles.yml
│   ├── models/
│   │   ├── sources.yml
│   │   ├── staging/                 # stg_game_rounds + tests
│   │   └── marts/                   # fct_player_experiment + tests
│   └── tests/                       # singular data tests
└── reports/
    ├── results.md                   # results of the main run
    ├── design_simulation.csv        # row per run: 40 runs × 2 designs
    └── design_summary.csv           # summary of the design comparison
```

## Author

**Vasyl Yanov, Ph.D. (Candidate of Technical Sciences) | Data & Analytics Lead | Product & Financial Analytics.**
