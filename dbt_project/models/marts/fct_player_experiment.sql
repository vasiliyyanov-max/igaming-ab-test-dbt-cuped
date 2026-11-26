-- Mart: one row per player, pre-period (X) and post-period (Y) metrics.
-- Randomisation unit = player, so this table is the analysis unit for the A/B test.
with players as (
    select distinct player_id, variant
    from {{ ref('stg_game_rounds') }}
),
pre as (
    select
        player_id,
        sum(bet_amount)  as pre_bet,
        sum(ngr_amount)  as pre_ngr,
        count(*)         as pre_rounds
    from {{ ref('stg_game_rounds') }}
    where experiment_period = 'pre_experiment'
    group by player_id
),
post as (
    select
        player_id,
        sum(bet_amount)        as post_bet,
        sum(ngr_amount)        as post_ngr,
        count(*)               as post_rounds,
        max(is_jackpot_round)  as had_jackpot_post
    from {{ ref('stg_game_rounds') }}
    where experiment_period = 'post_experiment'
    group by player_id
)
select
    p.player_id,
    p.variant,
    coalesce(pre.pre_bet, 0.0)     as pre_bet,
    coalesce(pre.pre_ngr, 0.0)     as pre_ngr,
    coalesce(pre.pre_rounds, 0)    as pre_rounds,
    coalesce(post.post_bet, 0.0)   as post_bet,
    coalesce(post.post_ngr, 0.0)   as post_ngr,
    coalesce(post.post_rounds, 0)  as post_rounds,
    coalesce(post.had_jackpot_post, 0) as had_jackpot_post
from players p
left join pre  using (player_id)
left join post using (player_id)
