-- One row per inspection (survey date + survey type) per release.
select
    md5(s.ccn || '|' || s.survey_date::varchar || '|' || coalesce(s.type_of_survey, '') || '|' || s.snapshot) as inspection_id,
    coalesce(pv.provider_sk, unk.provider_sk) as provider_sk,
    pv.provider_sk is null                    as is_unmatched_provider,
    s.*
from {{ ref('stg_survey_dates') }} s
{{ provider_version_join('s') }}