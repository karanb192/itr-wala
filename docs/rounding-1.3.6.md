# Rounding in 1.3.6

Version 1.3.6 rounds in the order the return form does. A saved result can move,
usually a little: annual tax by ₹10, interest by a few rupees and the final amount
payable or refundable by ₹10 to ₹30. A few move by more, described under
[Larger changes](#larger-changes). On 40,000 generated inputs the final amount changed
in about a quarter of results, and the recommended regime changed in 5, each to a
regime ₹10 to ₹30 cheaper in the amount payable.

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
| ₹10,000 advance-tax test, 90% test, late-filing and shortfall interest, payment split | On the ₹10 figure | On the whole-rupee figure |
| Instalment interest and its 12% and 36% safe harbours | On the ₹10 figure | On the form's own base, `tax.instalment_interest_base` |
| Regime comparison | ₹10 liability plus interest | Whole-rupee liability plus interest and fee |
| Amount payable or refundable | Rounded to ₹10 again | Rounded to ₹10, the only time |

The form's instalment base is slab tax before rounding plus the special-rate lines,
surcharge in the return's ratio, less the rebate, with cess, rounded once. All four
return forms build it this way. It usually sits within a rupee of the liability. It is
higher when a return has both the rebate and surcharge, because the form adds
surcharge before it takes off the rebate. With slab income of ₹12,00,000, an equity
LTCG of ₹50,00,000 and the whole liability of ₹6,97,126 paid on 10 June 2025, the form's
base is ₹7,03,366 and the utility charges ₹62 of instalment interest. Version 1.3.6
shows the same ₹62, with a warning that says why.

`tax.total_tax_liability` stays in the output as the whole-rupee liability to the
nearest ₹10. The text report's TOTAL TAX line and the comparison totals now show whole
rupees. When both regimes settle to the same amount payable after the final rounding,
the comparison treats them as level: the default regime stands and no saving is shown. Advance-tax plans report the annual liability and the advance-tax base in whole
rupees; their payment targets stay rounded to ₹10.

## Examples

Fictional FY 2025-26 returns of a resident under 60 in the new regime unless stated,
filed on 28 July 2026. Version 1.3.6 gives the figures of the department utility's
ITR-2 formulas in every row.

| Return | 1.3.5 | 1.3.6 and the utility |
|---|---|---|
| Old regime, other income ₹9,50,070, nothing paid | Liability ₹1,06,610, payable ₹1,16,250 | Liability ₹1,06,615, payable ₹1,16,260 |
| Other income ₹20,00,330, TDS ₹1,50,000 | Liability ₹2,08,090, payable ₹63,340 | Liability ₹2,08,086, payable ₹63,340 |
| Other income ₹15,00,250, TDS ₹99,240 | Instalment interest ₹505, payable ₹10,910 | Instalment interest ₹501, payable ₹10,900 |
| Other income ₹15,00,020, advance tax ₹39,260 on 10 June 2025 and ₹52 on 20 September 2025 | Instalment interest ₹1,973, payable ₹74,650 | Instalment interest ₹2,267, payable ₹74,950 |
| Other income ₹49,00,010, advance tax ₹9,82,800 on 10 June 2025 | No shortfall interest, payable ₹1,10,290 | Shortfall interest ₹4,368, payable ₹1,14,660 |

## Larger changes

Two tests turn on a single rupee, so the whole-rupee figure can change interest by far
more than ₹30.

- **Advance tax on a safe-harbour or 90% line.** In the fourth example the September
  payment is one rupee short of 36% of the form's base, which 1.3.5 tested on a ₹10
  figure and passed. In the fifth, ₹9,82,800 is exactly 90% of ₹10,92,000 and short of
  90% of the whole-rupee ₹10,92,003, so shortfall interest (section 234B) is due.
- **Tax after TDS within a few rupees of ₹10,000.** Advance tax and its interest apply
  from ₹10,000. A liability that 1.3.5 rounded across that figure gains or loses all of
  its instalment and shortfall interest.

Recheck a saved result if either describes it.

## Compared with the utility

The engine and the utility's ITR-2 formulas were run on the same generated FY 2025-26
returns.

| Returns | Final amount differs, 1.3.5 | Final amount differs, 1.3.6 |
|---|---|---|
| 3,000 with slab-rate income, both regimes, three age groups | 636 | 10 |
| 5,929 with advance tax placed on a 12% or 36% safe-harbour line | 1,745 | 0 |

In the first set 1.3.5 differed by ₹10 in 620 returns, ₹20 in 7, ₹30 in 1 and more in 8.
Instalment interest now equals the utility's in every return of both sets. On 3,018
new-regime returns with special-rate income, the whole-rupee liability is the utility's
figure in 3,009. On 2,503 more with advance tax paid, 1,019 of them with the rebate and
surcharge together, the liability is the utility's in 2,474, and in every one of those
all interest and the final amount are the utility's too.

Version 1.3.4 marked a payment near a safe-harbour line with
`234C_safe_harbour_edge`, because the engine and the utility could decide that test
differently. They no longer do, and the mark is no longer produced.

## What still differs

- **Super seniors just over ₹50 lakh in the new regime.** The utility's surcharge
  relief gives a different figure in 8 of the 3,000 returns. This version does not
  change surcharge relief.
- **Late-filing interest** is ₹14 and ₹30 below the utility's in 2 of the 3,000
  returns, both filed late with enough advance tax that no shortfall interest is due.
  This version does not change that.
- **Surcharge relief with special-rate income** just over a surcharge threshold
  differs in 8 of the 3,018 returns and 29 of the 2,503. It is unchanged here and
  tracked separately.
- **Income that arose late in the year.** The engine has no dates for capital gains,
  dividends or winnings and charges instalment interest as if they arose before the
  first instalment. Such results still carry `234C_income_timing`.
- **ITR-1 and ITR-4** charge instalment interest on the exact shortfall, where the
  engine and the ITR-2 and ITR-3 formulas drop the part below ₹100.

## Evidence

Checked on 17 December 2026 against the department's common offline utility for
AY 2026-27. The rounding order was read from its `Formula` entries for tax at normal
rates, the special-rate lines, cess, net tax liability, the balance payable and
instalment interest, and those formulas were run unmodified on the generated returns.

| File | SHA-256 |
|---|---|
| [Common Mac v1.2.5 ZIP](https://www.incometax.gov.in/iec/foportal/sites/default/files/2026-10/ITDe-Filing-2026-1.2.5.dmg_.zip) | `061a8e0db0d4a7f15a2b5c5fb48b5a75dc4607edb5701bdb25a8cc41cbd0bfae` |
| Embedded `projects_itr-offline_src_app_wrappers_itr2-lib-wrapper_module_ts.js` | `cc8550450c652c265471d2b06d1488fd431001e00648b85aabdda35b76713cd1` |

The generated returns and the scripts that run the department's formulas are not in
this repository. The counts above are for those fixed input sets, not a sample of real
filers. Rounding of the amount payable or refundable:
[section 288B](https://wm.incometaxindia.gov.in/w/section-288b).

## Check an existing result

1. Preserve the original input and output. Update through your [existing install route](rebate-correction.md#update-your-existing-install); new computation JSON identifies engine `1.3.6` or later.
2. Keep the original `financial_year`, filing date and challan dates.
3. Recompute, then compare the liability, interest and the amount payable with the return you filed and any intimation. A return prepared in the department's utility already carries the utility's rounding.
4. An old estimate from this tool does not prove an overpayment or an underpayment, and this comparison does not establish how a filed return was processed.
