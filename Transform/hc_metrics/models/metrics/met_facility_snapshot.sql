-- One row per facility per snapshot with every facility-level metric.
-- State rollups, rankings and correlations are built from this model.

with provider as (

    select * from {{ ref('int_provider_spine') }}
    where not is_unknown_provider

),

qrp as (

    -- QRP rows in the fact are long (one row per measure code); pivot the two we need.
    -- try_to_double guards against text categories that share the score column.
    select
        ccn,
        snapshot,
        max(iff(measure_code = 'S_004_01_PPR_PD_RSRR',   try_to_double(score::varchar), null)) as readmission_rate_pct,
        max(iff(measure_code = 'S_004_01_PPR_PD_VOLUME', try_to_double(score::varchar), null)) as medicare_stays
    from {{ ref('fct_quality_measure') }}
    where measure_source = 'snf_qrp'
    group by ccn, snapshot

)

select
    coalesce(pv.provider_sk, unk.provider_sk)                  as provider_sk,
    s.ccn,
    s.snapshot,
    s.provider_name,
    s.state,
    s.ownership_type,

    -- Staffing: nurse-to-resident ratio (hours per resident per day)
    s.reported_rn_staffing_hours_per_resident_per_day          as rn_hprd,
    s.reported_lpn_staffing_hours_per_resident_per_day         as lpn_hprd,
    s.reported_nurse_aide_staffing_hours_per_resident_per_day  as aide_hprd,
    s.reported_total_nurse_staffing_hours_per_resident_per_day as total_nurse_hprd,

    -- Staffing: estimated nurse hours worked per day
    s.reported_total_nurse_staffing_hours_per_resident_per_day
        * s.average_number_of_residents_per_day                as est_nurse_hours_per_day,

    -- Facility: occupancy
    s.number_of_certified_beds                                 as certified_beds,
    s.average_number_of_residents_per_day                      as avg_residents_per_day,
    s.average_number_of_residents_per_day
        / nullif(s.number_of_certified_beds, 0)                as occupancy_rate,

    -- Facility: staffing vs patient load (below 1 = fewer hours than resident acuity calls for)
    s.case_mix_total_nurse_staffing_hours_per_resident_per_day as expected_total_nurse_hprd,
    s.reported_total_nurse_staffing_hours_per_resident_per_day
        / nullif(s.case_mix_total_nurse_staffing_hours_per_resident_per_day, 0)
                                                               as staffing_to_acuity_ratio,

    -- Facility: throughput / Quality: readmissions
    q.medicare_stays,
    q.readmission_rate_pct,

    -- Operational: attrition
    s.total_nursing_staff_turnover                             as total_nurse_turnover_pct,
    s.registered_nurse_turnover                                as rn_turnover_pct,
    s.number_of_administrators_who_have_left_the_nursing_home  as administrators_left

from provider s
{{ provider_version_join('s') }}
left join qrp q
  on q.ccn = s.ccn and q.snapshot = s.snapshot