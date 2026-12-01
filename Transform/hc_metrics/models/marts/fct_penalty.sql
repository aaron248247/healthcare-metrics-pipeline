-- One row per penalty (fines and payment denials), with the survey it most likely followed.
select
    p.penalty_id,
    coalesce(pv.provider_sk, unk.provider_sk) as provider_sk,
    pv.provider_sk is null                    as is_unmatched_provider,
    p.* exclude (penalty_id)
from {{ ref('int_penalties') }} p
{{ provider_version_join('p') }}