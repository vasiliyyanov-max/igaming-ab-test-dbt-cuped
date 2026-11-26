-- Staging: one clean row per round.
-- Casts types, removes duplicate round_id events (keeps the first), and flags jackpot rounds.
select
    cast(round_id as varchar)        as round_id,
    cast(player_id as varchar)       as player_id,
    cast(variant as varchar)         as variant,
    cast(day as integer)             as day_number,
    cast(period as varchar)          as experiment_period,
    cast(bet_amount as double)       as bet_amount,
    cast(win_amount as double)       as win_amount,
    cast(ngr_amount as double)       as ngr_amount,
    case when win_amount > bet_amount * 50 then 1 else 0 end as is_jackpot_round
from {{ source('raw', 'raw_game_rounds') }}
qualify row_number() over (partition by round_id order by day, player_id) = 1
