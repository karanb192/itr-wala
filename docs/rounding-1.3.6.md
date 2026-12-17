# Rounding in 1.3.6

Version 1.3.6 rounds in the order the return form does. Almost any saved result can
move, by a small amount: annual tax by ₹10, interest by a few rupees and the final
amount payable or refundable by ₹10 to ₹30. No regime recommendation changed in 40,000
generated inputs.

## What changed

Earlier versions rounded the annual tax to ₹10, worked interest and the advance-tax
tests on that figure, and rounded again at the end. The return form carries tax in whole
rupees and rounds to ₹10 once, at the amount payable or refundable (section 288B).

| Step | Through 1.3.5 | Version 1.3.6, as the return form |
|---|---|---|
| Slab tax, and tax on each special-rate line | Unrounded | Each rounded to the rupee |
| Surcharge after marginal relief | Unrounded | Rounded to the rupee |
| Cess | 4% of an unrounded figure | 4% of the whole-rupee tax and surcharge, rounded to the rupee |
| Annual tax liability | Rounded to ₹10 | Whole rupees, reported as `tax.net_tax_liability` |
| ₹10,000 advance-tax test, 90% test, instalment targets and the 12% and 36% safe harbours | On the ₹10 figure | On the whole-rupee figure |
| Amount payable or refundable | Rounded to ₹10 again | Rounded to ₹10, the only time |

`tax.total_tax_liability` stays in the output as the whole-rupee liability rounded to
₹10. Advance-tax plans report the annual liability and the advance-tax base in whole
rupees; their payment targets stay rounded to ₹10.

## Examples

Fictional FY 2025-26 returns of a resident under 60, filed on 28 July 2026. The last
column is the department utility's ITR-2 formulas run on the same return.

| Return | 1.3.5 | 1.3.6 | Utility |
|---|---|---|---|
| Old regime, other income ₹9,50,070, nothing paid | Liability ₹1,06,610, payable ₹1,16,250 | Liability ₹1,06,615, payable ₹1,16,260 | ₹1,06,615 and ₹1,16,260 |
| New regime, other income ₹15,00,020, advance tax ₹39,260 on 10 June 2025 and ₹52 on 20 September 2025 | Liability ₹1,09,200, instalment interest ₹1,973, payable ₹74,650 | Liability ₹1,09,203, instalment interest ₹2,267, payable ₹74,950 | ₹1,09,203, ₹2,267 and ₹74,950 |
| New regime, other income ₹20,00,330, TDS ₹1,50,000 | Liability ₹2,08,090, payable ₹63,340 | Liability ₹2,08,086, payable ₹63,340 | ₹2,08,086 and ₹63,340 |
| New regime, other income ₹15,00,250, TDS ₹99,240 | Instalment interest ₹505, payable ₹10,910 | Unchanged | Interest ₹501, payable ₹10,900 |

In the second row the September payment is one rupee short of the 36% line on the
whole-rupee liability. Version 1.3.5 tested the line on ₹1,09,200 and showed no
September interest. The last row is a difference that remains, described below.

## Compared with the utility

The engine and the utility's ITR-2 formulas were run on the same generated FY 2025-26
returns.

| Returns | Final amount differs, 1.3.5 | Final amount differs, 1.3.6 |
|---|---|---|
| 3,000 with slab-rate income, both regimes, three age groups | 636 | 11 |
| 5,929 with advance tax placed on a safe-harbour line | 1,745 | 1 |

On 3,018 new-regime returns with special-rate income, the whole-rupee liability is the
utility's figure in 3,009.

## What still differs

- **Instalment interest base.** The utility works instalment interest on tax and cess
  rounded together, which can sit a rupee from the liability. That moves instalment
  interest by ₹3, and the final amount by ₹10, in 1 of the 3,000 returns above. The
  last row of the examples is another case.
- **Late-filing interest** is ₹14 and ₹30 below the utility's in 2 of the 3,000
  returns, both filed late with enough advance tax that no shortfall interest is due.
  This version does not change that.
- **Safe-harbour edge.** A payment within ₹1 of the 12% or 36% line still carries
  `234C_safe_harbour_edge` under `interest_and_fees.unverified`, because that rupee can
  decide the test. Earlier versions marked payments within ₹5. The one return that
  still differs in the second set carries the mark.
- **Super seniors just over ₹50 lakh in the new regime.** The utility's surcharge
  relief gives a different figure in 8 of the 3,000 returns. This version does not
  change surcharge relief.
- **Surcharge relief with crypto gains or winnings** just over a surcharge threshold
  differs in 8 of the 3,018 returns. It is unchanged here and tracked separately.
- **ITR-1 and ITR-4** charge instalment interest on the exact shortfall, where the
  engine and the ITR-2 and ITR-3 formulas drop the part below ₹100.

## Evidence

Checked on 17 December 2026 against the department's common offline utility for
AY 2026-27. The rounding order was read from its `Formula` entries for tax at normal
rates, the special-rate lines, cess, net tax liability and the balance payable.

| File | SHA-256 |
|---|---|
| [Common Mac v1.2.5 ZIP](https://www.incometax.gov.in/iec/foportal/sites/default/files/2026-10/ITDe-Filing-2026-1.2.5.dmg_.zip) | `061a8e0db0d4a7f15a2b5c5fb48b5a75dc4607edb5701bdb25a8cc41cbd0bfae` |
| Embedded `projects_itr-offline_src_app_wrappers_itr2-lib-wrapper_module_ts.js` | `cc8550450c652c265471d2b06d1488fd431001e00648b85aabdda35b76713cd1` |

Rounding of the amount payable or refundable: [section 288B](https://wm.incometaxindia.gov.in/w/section-288b).

## Check an existing result

1. Preserve the original input and output. Update through your [existing install route](rebate-correction.md#update-your-existing-install); new computation JSON identifies engine `1.3.6` or later.
2. Keep the original `financial_year`, filing date and challan dates.
3. Recompute, then compare the liability, interest and the amount payable with the return you filed and any intimation. A return prepared in the department's utility already carries the utility's rounding.
4. An old estimate from this tool does not prove an overpayment or an underpayment, and this comparison does not establish how a filed return was processed.
