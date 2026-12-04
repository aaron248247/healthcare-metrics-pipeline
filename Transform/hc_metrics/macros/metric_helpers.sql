{% macro weighted_avg(value, weight) -%}
    sum({{ value }} * {{ weight }}) / nullif(sum(iff({{ value }} is not null, {{ weight }}, null)), 0)
{%- endmacro %}