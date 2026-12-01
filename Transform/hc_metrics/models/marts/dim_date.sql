-- Calendar 2010-01-01 .. 2035-12-31, with federal fiscal year (Oct-Sep, used by SNF VBP).
with days as (

    -- row_number (not seq4 alone) guarantees consecutive days with no gaps
    select dateadd('day', row_number() over (order by seq4()) - 1, '2010-01-01'::date) as date_day
    from table(generator(rowcount => 9500))   -- a little over 26 years of days

)

select
    date_day,
    year(date_day)                                   as calendar_year,
    quarter(date_day)                                as calendar_quarter,
    month(date_day)                                  as month_number,
    monthname(date_day)                              as month_name,
    to_char(date_day, 'YYYY-MM')                     as year_month,
    dayofweekiso(date_day)                           as day_of_week_iso,
    dayname(date_day)                                as day_name,
    dayofweekiso(date_day) in (6, 7)                 as is_weekend,
    year(date_day) + iff(month(date_day) >= 10, 1, 0) as federal_fiscal_year,
    date_trunc('month', date_day)                    as month_start,
    last_day(date_day)                               as month_end
from days
where date_day <= '2035-12-31'