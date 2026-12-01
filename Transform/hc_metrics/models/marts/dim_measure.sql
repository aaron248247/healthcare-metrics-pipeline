-- One row per quality measure code across MDS, Claims, SNF QRP and swing-bed data,
-- with its description and (for MDS / Claims) the data collection period columns.
{% set sources = [
    ('stg_quality_msr_mds',    'mds'),
    ('stg_quality_msr_claims', 'claims'),
    ('stg_snf_qrp_provider',   'snf_qrp'),
    ('stg_snf_qrp_swing_beds', 'snf_qrp_swing_beds'),
] %}
{% set dci = ref('stg_data_collection_intervals') %}
{% set dci_cols = prefixed_cols(dci, 'collection_', ['measure_code', 'snapshot', '_source_file', '_row_number', '_loaded_at'], 'd') %}

with measures as (
{% for model, label in sources %}
    {%- set rel = ref(model) -%}
    {%- set desc_col = col_like(rel, 'description') %}
    select
        measure_code,
        {{ desc_col if desc_col else 'null' }} as measure_description,
        '{{ label }}' as measure_source,
        snapshot
    from {{ rel }}
    {% if not loop.last %}union all{% endif %}
{% endfor %}
),

latest as (

    select * from measures
    qualify row_number() over (partition by measure_code order by snapshot desc, measure_source) = 1

),

collection as (

    select * from {{ dci }}
    qualify row_number() over (partition by measure_code order by snapshot desc) = 1

)

select
    m.measure_code,
    m.measure_description,
    m.measure_source
    {%- for c in dci_cols %},
    {{ c }}
    {%- endfor %}
from latest m
left join collection d on d.measure_code = m.measure_code