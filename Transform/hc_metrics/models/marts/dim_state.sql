-- One row per state (plus NATION) from the latest release: state/US averages,
-- health-inspection cut points and COVID vaccination averages side by side.
{% set audit = ['snapshot', '_source_file', '_row_number', '_loaded_at'] %}
{% set avg  = ref('stg_state_us_averages') %}
{% set cut  = ref('stg_state_cut_points') %}
{% set vax  = ref('stg_covid_vax_averages') %}

with averages as (
    select * from {{ avg }}
    qualify snapshot = max(snapshot) over ()
),
cut_points as (
    select * from {{ cut }}
    qualify snapshot = max(snapshot) over ()
),
vaccination as (
    select * from {{ vax }}
    qualify snapshot = max(snapshot) over ()
)

select
    a.state_or_nation as state_code,
    a.state_or_nation = 'NATION' as is_national_row,
    a.snapshot as averages_snapshot,
    {{ prefixed_cols(avg, 'avg_', audit + ['state_or_nation'], 'a') | join(',\n    ') }},
    {{ prefixed_cols(cut, 'cut_', audit + ['state'], 'c') | join(',\n    ') }},
    {{ prefixed_cols(vax, 'vax_', audit + ['state'], 'v') | join(',\n    ') }}
from averages a
left join cut_points  c on c.state = a.state_or_nation
left join vaccination v on v.state = a.state_or_nation