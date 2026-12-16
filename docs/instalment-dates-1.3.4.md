# Instalment dates in 1.3.4

Recheck a saved FY 2025-26 result from version 1.3.3 or earlier if advance tax was paid
on any of these days.

| Payment made on | Earlier versions | Version 1.3.4 |
|---|---|---|
| 16 June 2025 | Late for the June instalment | On time |
| 16 to 20 September 2025 | Late for the September instalment | On time |
| 16 March 2026 | Late for the March instalment, including the single instalment for 44AD and 44ADA | On time |

Earlier versions charged instalment interest (section 234C) on those payments. The
corrected figure is lower or the same, never higher. Version 1.3.3 could also carry
the extra interest into section 234B through its payment split, so the final amount
payable can fall by more than the 234C difference. Tax Year 2026-27 is unchanged, and
so are advance-tax plans, which keep the statutory dates.

## Why these days

The department's AY 2026-27 return utility counts a payment towards an instalment
through 16 June 2025, 20 September 2025, 15 December 2025 and 16 March 2026. All four
return forms it carries, ITR-1 to ITR-4, use the same days.

15 June 2025 and 15 March 2026 were Sundays. When the receiving bank is closed on the
last day, a payment on the next working day is on time and no interest under sections
234B and 234C is charged: [CBDT Circular 676 of 14 January 1994](https://wm.incometaxindia.gov.in/w/676-circular-no.-676-dated-14-1-1994),
applying section 10 of the General Clauses Act.

15 September 2025 was a Monday. The order behind the 20 September date was not
located, so that day rests on the utility alone. Since the utility is what computes the
interest on the return you file, the engine follows it.

## Reproduced examples

Fictional FY 2025-26 returns, new regime, no tax deducted at source, filed 28 July 2026.
Each row is pinned in `test_tax_engine.py` with the working in comments.

| Input | 1.3.3 | 1.3.4 |
|---|---:|---:|
| Other income ₹15 lakh (tax ₹1,09,200). Advance tax of ₹16,380, ₹32,760, ₹32,760 and ₹27,300 paid on 16 June, 20 September, 15 December and 16 March | Instalment interest ₹1,743 | ₹0 |
| The same return with the June payment made on 17 June | ₹1,743 | ₹489 |
| 44AD profit ₹20 lakh (tax ₹2,08,000), all paid on 16 March 2026 | ₹2,080 | ₹0 |
| The same return paid on 17 March 2026 | ₹2,080 | ₹2,080 |

Working for the first row under the old dates: ₹16,300 at 3% for June, ₹32,700 at 3%
for September and ₹27,300 at 1% for March, which is ₹489, ₹981 and ₹273.

## Checked against the department's utility

The utility's own section 234C formulas were run unmodified on 4,000 generated
FY 2025-26 returns with advance tax paid within a few days of each instalment date.

| Formula | Returns compared | 1.3.3 differs by more than ₹5 | 1.3.4 differs by more than ₹5 |
|---|---:|---:|---:|
| ITR-2, ordinary income | 3,428 | 915 | 0 |
| ITR-4, 44AD profit up to ₹50 lakh | 455 | 25 | 0 |

The differences that remain are rounding. The utility does not round the shortfall
down to ₹100 before charging interest, and it starts from the whole-rupee liability
where the engine starts from the figure rounded to ₹10. In 1.3.4 the two agree exactly
in 3,622 of the 3,883 returns and within ₹5 in the rest.

This compares one calculation component on returns with slab income only. It is not a
full-return validation or a CPC outcome. Capital gains, dividends and winnings still
need their timing checked, as `interest_and_fees.unverified` says.

| File | SHA-256 |
|---|---|
| [Common Mac v1.2.5 ZIP](https://www.incometax.gov.in/iec/foportal/sites/default/files/2026-10/ITDe-Filing-2026-1.2.5.dmg_.zip) | `061a8e0db0d4a7f15a2b5c5fb48b5a75dc4607edb5701bdb25a8cc41cbd0bfae` |
| Embedded `projects_itr-offline_src_app_wrappers_itr2-lib-wrapper_module_ts.js` | `cc8550450c652c265471d2b06d1488fd431001e00648b85aabdda35b76713cd1` |
| Embedded `projects_itr-offline_src_app_wrappers_itr4-lib-wrapper_module_ts.js` | `875b45644c2f057499725e47c2379034867c578619c4908abde1fd172b3f4519` |

The formulas are the `Formula` entries whose key ends in `IntrstPayUs234C`.

## Check an existing result

1. Preserve the original input and output. Update through your [existing install route](rebate-correction.md#update-your-existing-install); new computation JSON identifies engine `1.3.4` or later.
2. Keep the original `financial_year`, filing date and challan dates.
3. Recompute and compare the interest with the filed return and any intimation. The assumptions in `interest_and_fees` name the days used.
4. The return you filed was computed by the portal, which used these days. If you paid interest on this tool's earlier estimate, any excess shows there as a refund. An old estimate from this tool does not prove an overpayment.
