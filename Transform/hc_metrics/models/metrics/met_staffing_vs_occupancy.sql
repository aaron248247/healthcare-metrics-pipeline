-- Staffing levels across occupancy bands, and national correlations
-- between staffing, occupancy and readmissions.

with f as (
    select *,
        case
            when occupancy_rate <  0.70 then '1: under 70%'
            when occupancy_rate <  0.80 then '2: 70-80%'
            when occupancy_rate <  0.90 then '3: 80-90%'
            when occupancy_rate <= 1.00 then '4: 90-100%'
            else                             '5: over 100%'
        end as occupancy_band
    from {{ ref('met_facility_snapshot') }}
    where occupancy_rate is not null
)

select
    snapshot,
    occupancy_band,
    count(*)                                                         as facilities,
    {{ weighted_avg('total_nurse_hprd', 'avg_residents_per_day') }}  as total_nurse_hprd,
    median(total_nurse_hprd)                                         as median_total_nurse_hprd,
    {{ weighted_avg('staffing_to_acuity_ratio', 'avg_residents_per_day') }} as staffing_to_acuity_ratio,
    {{ weighted_avg('readmission_rate_pct', 'medicare_stays') }}     as readmission_rate_pct,
    corr(total_nurse_hprd, occupancy_rate)                           as corr_staffing_occupancy_in_band
from f
group by snapshot, occupancy_band