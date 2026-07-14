-- hledger-shaped postings: one row per hledger transaction, with both sides
-- of the double-entry posting already resolved to hledger account paths.
-- Convention: docs/data-model.md.
--
-- expense/income: expenses|revenue:group-slug:category-slug vs. the mapped account.
-- transfer: Monarch gives us TWO single-sided records per real-world transfer
--   (one per account, opposite-signed, nearby date). We match them into ONE
--   real two-sided assets/liabilities <-> assets/liabilities posting.
--   Unmatched transfer legs fall back to a visible equity:unmatched-transfers
--   placeholder rather than a clearing account (see docs/data-model.md —
--   match-and-merge is the real plain-text-accounting convention, not a
--   shared clearing account).
--
-- Opening balances: dbt/finance/seeds/opening_balances.csv has a real,
-- statement-verified balance per account as of a specific date (per-account,
-- not a single global date — see that seed's comments). Each account's
-- transactions are filtered to only include activity ON OR AFTER its own
-- opening_date, and one equity:opening-balances posting per account seeds
-- the starting balance — otherwise pre-opening-date activity would be
-- double-counted against a balance that already reflects it.

with transactions as (
    select * from {{ ref('stg_monarch_transactions') }}
),

categories as (
    select * from {{ ref('stg_monarch_categories') }}
),

accounts as (
    select * from {{ ref('account_mapping') }}
),

opening_balances as (
    select * from {{ ref('opening_balances') }}
),

joined as (
    select
        t.monarch_transaction_id,
        t.transaction_date,
        -- Monarch's amount sign is "negative = money left this account" from
        -- that account's own point of view — correct as-is for assets, but
        -- backwards for liabilities (spending on a credit card should INCREASE
        -- what you owe, i.e. move the liability further from zero in the
        -- opposite direction an asset would). Flip sign for liability
        -- accounts so double-entry polarity is correct on the ACCOUNT side.
        case
            when a.hledger_account like 'liabilities:%' then -t.amount
            else t.amount
        end as amount,
        -- The CATEGORY side must NOT inherit the liability flip above: a $50
        -- grocery expense is a $50 grocery expense whether paid from checking
        -- or a credit card. Always derive category_amount from this
        -- unflipped, original Monarch amount, never from `amount`.
        t.amount as original_amount,
        t.is_pending,
        t.merchant_name,
        t.notes,
        t.monarch_account_id,
        c.category_name,
        c.category_group_name,
        c.category_group_type,
        a.hledger_account as posting_account
    from transactions t
    left join categories c on t.monarch_category_id = c.monarch_category_id
    left join accounts a on t.monarch_account_id = a.monarch_account_id
    -- Only include activity on/after this account's own opening_date, to
    -- avoid double-counting against a balance that already reflects earlier
    -- history. Accounts with no opening_balances row (shouldn't happen if
    -- every account_mapping id also has a row there) are NOT filtered — that
    -- would silently exclude all their history, which is worse than including
    -- unverified older data. Verify seed completeness instead of relying on
    -- this fallback.
    left join opening_balances ob on t.monarch_account_id = ob.monarch_account_id
    where ob.opening_date is null or t.transaction_date >= ob.opening_date
),

-- fail loudly on unmapped accounts (docs/data-model.md: "Unmapped accounts
-- fail loudly"). Non-empty unmapped CTE surfaces via _unmapped_account_count
-- in the final output; treat any non-zero count as a build-blocking signal.
unmapped as (
    select distinct monarch_account_id
    from joined
    where posting_account is null
),

non_transfers as (
    select * from joined where category_group_type != 'transfer' or category_group_type is null
),

transfers as (
    select * from joined where category_group_type = 'transfer'
),

-- Candidate matches: opposite sign, same absolute amount, different account,
-- within 3 days. Rank candidates per transaction by date proximity, tie-break
-- by counterpart id for determinism.
transfer_candidates as (
    select
        a.monarch_transaction_id as txn_id,
        b.monarch_transaction_id as candidate_id,
        a.posting_account as account_a,
        b.posting_account as account_b,
        a.amount as amount_a,
        abs(a.transaction_date - b.transaction_date) as day_diff,
        row_number() over (
            partition by a.monarch_transaction_id
            order by abs(a.transaction_date - b.transaction_date), b.monarch_transaction_id
        ) as match_rank
    from transfers a
    join transfers b
        on a.amount = -b.amount
        and a.monarch_account_id != b.monarch_account_id
        and abs(a.transaction_date - b.transaction_date) <= 3
        and a.monarch_transaction_id != b.monarch_transaction_id
),

-- Keep only the best candidate per transaction, and only where the match is
-- mutual (each picks the other as its own best match) to avoid one-sided
-- greedy pairing when a transaction has multiple plausible counterparts.
transfer_matches as (
    select tc.txn_id, tc.candidate_id, tc.account_a, tc.account_b, tc.amount_a
    from transfer_candidates tc
    join transfer_candidates rc
        on tc.txn_id = rc.candidate_id
        and tc.candidate_id = rc.txn_id
        and rc.match_rank = 1
    where tc.match_rank = 1
),

-- One row per matched PAIR (not per transaction) — pick the lower id as the
-- canonical row to avoid emitting the same pair twice. category_name
-- distinguishes "Credit Card Payment" (settling a liability) from generic
-- "Transfer" (moving money between assets) — same matching mechanics, just
-- a distinct label so reports can separate the two (both still fall under
-- Monarch's transfer group.type; see docs/data-model.md).
matched_transfer_postings as (
    select
        t.monarch_transaction_id,
        t.transaction_date,
        t.is_pending,
        t.merchant_name,
        t.notes,
        t.posting_account as account_posting,
        t.amount as account_amount,
        m.account_b as category_posting,  -- the counterpart account IS the "other side" here
        -t.amount as category_amount,
        case
            when t.category_name = 'Credit Card Payment' then 'credit_card_payment_matched'
            else 'transfer_matched'
        end as category_group_type
    from transfers t
    join transfer_matches m on t.monarch_transaction_id = m.txn_id
    where t.monarch_transaction_id < m.candidate_id
),

unmatched_transfer_postings as (
    select
        t.monarch_transaction_id,
        t.transaction_date,
        t.is_pending,
        t.merchant_name,
        t.notes,
        t.posting_account as account_posting,
        t.amount as account_amount,
        case
            when t.category_name = 'Credit Card Payment' then 'equity:unmatched-credit-card-payments'
            else 'equity:unmatched-transfers'
        end as category_posting,
        -t.amount as category_amount,
        case
            when t.category_name = 'Credit Card Payment' then 'credit_card_payment_unmatched'
            else 'transfer_unmatched'
        end as category_group_type
    from transfers t
    left join transfer_matches m on t.monarch_transaction_id = m.txn_id
    where m.txn_id is null
),

non_transfer_postings as (
    select
        monarch_transaction_id,
        transaction_date,
        is_pending,
        merchant_name,
        notes,
        posting_account as account_posting,
        amount as account_amount,
        case
            when category_group_type = 'expense'
                then 'expenses:' || {{ slugify('category_group_name') }} || ':' || {{ slugify('category_name') }}
            when category_group_type = 'income'
                then 'revenue:' || {{ slugify('category_group_name') }} || ':' || {{ slugify('category_name') }}
            else 'expenses:uncategorized'
        end as category_posting,
        -- Always from original_amount (unflipped), NOT amount (liability-
        -- flipped) — see the joined CTE's comment on original_amount.
        -original_amount as category_amount,
        coalesce(category_group_type, 'uncategorized') as category_group_type
    from non_transfers
),

-- One posting per account: opening_balance on the account side, the
-- opposite amount on equity:opening-balances. Sign convention matches the
-- rest of this model — liabilities are positive amounts owed, so a
-- liability's opening balance posts as a positive account_amount here too
-- (the seed's opening_balance column is already entered as a positive
-- "amount owed" per docs/data-model.md's instructions to the user).
opening_balance_postings as (
    select
        'opening-balance-' || ob.monarch_account_id as monarch_transaction_id,
        ob.opening_date as transaction_date,
        false as is_pending,
        ob.display_name as merchant_name,
        cast(null as varchar) as notes,
        a.hledger_account as account_posting,
        ob.opening_balance as account_amount,
        'equity:opening-balances' as category_posting,
        -ob.opening_balance as category_amount,
        'opening_balance' as category_group_type
    from opening_balances ob
    join accounts a on ob.monarch_account_id = a.monarch_account_id
    where ob.opening_balance != 0
)

select *, (select count(*) from unmapped) as _unmapped_account_count from non_transfer_postings
union all
select *, (select count(*) from unmapped) as _unmapped_account_count from matched_transfer_postings
union all
select *, (select count(*) from unmapped) as _unmapped_account_count from unmatched_transfer_postings
union all
select *, (select count(*) from unmapped) as _unmapped_account_count from opening_balance_postings
