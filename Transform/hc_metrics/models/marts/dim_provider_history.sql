-- SCD Type 2 provider dimension built from the stacked monthly releases.
-- A new version starts whenever ANY provider attribute differs from the facility's previous release.
-- valid_to_snapshot is exclusive (the release in which the next version starts); NULL = still current.
{% set audit = ['snapshot', '_source_file', '_row_number', '_loaded_at', 'processing_date', 'is_unknown_provider'] %}
{% set attrs = cols_except(ref('int_provider_spine'), audit) %}

with releases as (

    select
        *,
        hash({{ attrs | join(', ') }}) as attr_hash
    from {{ ref('int_provider_spine') }}

),

flagged as (

    select
        *,
        lag(attr_hash) over (partition by ccn order by snapshot) as prev_attr_hash,
        max(snapshot) over (partition by ccn)                    as last_seen_snapshot
    from releases

),

versions as (

    select * from flagged
    where prev_attr_hash is null or prev_attr_hash <> attr_hash

)

select
    md5(ccn || '|' || snapshot)                                   as provider_sk,
    ccn,
    snapshot                                                      as valid_from_snapshot,
    lead(snapshot) over (partition by ccn order by snapshot)      as valid_to_snapshot,
    lead(snapshot) over (partition by ccn order by snapshot) is null as is_current_version,
    last_seen_snapshot,
    last_seen_snapshot = (select max(snapshot) from releases)     as is_in_latest_release,
    is_unknown_provider,
    {{ attrs | reject('equalto', 'ccn') | join(',\n    ') }}
from versions