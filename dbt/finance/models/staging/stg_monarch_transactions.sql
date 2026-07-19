-- Flattens raw_monarch_transactions.data (JSON) into typed columns.
-- Applies v1 scope from docs/data-model.md:
--   - hidden transactions (hideFromReports = true) excluded entirely
--   - split transactions kept as their single parent view (no expansion)
--   - pending transactions kept, flagged via is_pending for downstream tagging
-- Field reference: docs/monarch/monarch-schema.md, Transaction entity.

select
    id as monarch_transaction_id,
    (data ->> '$.date')::date as transaction_date,
    (data ->> '$.amount')::double as amount,
    (data ->> '$.pending')::boolean as is_pending,
    (data ->> '$.isSplitTransaction')::boolean as is_split_transaction,
    data ->> '$.merchant.name' as merchant_name,
    data ->> '$.merchant.id' as monarch_merchant_id,
    data ->> '$.notes' as notes,
    data ->> '$.category.id' as monarch_category_id,
    data ->> '$.account.id' as monarch_account_id,
    last_synced_at
from {{ source('monarch', 'raw_monarch_transactions') }}
where (data ->> '$.hideFromReports')::boolean = false
