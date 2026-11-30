# Mixed presumptive return interest in 1.3.2

If you saved a FY 2025-26 return from 1.3.1 or earlier, preserve the input and output and rerun the same income, payment dates and original filing date. Check that the new JSON reports `engine_version` 1.3.2. Reconcile section 234C, final payable/refund and any regime savings with the return form you actually use.

The correction covers regular-age residents with eligible 44AD/44ADA profit plus salary, savings interest or fixed-deposit interest, in either regime. The engine uses the ITR-3 component for this estimate. The standard salary deduction is included. A house-property entry, capital gains, dividends, winnings, family pension, other miscellaneous income, applied Chapter VI-A deductions or section 89 relief takes the return outside this calculation. Those mixed returns retain the provisional statutory March calculation. The JSON and text flag affected results for verification.

For the first three quarters the utility removes presumptive profit from taxable income. It applies the actual annual return's rebate and effective surcharge to the quarterly slab tax, adds cess and subtracts withholding and tax collected at source. March includes all income. The component counts payments through 16 June, 20 September, 15 December and 16 March for this income year. These are historical calculation cutoffs. The payment planner continues to show the statutory March target for eligible presumptive filers in both years, with external verification for mixed income. TY 2026-27 return-utility behaviour remains unverified.

## Worked examples

All rows use fictional FY 2025-26 returns under the new regime with no withholding. The first two paid ₹3 lakh in March. The third paid ₹20 lakh. The figures are instalment interest only.

| Gross salary | Presumptive profit | Engine 1.3.1 | Engine 1.3.2 / ITR-3 | ITR-4 |
|---|---:|---:|---:|---:|
| ₹15 lakh | ₹8 lakh | ₹0 | ₹3,945 | ₹3,949 |
| ₹12.75 lakh | ₹8 lakh | ₹0 | ₹2,523 | ₹2,527 |
| ₹15 lakh | ₹45 lakh | ₹0 | ₹4,338 | Outside the form’s income limit |

At ₹12.75 lakh salary the salary-only calculation would receive a rebate. The actual mixed return receives none. In the last row the annual income attracts surcharge even though salary alone would fall below the threshold.

The components also distinguish a ₹15 lakh dividend received before 15 June from the same dividend first received just before a full 10 March payment. With ₹8 lakh of 44AD profit, ITR-3 gives ₹4,419 and ₹0 respectively. The engine accepts annual dividend totals, so both cases receive a provisional March calculation and a verification warning. Use the income receipt dates in the official form before filing.

The comparison uses the unmodified ITR-3 and ITR-4 interest functions with fictional intermediate return fields. It does not establish full-return validation or CPC processing. For the taxpayer-level March rule see [section 234C](https://wm.incometaxindia.gov.in/w/section-234c-35) and [sections 408 and 425 of the amended 2025 Act](https://www.incometaxindia.gov.in/documents/d/guest/income_tax_act_2025_as_amended_by_fa_act_2026-pdf). [Historical ITR-3 instructions, Annexure 5](https://www.incometax.gov.in/iec/foportal/sites/default/files/2021-05/Instructions_ITR3_AY2021_22.pdf) describe allocating presumptive profit to March.

## Sources and reproduction identifiers

The [official download page](https://www.incometax.gov.in/iec/foportal/downloads/income-tax-returns)
supplied these files. Version and hashes pin the inspected bytes.

| File | SHA-256 |
|---|---|
| [Common Mac v1.2.5 ZIP](https://www.incometax.gov.in/iec/foportal/sites/default/files/2026-10/ITDe-Filing-2026-1.2.5.dmg_.zip) | `061a8e0db0d4a7f15a2b5c5fb48b5a75dc4607edb5701bdb25a8cc41cbd0bfae` |
| [ITR-3 Excel v1.4 ZIP](https://www.incometax.gov.in/iec/foportal/sites/default/files/2026-10/ITR3_AY_26-27_V1.4.zip) | `01aa8e5c3275097ebec5a251d815467f0df6fc7705c397b16de58417ca6e586a` |
| [ITR-4 Excel v1.2 ZIP](https://www.incometax.gov.in/iec/foportal/sites/default/files/2026-08/ITR4_AY_26-27_V1.2.zip) | `8d3bdd230ae0e38cd6f79227e3d0aad3522d34580df3b51027cebb516fc436c0` |

The Mac executable embeds its frontend files under `frontend/dist/itr-offline/`.
The ITR-3 formula is the `Formula` entry for
`PartB_TTI.ComputationOfTaxLiability.IntrstPay.IntrstPayUs234C`.
The ITR-4 formula is the `Formula` entry for
`Total_Tax_Liability.Computatin_of_Tax.IntrstPayUs234C`.
Both use `JSONService.round` and `JSONService.dateDiff` from `main.js`.

| Extracted JavaScript file | SHA-256 |
|---|---|
| `projects_itr-offline_src_app_wrappers_itr3-lib-wrapper_module_ts.js` | `b6433737975a20e02f37eec755b5810791b730b65efb9e6c6bbe8149b8049598` |
| `projects_itr-offline_src_app_wrappers_itr4-lib-wrapper_module_ts.js` | `875b45644c2f057499725e47c2379034867c578619c4908abde1fd172b3f4519` |
| `main.js` | `9e5d5f75356709b3db0dcdd234138d5c78e0c7c3421fe61a7b7196b92807bb06` |
