# How to Tell Whether a New Game Mechanic Makes Money or Just a Lucky Player Got Lucky

## The Problem

In real-money games, a single large win can completely distort the result of an experiment. I built a demonstration environment on synthetic data that shows how to separate the effect of a new mechanic from players' random luck. One player can hit a jackpot a thousand times their stake and, in a single evening, change the outcome for an entire group. That is why a simple before-and-after comparison, or group A versus group B, often misleads. A new mechanic may look unprofitable only because the test group happened to hit several large wins. Or, conversely, it may look profitable because of luck.

For a business owner, this means one thing: decisions to launch, rework, or stop a game are made on noise. Money goes to the wrong places, and the team loses trust in the numbers.

## The Task

Answer the question in money terms: **how much additional revenue does each player bring over 14 days after a change to the mechanic?**

At the same time, separate the effect of the mechanic itself from randomness: someone won, someone lost, and someone had more traffic.

## How We Approached It

We built a complete data path, the way a real company would:

1. **Event stream.** Each game round is recorded as a separate row: the player, the stake, the win, and the result. The project contains about a million such rounds. All data is synthetic.
2. **Warehouse and quality checks.** The data is brought into a single format and duplicates are removed. Automated checks catch errors: for example, if a round's net revenue does not equal the stake minus the win, the pipeline stops.
3. **Effect calculation.** We compare two groups of players (control and test), calculate the effect in dollars per player, and check how reliable the estimate is.

## Methods in Plain Language

- **Comparison based on past behavior (CUPED).** If we know how a player played before the experiment, we can subtract that habit from the result. The noise becomes smaller and the effect becomes easier to see. For betting volume, the variance (the square of the spread) falls by almost 98%, so the spread itself becomes about 7 times smaller.
- **Random-shuffle check.** We shuffle the groups hundreds of times and see how often a result this large appears by chance. This is an honest check for data with rare large wins.
- **Check before the start.** Before looking at the effect, we verify that the groups were the same before the experiment. If they were not, the experiment is in question.
- **Separating volume and margin.** Revenue = betting volume × the share the casino keeps. A mechanic can change volume (a product effect) or change payouts (the game's math). These must be measured separately.
- **Comparing ways to allocate players.** We checked whether allocating players to groups based on their past stakes helps. We compared two approaches over 40 independent simulations.

## Assumptions

- The data is synthetic, and player behavior is simplified. Real players are more complex: they have sessions, bonuses, churn, and responsible-gaming limits.
- The test lasts 14 days. Seasonality and novelty effects are not taken into account.
- The share the casino keeps is constant in the simulation.
- Sample size estimates rely on simplified assumptions and give a guideline, not a guarantee.

## What We Found

**Betting volume is a reliable result.** In the simulation, the mechanic increases betting volume by 8%. The method recovers this effect: the estimate is +7.6%, with a confidence interval of [+$174; +$232] per player. This matches the planted value.

**Revenue per player (NGR) does not give a reliable answer.** In one run, it produced a statistically significant result with the wrong sign: −$189 per player. The cause was identified: by chance, the test group had more players with large wins (36% versus 29%). The true effect in the simulation is positive, about +$10. Conclusion: a single revenue measure cannot be used for a decision when wins are this large.

**Stratification (allocation by past stakes) helps partly.** Volume imbalance fell by about 40%: from 3.35% to 1.99%. But the randomness of future large wins cannot be removed by balancing. Across 40 simulations, neither design produced a falsely significant negative result.

**How many players are needed.** To reliably detect a $10 per-player effect on revenue over 14 days, about 250 thousand players per group are needed. For a $20 effect, about 63 thousand. So revenue cannot be the main metric for small changes.

## Interpretation for the Business

1. **Treat betting volume as the main metric of the experiment.** It is measured precisely and quickly, and it shows how players react to the change.
2. **Monitor revenue and margin as separate guardrail metrics with predefined thresholds.** Margin changes through the game's math, which is a separate decision that requires regulatory approval.
3. **Before launch, allocate players to groups taking their past behavior into account.** This reduces the risk of unbalanced groups on the characteristics known in advance.
4. **Define in advance what counts as success:** the minimum effect in dollars that matters and how many players will be needed. Then the decision is made according to a plan, not a first impression of the numbers.
5. **Do not make decisions based on a single result driven by large wins** until you have checked whether the groups are balanced on rare events.

## Next Steps

- Test the approach on the company's real data: first an audit of events, then reconciliation with financial reports, then a first real test on betting volume.
- Introduce a standard check of group balance before every experiment.
- Build a single set of metrics (revenue, margin, volume) for management.

## Key Terms

- **A/B test**: a comparison of two variants on randomly assigned groups of players.
- **NGR (net gaming revenue)**: players' stakes minus their wins.
- **Margin (house edge)**: the share of stakes that the casino keeps.
- **CUPED**: a method for reducing noise using past behavior.
- **Stratification**: allocating players to groups within homogeneous categories.
- **Power**: the probability of detecting an effect if it really exists.
