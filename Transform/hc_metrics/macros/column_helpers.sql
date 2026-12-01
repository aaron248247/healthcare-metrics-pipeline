{#
  Column helpers that read a model's columns at compile time (lower-cased names).
  On dbt's parse pass (execute = false) they return empty values; SQL only runs at execute time.
#}

{# All columns of a relation except those listed #}
{% macro cols_except(relation, exclude=[]) %}
    {%- set out = [] -%}
    {%- if execute -%}
        {%- for c in adapter.get_columns_in_relation(relation) -%}
            {%- if c.name | lower not in exclude -%}{%- do out.append(c.name | lower) -%}{%- endif -%}
        {%- endfor -%}
    {%- endif -%}
    {{ return(out) }}
{% endmacro %}

{# First column whose name contains the given text, or none #}
{% macro col_like(relation, text) %}
    {%- if execute -%}
        {%- for c in adapter.get_columns_in_relation(relation) -%}
            {%- if text in c.name | lower -%}{{ return(c.name | lower) }}{%- endif -%}
        {%- endfor -%}
    {%- endif -%}
    {{ return(none) }}
{% endmacro %}

{# Every column except the excluded ones, renamed with a prefix: "col as <prefix>col" #}
{% macro prefixed_cols(relation, prefix, exclude=[], alias='') %}
    {%- set out = [] -%}
    {%- for c in cols_except(relation, exclude) -%}
        {%- do out.append((alias ~ '.' if alias else '') ~ c ~ ' as ' ~ prefix ~ c) -%}
    {%- endfor -%}
    {{ return(out) }}
{% endmacro %}