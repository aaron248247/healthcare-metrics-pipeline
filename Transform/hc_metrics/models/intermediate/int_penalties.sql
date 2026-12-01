-- Penalties with a stable surrogate key and the survey each penalty most likely followed.
-- EDA: 223 same-day duplicate groups are real (two fines) -> keep every row, key by source row.
-- EDA: 42% of penalty dates are not survey dates -> ASOF JOIN to the latest survey on or before it.
with penalties as (

    select
        *,
        md5(_source_file || '|' || _row_number::varchar) as penalty_id
    from {{ ref('stg_penalties') }}

),

surveys as (

    select ccn, survey_date, type_of_survey, snapshot
    from {{ ref('stg_survey_dates') }}

)

select
    p.*,
    s.survey_date      as related_survey_date,
    s.type_of_survey   as related_survey_type,
    datediff('day', s.survey_date, p.penalty_date) as days_after_survey
from penalties p
asof join surveys s
    match_condition (p.penalty_date >= s.survey_date)
    on  p.ccn      = s.ccn
    and p.snapshot = s.snapshot