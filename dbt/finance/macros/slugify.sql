{#
  Slugification convention for category group/category names, per
  docs/data-model.md: lowercase, spaces and & become hyphens.
  e.g. "Food & Dining" -> "food-dining"
#}
{% macro slugify(column_name) %}
    lower(
        trim(
            both '-' from
            regexp_replace(
                regexp_replace({{ column_name }}, '[^a-zA-Z0-9]+', '-', 'g'),
                '-+', '-', 'g'
            )
        )
    )
{% endmacro %}
