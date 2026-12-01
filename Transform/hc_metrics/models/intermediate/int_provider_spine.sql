-- Provider info + one 'unknown provider' row per snapshot (ccn = '-1').
-- EDA: 170 SNF VBP CCNs have no provider row; facts point them here instead of dropping them.
-- Columns are read from stg_provider_info at compile time, so the unknown row always matches.
{% set cols = adapter.get_columns_in_relation(ref('stg_provider_info')) %}

with providers as (

    select *, false as is_unknown_provider
    from {{ ref('stg_provider_info') }}

),

snapshots as (

    select distinct snapshot from {{ ref('stg_provider_info') }}

),

unknown as (

    select
    {%- for c in cols %}
        {%- if c.name | lower == 'ccn' %}
        '-1' as ccn,
        {%- elif c.name | lower == 'provider_name' %}
        'Unknown provider' as provider_name,
        {%- elif c.name | lower == 'snapshot' %}
        s.snapshot,
        {%- else %}
        null as {{ c.name | lower }},
        {%- endif %}
    {%- endfor %}
        true as is_unknown_provider
    from snapshots s

)

select * from providers
union all
select * from unknown