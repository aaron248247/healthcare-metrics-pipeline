-- One row per facility x measure x release across MDS, Claims and SNF QRP.
-- Each source keeps its own score columns (NULL where a source doesn't have that column).
-- Swing-bed QRP data is hospital data and is deliberately left out of this nursing-home fact.
with unioned as (
    {{ union_by_name(
        [ref('stg_quality_msr_mds'), ref('stg_quality_msr_claims'), ref('stg_snf_qrp_provider')],
        ['mds', 'claims', 'snf_qrp'],
        'measure_source'
    ) }}
)

select
    md5(u.measure_source || '|' || u.ccn || '|' || u.measure_code || '|' || u.snapshot) as quality_measure_id,
    coalesce(pv.provider_sk, unk.provider_sk) as provider_sk,
    pv.provider_sk is null                    as is_unmatched_provider,
    u.*
from unioned u
{{ provider_version_join('u') }}
