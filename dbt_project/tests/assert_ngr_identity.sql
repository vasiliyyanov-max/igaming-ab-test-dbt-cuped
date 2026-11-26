-- Singular test: NGR must equal bet minus win for every round (up to rounding).
-- Returns violating rows; dbt test fails if any row is returned.
select round_id, bet_amount, win_amount, ngr_amount
from {{ ref('stg_game_rounds') }}
where abs(ngr_amount - (bet_amount - win_amount)) > 0.01
