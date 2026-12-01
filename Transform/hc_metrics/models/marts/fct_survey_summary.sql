-- One row per facility x inspection cycle x release: deficiency counts by category.
select
    md5(s.ccn || '|' || s.inspection_cycle::varchar || '|' || s.snapshot) as survey_summary_id,
    coalesce(pv.provider_sk, unk.provider_sk) as provider_sk,
    pv.provider_sk is null                    as is_unmatched_provider,
    s.*
from {{ ref('stg_survey_summary') }} s
{{ provider_version_join('s') }}
