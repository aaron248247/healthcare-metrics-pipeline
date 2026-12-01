-- Facility <-> owner bridge, one row per facility x owner x role x release.
-- EDA: 543 rows had a blank owner name or role; they become 'UNKNOWN' so the grain stays clean.
select
    md5(o._source_file || '|' || o._row_number::varchar) as ownership_id,
    coalesce(pv.provider_sk, unk.provider_sk) as provider_sk,
    pv.provider_sk is null                    as is_unmatched_provider,
    coalesce(o.owner_name, 'UNKNOWN')                                   as owner_name_clean,
    coalesce(o.role_played_by_owner_or_manager_in_facility, 'UNKNOWN') as owner_role_clean,
    o.*
from {{ ref('stg_ownership') }} o
{{ provider_version_join('o') }}