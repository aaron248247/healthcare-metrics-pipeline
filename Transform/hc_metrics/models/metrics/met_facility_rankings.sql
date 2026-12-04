-- Top 10 facilities by Medicare throughput, and the 10 most understaffed
-- relative to resident acuity, per snapshot.

with f as (
    select * from {{ ref('met_facility_snapshot') }}
),

throughput as (
    select 'top_medicare_throughput' as ranking,
           row_number() over (partition by snapshot order by medicare_stays desc) as rank_no,
           *
    from f
    where medicare_stays is not null
    qualify rank_no <= 10
),

understaffed as (
    select 'lowest_staffing_to_acuity' as ranking,
           row_number() over (partition by snapshot order by staffing_to_acuity_ratio asc) as rank_no,
           *
    from f
    where staffing_to_acuity_ratio is not null
      and avg_residents_per_day >= 20      -- very small homes swing wildly on a few hours
    qualify rank_no <= 10
)

select * from throughput
union all
select * from understaffed