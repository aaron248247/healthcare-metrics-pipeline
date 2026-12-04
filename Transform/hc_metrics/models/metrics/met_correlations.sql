-- models/metrics/met_correlations.sql
-- National correlation of each metric pair, per snapshot, with its sample size.

with f as (
    select * from {{ ref('met_facility_snapshot') }}
),

pairs as (
    select snapshot, 'total_nurse_hprd vs occupancy_rate' as pair,
           corr(total_nurse_hprd, occupancy_rate) as r,
           count_if(total_nurse_hprd is not null and occupancy_rate is not null) as n
    from f group by snapshot
    union all
    select snapshot, 'total_nurse_hprd vs readmission_rate_pct',
           corr(total_nurse_hprd, readmission_rate_pct),
           count_if(total_nurse_hprd is not null and readmission_rate_pct is not null)
    from f group by snapshot
    union all
    select snapshot, 'staffing_to_acuity_ratio vs readmission_rate_pct',
           corr(staffing_to_acuity_ratio, readmission_rate_pct),
           count_if(staffing_to_acuity_ratio is not null and readmission_rate_pct is not null)
    from f group by snapshot
    union all
    select snapshot, 'rn_hprd vs readmission_rate_pct',
           corr(rn_hprd, readmission_rate_pct),
           count_if(rn_hprd is not null and readmission_rate_pct is not null)
    from f group by snapshot
)

select snapshot, pair, round(r, 3) as r, n, round(r * r, 3) as r_squared
from pairs