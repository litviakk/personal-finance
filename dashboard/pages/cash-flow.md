---
title: Cash Flow
---

<Dropdown name=period defaultValue="month">
    <DropdownOption value="month" valueLabel="Monthly"/>
    <DropdownOption value="quarter" valueLabel="Quarterly"/>
    <DropdownOption value="year" valueLabel="Yearly"/>
</Dropdown>

```sql cash_flow_by_period
-- category_amount is positive for both income and expense (a $50 expense
-- shows as +50, regardless of which account paid for it — see
-- docs/data-model.md and fct_hledger_postings.sql's original_amount comment).
-- Income is negated to show as positive (money in); expenses are negated to
-- show as negative (money out), matching the requested income(+)/expense(-)
-- chart convention. net_savings is the sum of the two, already signed.
select
    date_trunc('${inputs.period.value}', transaction_date) as period,
    sum(case when category_group_type = 'income' then -category_amount else 0 end) as income,
    sum(case when category_group_type = 'expense' then -category_amount else 0 end) as expenses,
    sum(case when category_group_type = 'income' then -category_amount else 0 end)
        + sum(case when category_group_type = 'expense' then -category_amount else 0 end) as net_savings
from finance.fct_hledger_postings
where category_group_type in ('income', 'expense')
group by all
order by period
```

<BarChart
    data={cash_flow_by_period}
    x=period
    y={['income', 'expenses']}
    yLineAlt=net_savings
    chartAreaHeight={300}
    title="Income vs. Expenses"
/>

## Latest Period

```sql latest_period
select *
from ${cash_flow_by_period}
order by period desc
limit 1
```

<BigValue data={latest_period} value=income title="Income" fmt="usd"/>
<BigValue data={latest_period} value=expenses title="Expenses" fmt="usd"/>
<BigValue data={latest_period} value=net_savings title="Net Savings" fmt="usd"/>

## Breakdown by Category (Latest Period)

```sql category_breakdown
with latest as (
    select max(date_trunc('${inputs.period.value}', transaction_date)) as period
    from finance.fct_hledger_postings
)
-- Positive magnitude for both income and expense rows here (this is a "how
-- much per category" list, not a flow chart) — see cash_flow_by_period above
-- for the signed version used in the chart.
select
    category_posting,
    category_group_type,
    sum(abs(category_amount)) as total
from finance.fct_hledger_postings, latest
where category_group_type in ('income', 'expense')
and date_trunc('${inputs.period.value}', transaction_date) = latest.period
group by all
order by total desc
```

<DataTable data={category_breakdown} groupBy=category_group_type totalRow=true>
    <Column id=category_posting title="Category"/>
    <Column id=total fmt="usd"/>
</DataTable>
