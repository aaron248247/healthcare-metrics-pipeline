-- One row per health or fire-safety citation, linked to the provider version of its release
-- and to dim_citation by prefix + tag (stub descriptions included).
select
    d.deficiency_id,
    coalesce(pv.provider_sk, unk.provider_sk)        as provider_sk,
    pv.provider_sk is null                           as is_unmatched_provider,
    d.deficiency_prefix || d.deficiency_tag_number   as citation_key,
    d.lookup_is_stub                                 as citation_is_stub,
    d.* exclude (deficiency_id, lookup_deficiency_description, lookup_deficiency_category, lookup_is_stub)
from {{ ref('int_deficiencies') }} d
{{ provider_version_join('d') }}