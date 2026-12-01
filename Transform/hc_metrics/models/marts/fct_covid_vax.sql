-- One row per facility x weekly COVID-19 vaccination release.
-- (snapshot here is a date like 2024-10-27; it still falls inside the monthly provider versions.)
select
    md5(c.ccn || '|' || c.snapshot) as covid_vax_id,
    coalesce(pv.provider_sk, unk.provider_sk) as provider_sk,
    pv.provider_sk is null                    as is_unmatched_provider,
    c.*
from {{ ref('stg_covid_vax_provider') }} c
{{ provider_version_join('c') }}