-- Flattens raw_monarch_categories.data (JSON) into typed columns.
-- This is the entity that carries category.group — the transactions-list
-- query only returns category {id, name}, so transactions must join to this
-- staging model to get group.name / group.type.
-- Field reference: docs/monarch/monarch-schema.md, Category entity.

select
    id as monarch_category_id,
    data ->> '$.name' as category_name,
    data ->> '$.group.id' as category_group_id,
    data ->> '$.group.name' as category_group_name,
    data ->> '$.group.type' as category_group_type,  -- 'expense' | 'income' | 'transfer'
    last_synced_at
from {{ source('monarch', 'raw_monarch_categories') }}
