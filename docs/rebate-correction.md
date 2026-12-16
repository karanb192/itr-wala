# FY 2025-26 new-regime rebate with special-rate income

The new-regime rebate (section 87A) removes up to ₹60,000 of slab tax when income is
within ₹12 lakh. The section says "total income". The department's own AY 2026-27
return tools test the limit on income taxed at slab rates and leave special-rate
income out: equity and other capital gains taxed at special rates, crypto (VDA)
gains and winnings. On a return with both kinds of income the two tests can differ
by ₹62,400 or more.

**From version 1.3.5, itr-wala shows the department's figure for FY 2025-26 and
prints the other figure beside it with a warning.** Versions 1.3.0 to 1.3.4 showed
only the higher figure, and this page told affected users to pay the difference and
file a revised return. That advice is withdrawn. If you followed it, read
[If you acted on a 1.3.0 to 1.3.4 figure](#if-you-acted-on-a-130-to-134-figure).

## What each version shows

| Version | FY 2025-26 return (AY 2026-27) | Tax Year 2026-27 estimate |
|---|---|---|
| Before 1.3.0 (computation JSON says `engine_version: "1.2.0"`) | Lower figure only, no warning | Not supported |
| 1.3.0 to 1.3.4 | Higher figure only | Higher figure only |
| 1.3.5 | Lower figure, with the higher beside it | Higher figure, with the lower beside it |

No return utility exists yet for Tax Year 2026-27, so its estimates keep the wording
of the section. An advance-tax plan built on the lower figure could fall short. In
the first example below, with no tax deducted at source, ₹9,750 is under the ₹10,000
advance-tax floor and would schedule no instalments at all.

## Check whether this affects your computation

The two figures differ only when all of these hold:

- New regime, FY 2025-26 or Tax Year 2026-27.
- The return has special-rate income: equity STCG or LTCG, other LTCG, VDA gains
  or winnings. Equity LTCG within the ₹1,25,000 exemption still counts.
- Total income is above ₹12 lakh.
- Income without the special-rate part is above ₹4 lakh and under ₹12,70,590. Up to
  ₹12 lakh the lower figure gives the full rebate. Above it the lower figure gives
  marginal relief, which runs out at ₹12,70,590.

Slab-only income, old-regime computations and returns with total income within
₹12 lakh get the same figure on both tests.

These fictional examples have gross salary ₹12,75,000, which is ₹12,00,000 after the
standard deduction, no other deductions and the additional income shown. Amounts are
annual tax including cess, before interest and fees, for FY 2025-26.

| Additional income | Department's tools: 1.3.5 leads with this | Section's wording: shown beside it | Difference |
|---|---:|---:|---:|
| Equity LTCG ₹2,00,000 | ₹9,750 | ₹72,150 | ₹62,400 |
| Equity LTCG ₹1,00,000 | ₹0 | ₹62,400 | ₹62,400 |
| Equity STCG ₹20,000 | ₹4,160 | ₹20,800 | ₹16,640 |
| VDA gain ₹1,00,000 | ₹31,200 | ₹93,600 | ₹62,400 |
| Winnings ₹50,000 | ₹15,600 | ₹52,000 | ₹36,400 |
| Equity LTCG ₹50,00,000 | ₹6,97,130 | ₹7,65,770 | ₹68,640 |
| VDA gain ₹6,00,00,000 | ₹2,34,00,000 | ₹2,34,78,000 | ₹78,000 |

With gross salary ₹12,85,000 and equity LTCG ₹2,00,000, slab income is ₹12,10,000.
The department's tools give ₹20,150 and the section's wording ₹73,710, a ₹53,560
difference.

The ₹62,400 is the ₹60,000 rebate plus 4% cess. Surcharge makes it ₹68,640 at 10% or
₹78,000 at 25%. The first column was checked against the ITR-2 formulas of the
department's utility, run on these same returns. The utility shows the ₹50 lakh row
as ₹6,97,126, before the final rounding to ten rupees.

## Why 1.3.5 leads with the department's figure

The department's utility computes the return, so its figure is the one a filer sees
when filing. Four department tools test the limit the same way for AY 2026-27:

1. **The common offline utility**, version 1.2.5. The rebate formulas of all four
   return forms subtract special-rate income before testing ₹12,00,000. ITR-1 and
   ITR-4 subtract the equity LTCG those forms carry, ITR-2 and ITR-3 all special-rate
   income. Marginal relief is computed from tax at normal rates alone.
2. **The ITR-2 Excel utility**, version 1.5. Its rebate cell tests ₹12,00,000 against
   a total-income figure from which special-rate income has been subtracted. The
   earlier years' formula, still in the same sheet, tested total income.
3. **The ITR-1 and ITR-4 validation rules.** New regime, ITR-1 rule 191: "Rebate u/s
   87A is claimed by Resident Individual having Total income excluding LTCG of more
   than Rs.12,70,590". ITR-4 rule 227: "Assessee with total income excluding LTCG
   exceeding Rs.1200000 subject to marginal rebate (if any) cannot claim Rebate u/s
   87A". The old-regime rules in the same files say "including LTCG".
4. **The portal's tax calculator**, which applies the same test in its AY 2026-27
   code.

The department has also stated the reading in words. CBDT Circular 13/2025 says
special-rate incomes "are not included while determining the chargeability to tax
under section 115BAC(1A)", and that clause (b) of the proviso to section 87A "is
applicable to incomes chargeable to tax under section 115BAC(1A)". In the Bombay High
Court it argued, about the earlier ₹7 lakh limit, that the limit "would only mean
such total income which falls under clause (1A) of Section 115BAC and would not
include total income falling under other provisions of Chapter 12".

What stands against it:

- Section 87A, as amended by Finance Act 2025, says "total income", and so do ITR-2
  validation rule 484 and ITR-3 rule 988.
- No court has decided the point. The Bombay High Court wrote that "we have not
  examined whether the stand of the revenue or the petitioners is correct" and left
  eligibility "to the authorities under the Act".
- A processed rebate is not final. Circular 13/2025 records that returns "had already
  been processed and rebate was allowed under section 87A of the Act on incomes
  chargeable to tax at special rates", that "rectifications have to be carried out to
  disallow such rebate", and that these "will result in demands getting raised". That
  was a different question about the same section.
- The maintainers have not seen a processing intimation for a return of this
  pattern. If yours has been processed, the two rebate amounts on the intimation, the
  one you claimed and the one computed, would settle what these sources cannot. Share
  only those figures and the split between slab income and special-rate income in an
  issue. Never post a PAN, a name or the document.

So the lower figure is what the department computes today, not a settled reading.
Keep the higher figure in view. If the department later applied the section's wording,
a demand could be the difference, with interest.

## If you acted on a 1.3.0 to 1.3.4 figure

1. Preserve the original input and output. Update through your
   [install route](#update-your-existing-install), restart the agent and recompute.
   New computation JSON reports `engine_version: "1.3.5"` or later and carries both
   figures under `tax.rebate_limit_alternative`.
2. Read the rebate line in the return you actually filed. A return prepared in the
   department's utility has that line computed by the utility, with the test
   described above, whatever an itr-wala estimate showed.
3. If you paid self-assessment tax to match the higher figure, set all your credits
   (TDS, TCS, advance tax and self-assessment tax) against the tax, interest and fee
   in the filed return. Only what is left over after all three is refundable. Check
   that the return and any intimation show that amount.
4. If you were about to file a revised return only because of the earlier advice
   here, that advice no longer stands. Whether to revise is a decision to take with
   the filed figures in hand, and with a CA when the amount matters. itr-wala does not
   prepare revised returns.
5. If the comparison moved you to the old regime, recompute. From 1.3.5 the
   comparison is marked provisional when the two figures point to different regimes.

An old estimate from this tool does not prove an overpayment or an underpayment, and
this page does not establish how a filed return was processed.

## Dates if you do revise

For AY 2026-27, a revised return is available until 31 March 2027 or completion of
assessment, whichever is earlier. A revision filed after 31 December 2026 attracts the
section 234-I fee: ₹1,000 up to ₹5 lakh total income, ₹5,000 above it. Verify the
submitted return within 30 days to preserve the upload date; a return never verified
is invalid. [Official verification FAQ](https://www.incometax.gov.in/iec/foportal/help/all-topics/e-filing-services/itr-v-faqs30-days-timeline-e-verification-returns-faq).

## Sources

| Source | Where |
|---|---|
| Section 87A as amended | [Finance Act 2025 s.20](https://egazette.gov.in/WriteReadData/2025/262125.pdf), corrected by [Finance Act 2026 s.161](https://egazette.gov.in/WriteReadData/2026/271439.pdf) |
| Common offline utility 1.2.5 | [Mac ZIP](https://www.incometax.gov.in/iec/foportal/sites/default/files/2026-10/ITDe-Filing-2026-1.2.5.dmg_.zip), SHA-256 `061a8e0db0d4a7f15a2b5c5fb48b5a75dc4607edb5701bdb25a8cc41cbd0bfae`; the `Formula` entries whose key ends in `Rebate87A` |
| ITR-2 Excel utility 1.5 | [ZIP](https://www.incometax.gov.in/iec/foportal/sites/default/files/2026-11/ITR2_AY_26-27_V1.5.zip), SHA-256 `9d85e8ff2cfdd5844a8572ccc67051098c4788b5803e51b141e9606aa32d0b9e`; sheet "Part B - TI TTI" |
| Validation rules, AY 2026-27 | [ITR-1](https://www.incometax.gov.in/iec/foportal/sites/default/files/2026-05/CBDT_e-Filing_ITR%201_Validation%20Rules_AY%202026-27.pdf) rules 23 and 191, [ITR-4](https://www.incometax.gov.in/iec/foportal/sites/default/files/2026-05/CBDT_e-Filing_ITR%204_Validation%20Rules_AY%202026-27.pdf) rules 51 and 227, [ITR-2](https://www.incometax.gov.in/iec/foportal/sites/default/files/2026-05/CBDT__e-Filing_ITR%202_Validation%20Rules_AY%202026-27_V1.0.pdf) rule 484, [ITR-3](https://www.incometax.gov.in/iec/foportal/sites/default/files/2026-06/CBDT_e-filing_ITR-3_Validation%20Rules_V1.0_AY%2026-27.pdf) rule 988 |
| Portal tax calculator | [Calculator](https://eportal.incometax.gov.in/iec/foservices/#/TaxCalc/calculator); its [script](https://static.incometax.gov.in/iec/foservices/assets/js/tax-calc/chunked/itdcalc.0dd9735f08e2e062.js), SHA-256 `09af0ac0dbb891357d4a00b5914f2a92917efbf83a4ca5e1329a23070147bebd` when read on 16 December 2026 |
| CBDT Circular 13/2025 | [Order under section 119, September 2025](https://wm.incometaxindia.gov.in/w/circular-no.-13-/2025-order-under-section-119-of-tbe-income-tax-act-1961-for-waiver-of-interest-payable-under-section-220-2-due-to-late-payment-of-demand-in-certain-cases) ([PDF](https://www.incometaxindia.gov.in/documents/20117/6507196/Waiver-of-interest-Circular-No-13-2025.pdf/4d6cabe2-437e-efd5-e70c-1ba6986f04a2?t=1764390378923)), paragraphs 1 and 2 |
| Bombay High Court | The Chamber of Tax Consultants v. Director General of Income Tax (Systems), PIL (L) 32465 of 2024, 24 January 2025, 2025:BHC-OS:1128-DB; Revenue's submissions paragraphs 17 and 18, order paragraph 64(iv). [Copy read](https://freefincal.com/wp-content/uploads/2025/02/PUBLIC-INTEREST-LITIGATION-L-NO.32465-OF-2024.pdf) |
| Revision dates and fee | [Finance Act 2026 ss.5 and 16](https://egazette.gov.in/WriteReadData/2026/271439.pdf), [official ITR-2 FAQ](https://www.incometax.gov.in/iec/foportal/help/all-topics/e-filing-services/itr-2/itr-2-faqs) |

The [regression tests](../skills/itr-wala/scripts/test_tax_engine.py) pin both
figures for both supported income years. In a comparison of 3,018 generated
new-regime returns with special-rate income, the engine's FY 2025-26 rebate is the
ITR-2 formula's figure in 2,718 and one rupee lower in 300, where the utility rounds
the slab tax to a rupee before the rebate.

## Update your existing install

Use the route you originally installed with. These commands fetch the published
default branch. After updating, run the self-test and confirm new computation JSON
reports `engine_version: "1.3.5"` or later. Stop if it still reports an older version.

| Install route | Update |
|---|---|
| Clone / install.sh | In the checkout, run `git pull --ff-only`, review the diff, then rerun `./install.sh` with the same agent and scope flags used originally. For a project install use `./install.sh --project /path/to/tax-project`. |
| Claude Code plugin | `claude plugin marketplace update itr-wala`, then `claude plugin update itr-wala@itr-wala`; restart Claude Code. |
| Codex plugin | `codex plugin marketplace upgrade itr-wala`, then `codex plugin add itr-wala@itr-wala`; restart Codex. |
| skills.sh | `npx skills update itr-wala`; choose the original installation scope. |

Install flags and scoped installations are documented in the [README](../README.md#install-options).
