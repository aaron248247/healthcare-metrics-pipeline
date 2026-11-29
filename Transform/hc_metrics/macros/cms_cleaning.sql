{#
  Cleaning helpers for CMS RAW columns (all RAW columns are VARCHAR).
  Pass the quoted Snowflake column name, e.g. {{ clean_text('"Provider Name"') }}.
#}

{% macro placeholder_list() -%}
    ('', 'Not Available', 'Not Applicable', 'N/A', 'NA', '--', '.')
{%- endmacro %}

{# Trimmed text; blanks and placeholder words become NULL #}
{% macro clean_text(col) -%}
    case when trim({{ col }}) in {{ placeholder_list() }} then null else trim({{ col }}) end
{%- endmacro %}

{# Number: strips $ , % then TRY_ cast, so a bad value becomes NULL instead of failing the build #}
{% macro clean_number(col) -%}
    try_to_decimal(replace(replace(replace({{ clean_text(col) }}, '$', ''), ',', ''), '%', ''), 38, 6)
{%- endmacro %}

{# Date: accepts YYYY-MM-DD and MM/DD/YYYY #}
{% macro clean_date(col) -%}
    coalesce(try_to_date({{ clean_text(col) }}, 'YYYY-MM-DD'), try_to_date({{ clean_text(col) }}, 'MM/DD/YYYY'))
{%- endmacro %}