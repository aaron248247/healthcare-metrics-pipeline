-- State and national rollups of the facility metrics, weighted correctly:
-- staffing and turnover by residents, readmissions by Medicare stays.

with f as (
    select * from {{ ref('met_facility_snapshot') }}
)

select
    coalesce(state, 'US TOTAL')                                      as state,
    snapshot,
    count(*)                                                         as facilities,

    -- Facility: occupancy (only facilities with both beds and residents)
    sum(iff(certified_beds > 0, certified_beds, null))               as certified_beds,
    sum(avg_residents_per_day)                                       as avg_residents_per_day,
    sum(iff(certified_beds > 0, avg_residents_per_day, null))
        / nullif(sum(iff(certified_beds > 0, certified_beds, null)), 0) as occupancy_rate,

    -- Staffing
    sum(est_nurse_hours_per_day)                                     as est_nurse_hours_per_day,
    {{ weighted_avg('total_nurse_hprd', 'avg_residents_per_day') }}  as total_nurse_hprd,
    {{ weighted_avg('rn_hprd',          'avg_residents_per_day') }}  as rn_hprd,
    {{ weighted_avg('lpn_hprd',         'avg_residents_per_day') }}  as lpn_hprd,
    {{ weighted_avg('aide_hprd',        'avg_residents_per_day') }}  as aide_hprd,
    {{ weighted_avg('staffing_to_acuity_ratio', 'avg_residents_per_day') }} as staffing_to_acuity_ratio,

    -- Quality
    {{ weighted_avg('readmission_rate_pct', 'medicare_stays') }}     as readmission_rate_pct,
    corr(readmission_rate_pct, total_nurse_hprd)                     as corr_staffing_readmission,
    count_if(readmission_rate_pct is not null
             and total_nurse_hprd is not null)                       as corr_n,

    -- Operational: attrition
    {{ weighted_avg('total_nurse_turnover_pct', 'avg_residents_per_day') }} as total_nurse_turnover_pct,
    {{ weighted_avg('rn_turnover_pct',          'avg_residents_per_day') }} as rn_turnover_pct,
    sum(administrators_left)                                         as administrators_left

from f
group by grouping sets ((state, snapshot), (snapshot))