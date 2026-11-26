-- Reconciliation: total post-period NGR in the mart must equal staging (no rows lost in the join).
with mart as (select sum(post_ngr) as v from {{ ref('fct_player_experiment') }}),
     stg  as (select sum(ngr_amount) as v from {{ ref('stg_game_rounds') }}
              where experiment_period = 'post_experiment')
select * from mart, stg
where abs(mart.v - stg.v) > 0.01
