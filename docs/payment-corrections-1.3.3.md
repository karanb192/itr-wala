# Payment corrections in 1.3.3

Recheck a saved result from version 1.3.2 or earlier if any row applies. Both
FY 2025-26 and FY 2026-27 are affected and both remain supported. A corrected
result does not by itself mean a filed return needs revision: compare it with the
return you filed and any processing intimation.

| Affected input | Previous behaviour | Correction |
|---|---|---|
| A self-assessment payment made in an earlier month than the return was filed, or one that did not cover interest and the late fee | The whole payment reduced tax, so interest stopped on that amount | The payment is adjusted towards the late fee, then interest charged up to that day, then tax. Tax left unpaid keeps bearing interest until filing |
| A payment dated after the filing date, or before the income year began | Counted as paid in that return | Refused by the validator and the engine. A return claims only tax paid from the start of its year to the day it is filed |
| Form 16 components, the Form 16 gross total or Form 16 TDS entered, with `salary.gross` left out or zero | Salary taxed as zero, so the TDS showed as a refund, with no error or warning | Refused for returns. An advance-tax plan with no gross salary gets a warning |

Earlier versions showed too little interest in the first row, never too much.
In the second and third rows they showed a refund, or too little payable, that
the return could not claim. A result is unchanged when none of the three rows
applies: no payment dated outside that window, gross salary entered wherever
Form 16 figures are, and either no self-assessment payment or payments that each
covered the tax, interest and fee due on their own day.

## Why the order matters

The law fixes the order. [Section 140A(1), Explanation](https://wm.incometaxindia.gov.in/w/section-140a-64):
"the amount so paid shall first be adjusted towards the fee payable and thereafter
towards the interest payable as aforesaid and the balance, if any, shall be adjusted
towards the tax payable." [Section 234B(2)](https://wm.incometaxindia.gov.in/w/section-234b-40)
then charges interest on what the tax so paid leaves short. For Tax Year 2026-27 the
same rule is [section 266(3) of the Income-tax Act, 2025](https://egazette.gov.in/WriteReadData/2025/265620.pdf).

So a challan for exactly the tax, paid after interest has started, does not clear
the tax. It clears the interest and the fee first, and that much tax stays unpaid.

## Reproduced examples

Fictional FY 2025-26 returns, new regime, no tax deducted at source, no advance tax,
due date 31 July 2026. "Final" is the amount still payable when the return is filed.
Each row is pinned in `test_tax_engine.py` with the working in comments.

| Input | 1.3.2 | 1.3.3 |
|---|---:|---:|
| Interest income ₹20 lakh (tax ₹2,08,000). ₹2,08,000 paid 30 April, filed 28 July | Final ₹12,580 | Final ₹12,960 |
| Salary ₹20,75,000 (tax ₹2,08,000). ₹2,08,000 paid 5 August, filed 30 November | Final ₹27,980 | Final ₹29,660 |
| Other income ₹15 lakh (tax ₹1,09,200). ₹1,09,200 paid 20 May, filed 28 July | Final ₹7,700 | Final ₹7,850 |
| Interest income ₹20 lakh, filed 28 July, with a ₹2,08,000 challan dated 10 December entered | Final ₹18,820 | Refused. Without that challan the final is ₹2,26,820 |
| Form 16 salary ₹24 lakh and TDS ₹2,92,500, `salary.gross` left out | Refund ₹2,92,500 | Refused. With gross salary entered: tax ₹2,92,500, nothing payable |

Working for the first row: instalment interest ₹10,504 and one month of section 234B
interest, ₹2,080, were due on 30 April. The payment met that ₹12,584 first, so ₹12,584
of tax stayed unpaid. May to July adds ₹125 a month on ₹12,500: ₹375. ₹12,584 plus ₹375
is ₹12,959, rounded to ₹12,960.

## Checked against the department's utility

The return utility's own formulas for sections 234A and 234B apply each month's
payment to instalment interest, that month's 234A and 234B interest and the late
fee before any of it reduces tax. On 3,000 generated FY 2025-26 returns (new regime,
due date 31 July 2026, up to four self-assessment payments each) the engine's 234B
equals that formula in every case and its 234A in all but two. Version 1.3.2 differed
in 474 and 284 cases. In the two remaining cases 234B is not chargeable, yet the
utility's 234A formula still lets notional 234B interest absorb payments; the engine
follows the statute there and is lower by ₹96 in one case and ₹2 in the other. A gap
of that kind can exceed the ₹10 rounding tolerance, so reconcile it in the utility.

Instalment interest under section 234C still ignores when capital gains, dividends
and winnings arose. Payments now meet that interest first, so when such income arose
late in the year that interest may be overstated, and the later interest with it. The
engine marks those results with `interest_and_fees.unverified` and a note.

This compares one calculation component. It is not a full-return validation or a
CPC outcome, and the TY 2026-27 utility is not yet available to compare.

| File | SHA-256 |
|---|---|
| [Common Mac v1.2.5 ZIP](https://www.incometax.gov.in/iec/foportal/sites/default/files/2026-10/ITDe-Filing-2026-1.2.5.dmg_.zip) | `061a8e0db0d4a7f15a2b5c5fb48b5a75dc4607edb5701bdb25a8cc41cbd0bfae` |
| Embedded `projects_itr-offline_src_app_wrappers_itr2-lib-wrapper_module_ts.js` | `cc8550450c652c265471d2b06d1488fd431001e00648b85aabdda35b76713cd1` |
| Embedded `main.js` | `9e5d5f75356709b3db0dcdd234138d5c78e0c7c3421fe61a7b7196b92807bb06` |

The formulas are the `Formula` entries for
`PartB_TTI.ComputationOfTaxLiability.IntrstPay.IntrstPayUs234A` and `IntrstPayUs234B`.

## Check an existing result

1. Preserve the original input and output. Update through your [existing install route](rebate-correction.md#update-your-existing-install); new computation JSON identifies engine `1.3.3` or later.
2. Keep the original `financial_year`, filing date and challan dates. Do not substitute today's date for a historical return.
3. Remove any challan dated after the filing date; it belongs to a later demand or a revised return, not to this one.
4. Recompute. `interest_and_fees.payment_allocation` shows how each challan was split, how much tax stayed unpaid and any excess.
5. Compare with the filed return and any intimation. If interest was short-paid and no intimation has asked for it, reconcile the amount in the official utility or with a CA before paying.
