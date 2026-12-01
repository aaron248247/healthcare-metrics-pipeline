-- One row per deficiency prefix + tag (latest lookup release), stubs flagged.
select
    deficiency_prefix || deficiency_tag_number as citation_key,
    deficiency_prefix,
    deficiency_tag_number,
    deficiency_description,
    deficiency_category,
    is_stub,
    snapshot as lookup_snapshot
from {{ ref('int_citation_descriptions') }}
qualify row_number() over (
    partition by deficiency_prefix, deficiency_tag_number
    order by snapshot desc
) = 1