---
title: Transactions
---

```sql transactions_list
select
    transaction_date,
    merchant_name,
    category_posting,
    account_posting,
    account_amount,
    is_pending
from finance.fct_hledger_postings
where category_group_type in ('expense', 'income')
order by transaction_date desc, monarch_transaction_id desc
limit 200
```

<DataTable data={transactions_list} groupBy=transaction_date rows=15>
    <Column id=merchant_name title="Merchant"/>
    <Column id=category_posting title="Category"/>
    <Column id=account_posting title="Account"/>
    <Column id=account_amount title="Amount" fmt="usd"/>
    <Column id=is_pending title="Pending"/>
</DataTable>
