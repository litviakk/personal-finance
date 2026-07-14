---
title: Accounts
---

```sql account_types
select
    am.hledger_account,
    am.display_name,
    a.account_type_name,
    a.is_asset
from finance.account_mapping am
left join finance.stg_monarch_accounts a on am.monarch_account_id = a.monarch_account_id
```

```sql daily_deltas
select
    transaction_date as day,
    sum(account_amount) as day_delta
from finance.fct_hledger_postings
where account_posting like 'assets:%' or account_posting like 'liabilities:%'
group by all
```

```sql net_worth_daily
select
    day,
    sum(day_delta) over (order by day) as net_worth
from ${daily_deltas}
order by day
```

```sql net_worth_latest
select * from ${net_worth_daily}
order by day desc
limit 1
```

<BigValue
    data={net_worth_latest}
    value=net_worth
    title="Net Worth"
    fmt="usd"
/>

<AreaChart
    data={net_worth_daily}
    x=day
    y=net_worth
    title="Net Worth Over Time"
    yAxisTitle="Net Worth"
/>

## Summary

```sql balances_by_type
select
    case
        when acct.account_type_name = 'brokerage' then 'Investments'
        when acct.account_type_name = 'depository' and acct.is_asset then 'Cash'
        when acct.account_type_name = 'credit' then 'Credit Cards'
        else upper(left(acct.account_type_name, 1)) || substr(acct.account_type_name, 2)
    end as account_group,
    case when acct.is_asset then 'Assets' else 'Liabilities' end as balance_sheet_side,
    acct.hledger_account,
    acct.display_name,
    sum(p.account_amount) as balance
from finance.fct_hledger_postings p
join ${account_types} acct on p.account_posting = acct.hledger_account
group by all
order by balance_sheet_side desc, account_group, balance desc
```

```sql balances_summary
select
    balance_sheet_side,
    account_group,
    sum(balance) as total
from ${balances_by_type}
group by all
order by balance_sheet_side desc, total desc
```

<DataTable data={balances_summary} groupBy=balance_sheet_side totalRow=true>
    <Column id=account_group title="Category"/>
    <Column id=total fmt="usd"/>
</DataTable>

## Accounts

<DataTable data={balances_by_type} groupBy=account_group>
    <Column id=display_name title="Account"/>
    <Column id=balance fmt="usd"/>
</DataTable>
