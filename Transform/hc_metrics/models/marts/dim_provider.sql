-- Current version of every provider (one row per CCN), including the unknown-provider row (ccn = '-1').
-- For point-in-time joins use dim_provider_history.
select *
from {{ ref('dim_provider_history') }}
where is_current_version