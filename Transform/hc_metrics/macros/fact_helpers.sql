{#
  Helpers for fact models.
#}

{# Point-in-time provider lookup: the dim_provider_history version current in the fact row's release.
   Falls back to the unknown-provider row (ccn = '-1') when the CCN has no provider record.
   Use with:  coalesce(pv.provider_sk, unk.provider_sk) as provider_sk  #}
{% macro provider_version_join(fact_alias, snapshot_col='snapshot') %}
    left join {{ ref('dim_provider_history') }} pv
        on  pv.ccn = {{ fact_alias }}.ccn
        and {{ fact_alias }}.{{ snapshot_col }} >= pv.valid_from_snapshot
        and ({{ fact_alias }}.{{ snapshot_col }} < pv.valid_to_snapshot or pv.valid_to_snapshot is null)
    left join {{ ref('dim_provider_history') }} unk
        on  unk.ccn = '-1'
        and {{ fact_alias }}.{{ snapshot_col }} >= unk.valid_from_snapshot
        and ({{ fact_alias }}.{{ snapshot_col }} < unk.valid_to_snapshot or unk.valid_to_snapshot is null)
{% endmacro %}

{# UNION ALL of several relations by column name: a column missing from a relation becomes NULL.
   Adds a label column so each row says where it came from. #}
{% macro union_by_name(relations, labels, label_col='source') %}
    {%- set per_rel = [] -%}
    {%- set all_cols = [] -%}
    {%- for r in relations -%}
        {%- set cols = cols_except(r) -%}
        {%- do per_rel.append(cols) -%}
        {%- for c in cols -%}{%- if c not in all_cols -%}{%- do all_cols.append(c) -%}{%- endif -%}{%- endfor -%}
    {%- endfor -%}
    {%- for r in relations %}
    {%- set i = loop.index0 %}
    select
        '{{ labels[i] }}' as {{ label_col }}
        {%- for c in all_cols %},
        {{ c if c in per_rel[i] else 'null' }} as {{ c }}
        {%- endfor %}
    from {{ r }}
    {% if not loop.last %}union all{% endif %}
    {%- endfor %}
{% endmacro %}