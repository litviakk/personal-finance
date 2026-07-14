-- Flattens raw_monarch_accounts.data (JSON) into typed columns.
-- Field reference: docs/monarch/monarch-schema.md, Account entity.

select
    id as monarch_account_id,
    data ->> '$.displayName' as display_name,
    data ->> '$.mask' as mask,
    (data ->> '$.isAsset')::boolean as is_asset,
    data ->> '$.institution.name' as institution_name,
    data ->> '$.type.name' as account_type_name,
    data ->> '$.subtype.name' as account_subtype_name,
    (data ->> '$.currentBalance')::double as current_balance,
    last_synced_at
from {{ source('monarch', 'raw_monarch_accounts') }}
