-- One row per facility x SNF VBP fiscal year.
-- The VBP file's own name/address columns are dropped (EDA: they disagree with provider info);
-- provider attributes come from dim_provider only. 170 CCNs with no provider map to ccn '-1'.
-- VBP releases are fiscal years (snapshot FY2024), so they link to the CURRENT provider version.
{% set repeated = ['provider_name', 'provider_address', 'city_town', 'city', 'state', 'zip_code', 'county', 'county_name'] %}
{% set present = cols_except(ref('stg_snf_vbp_facility')) %}
{% set drop = [] %}
{% for c in repeated if c in present %}{% do drop.append(c) %}{% endfor %}

select
    md5(v.ccn || '|' || v.snapshot) as vbp_id,
    coalesce(p.provider_sk, unk.provider_sk) as provider_sk,
    p.provider_sk is null                    as is_unmatched_provider,
    v.*{% if drop %} exclude ({{ drop | join(', ') }}){% endif %}
from {{ ref('stg_snf_vbp_facility') }} v
left join {{ ref('dim_provider') }} p   on p.ccn = v.ccn
left join {{ ref('dim_provider') }} unk on unk.ccn = '-1'
