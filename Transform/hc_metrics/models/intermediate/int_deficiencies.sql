-- Health + fire-safety citations in one model, joined to the lookup on prefix AND tag.
-- Only columns present in BOTH staging models are kept (read at compile time).
{%- set health = adapter.get_columns_in_relation(ref('stg_health_citations')) | map(attribute='name') | map('lower') | list -%}
{%- set fire   = adapter.get_columns_in_relation(ref('stg_fire_safety_citations')) | map(attribute='name') | map('lower') | list -%}
{%- set common = [] -%}
{%- for c in health if c in fire -%}{%- do common.append(c) -%}{%- endfor %}

with unioned as (

    select 'health' as deficiency_type, {{ common | join(', ') }}
    from {{ ref('stg_health_citations') }}
    union all
    select 'fire_safety' as deficiency_type, {{ common | join(', ') }}
    from {{ ref('stg_fire_safety_citations') }}

)

select
    md5(u._source_file || '|' || u._row_number::varchar) as deficiency_id,
    u.*,
    l.deficiency_description as lookup_deficiency_description,
    l.deficiency_category    as lookup_deficiency_category,
    l.is_stub                as lookup_is_stub
from unioned u
left join {{ ref('int_citation_descriptions') }} l
    on  l.deficiency_prefix     = u.deficiency_prefix
    and l.deficiency_tag_number = u.deficiency_tag_number
    and l.snapshot              = u.snapshot