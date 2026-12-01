-- Citation lookup + stub rows for any (prefix, tag) cited but missing from CMS's lookup.
-- EDA: 6 fire-safety K-tags (8,516 rows) had no description. Stubs keep every citation joinable.
with lookup as (

    select
        deficiency_prefix,
        deficiency_tag_number,
        deficiency_description,
        deficiency_category,
        snapshot,
        false as is_stub
    from {{ ref('stg_citation_descriptions') }}

),

cited as (

    select distinct deficiency_prefix, deficiency_tag_number, snapshot
    from {{ ref('stg_health_citations') }}
    union
    select distinct deficiency_prefix, deficiency_tag_number, snapshot
    from {{ ref('stg_fire_safety_citations') }}

),

stubs as (

    select
        c.deficiency_prefix,
        c.deficiency_tag_number,
        'Description not available in CMS citation lookup' as deficiency_description,
        'Unknown' as deficiency_category,
        c.snapshot,
        true as is_stub
    from cited c
    left join lookup l
        on  l.deficiency_prefix     = c.deficiency_prefix
        and l.deficiency_tag_number = c.deficiency_tag_number
        and l.snapshot              = c.snapshot
    where l.deficiency_tag_number is null

)

select * from lookup
union all
select * from stubs