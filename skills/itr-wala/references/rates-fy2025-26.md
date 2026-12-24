# Rate card - FY 2025-26 (AY 2026-27), resident individuals

When to read this: while explaining a `tax_engine.py` result to the user, or answering "why is my tax X". **Never compute from this file** - `scripts/tax_engine.py` implements every rule below; this doc exists only so you can narrate its output accurately.

## Due dates (AY 2026-27), checked 3 October 2026

Finance Act 2026 split the non-audit deadline under s.139(1). The determinant
is the taxpayer's business/professional income and audit status, not the ITR
form number. See [Finance Act 2026 s.5](https://egazette.gov.in/WriteReadData/2026/271439.pdf).

| Filing | Deadline |
|---|---|
| No business/professional income, no audit | **31 Jul 2026** |
| Business/professional income, not liable to audit | **31 Aug 2026** |
| Audit cases (s.44AB), outside scope | 21 Nov 2026 (extended from 31 Oct) |
| Transfer pricing (s.92E) | 30 Nov 2026 |
| Belated return, s.139(4) | 31 Dec 2026; submit and e-verify by this date to avoid late verification crossing the cutoff |
| Revised return, s.139(5) | 31 Mar 2027 (extended by Finance Act 2026) |

- Audit extension: [CBDT Circular 07/2026 dated 28 September 2026](https://www.incometax.gov.in/iec/foportal/sites/default/files/2026-09/Circular-7-2026.pdf), audit report 21 October and return 21 November. Re-check official notifications before quoting any deadline; never carry an extension across years.
- Belated/revised limits are also subject to earlier assessment completion. Revisions from 1 January to 31 March 2027 attract s.234I fee ₹1,000 up to ₹5L total income, ₹5,000 above it. Revised-return workflow/fees are unsupported. Sources: [Finance Act s.5/16](https://egazette.gov.in/WriteReadData/2026/271439.pdf), [ITR-2 FAQ](https://www.incometax.gov.in/iec/foportal/help/all-topics/e-filing-services/itr-2/itr-2-faqs).
- **Belated return regime lock (s.115BAC(6)):** a no-business taxpayer cannot opt for the old regime after the s.139(1) due date. Business filers depend on a valid timely election, including a continuing prior-year option. Set `business_regime` only after checking the election/withdrawal history; omission makes the comparison provisional. [Department FAQ, Q7/12/21](https://www.incometax.gov.in/iec/foportal/help/all-topics/e-filing-services/form%2010-iea-faq).
- Pass an explicitly verified `due_date`. The engine defaults to 2026-07-31 without business income, 2026-08-31 with supported presumptive income.

## NEW regime (s.115BAC - the default)

| Slab (total income at slab rates) | Rate |
|---|---|
| 0 - 4,00,000 | 0% |
| 4,00,001 - 8,00,000 | 5% |
| 8,00,001 - 12,00,000 | 10% |
| 12,00,001 - 16,00,000 | 15% |
| 16,00,001 - 20,00,000 | 20% |
| 20,00,001 - 24,00,000 | 25% |
| > 24,00,000 | 30% |

- Standard deduction (salary/pension): **75,000**.
- **s.87A rebate: max 60,000.** The rebate offsets slab-rate tax only. The ₹12,00,000 limit is read two ways when a return has special-rate income. The engine leads with the department's AY 2026-27 return utilities, which test income WITHOUT special-rate income, and reports the tax on the section's "total income" wording beside it as `tax.rebate_limit_alternative`, with a warning. No court has decided between the two. Salary up to ₹12,75,000 with no other income yields zero tax on both. Sources: [both readings and the department's tools](https://github.com/karanb192/itr-wala/blob/main/docs/rebate-correction.md); [Finance Act 2025 s.20](https://egazette.gov.in/WriteReadData/2025/262125.pdf), as corrected by [Finance Act 2026 s.161](https://egazette.gov.in/WriteReadData/2026/271439.pdf).
- **87A marginal relief:** in the lead figure, above ₹12L of slab-rate income the deduction is slab-rate tax minus slab-rate income exceeding ₹12L. For slab-only income ₹12,10,000, tax before relief is ₹61,500, relief ₹51,500, then cess gives ₹10,400. On the section's wording the deduction is total income-tax minus total income exceeding ₹12L, capped at slab-rate tax; that is the figure reported beside the lead. Sources as above.
- Deductions surviving in new regime: employer NPS **s.80CCD(2) at 14% of Basic+DA** (govt AND private, FY 2025-26). No 80C/80D/80TTA/HRA/LTA/s.24(b) self-occupied interest; house-property loss cannot be set off against other heads. The engine warns when it drops these.
- **Retirement exemptions survive the new regime**: gratuity s.10(10), commuted pension s.10(10A), leave encashment s.10(10AA), retrenchment s.10(10B), VRS s.10(10C) - s.115BAC withdraws only 10(5)/10(13A)/most 10(14)/10(17)/10(32). Schema field `salary.exempt_retirement`, deducted in BOTH regimes; `salary.exempt_allowances` (HRA/LTA) stays old-regime-only.

## OLD regime (opt-in; business income needs Form 10-IEA)

| Slab | <60y | Senior 60-79 | Super-senior 80+ |
|---|---|---|---|
| Nil up to | 2,50,000 | 3,00,000 | 5,00,000 |
| 5% band | 2.5L - 5L | 3L - 5L | - (no 5% band) |
| 20% band | 5L - 10L | 5L - 10L | 5L - 10L |
| 30% | > 10L | > 10L | > 10L |

- Standard deduction **50,000**; actual professional tax paid is deductible, without an invented ₹5,000 engine cap. Source: [s.16(iii), employment-tax deduction](https://www.incometaxindia.gov.in/w/employees-benefits-allowable). Amounts above ₹2,500 trigger a validator warning to check arrears or multiple-State payments, not a deduction cap: [Constitution Article 276(2)](https://www.indiacode.nic.in/bitstream/123456789/19151/1/constitution_of_india.pdf).
- **s.87A: 12,500 if total income ≤ 5,00,000** - a hard cliff, NO marginal relief (income 5,00,010 loses the entire rebate; the ≤ test is on the s.288A-rounded figure, so 5,00,004 still qualifies). Threshold tested on total income including special-rate income. Engine applies the rebate against all tax except: (a) 112A LTCG - statutory bar, s.112A(6); (b) VDA (115BBH) and winnings (115BB/BBJ) tax - no statutory bar, but no ruling supports the claim and the utility denies it, so the engine takes the safe posture and excludes them (with a warning). 87A **against 111A/112 tax is allowed in the old regime**: the Finance Act 2025 denial amended only the new-regime proviso, and Bombay HC (Chamber of Tax Consultants) plus ITAT rulings back the claim - but CPC has disputed it in processing and **CBDT Circular 13/2025 takes the department's side**, so the engine warns to verify the portal accepts the figure before filing.
- **Basic-exemption absorption order vs 87A:** when unused basic exemption can absorb special-rate gains AND the rebate is in play, no fixed order is always cheapest (111A/112 tax is rebate-eligible, 112A tax is not) - the engine tries every order and keeps the lowest lawful tax.
- Chapter VI-A caps the engine enforces: 80C 1,50,000; 80CCD(1B) 50,000; 80TTA 10,000 (<60y) / 80TTB 50,000 (seniors, savings+FD); 80CCD(2) at **10%** of Basic+DA for private employers under old regime (14% govt); s.24(b) self-occupied interest 2,00,000; house-property loss set-off vs other heads capped at 2,00,000 (s.71(3A)).
- **s.24(b) caveat:** the 2,00,000 cap is aggregate across self-occupied properties, before combining rental income. It requires a loan taken on/after 1-Apr-1999 for purchase/construction completed within 5 years; for repair/renovation or pre-1999 loans the cap is **30,000**. The engine applies the aggregate 2,00,000 cap and warns; confirm the loan purpose. Source: [department house-property guide](https://incometaxindia.gov.in/tutorials/12.%20income-from-house-property.pdf).
- **s.71 set-off order:** house-property loss first absorbs the other slab heads. For the remainder, the engine tries the capital-gain allocation orders, preserves the 112A threshold while other gains remain, and keeps the lowest tax after rebate and surcharge. Loss still reduces the full gain at the income stage; the threshold applies to the remaining 112A gain. Mirror the reported allocation in the return. No set-off against VDA or winnings (s.115BBH(2), s.58(4)); unabsorbed eligible loss carries forward (Schedule CFL not tracked).

## Applied automatically in both regimes

- **Family pension, s.57(iia):** deduction of one-third of the pension, capped at **25,000** (new regime) / **15,000** (old regime) - the engine applies it to `other_sources.family_pension` and warns with the figure.
- **Relief u/s 89(1)** (salary arrears/advance): a transcribed figure from the Form 10E computation goes in top-level `relief_89`; the engine nets it after cess, which also shrinks the 234A/B/C base. **Form 10E must be e-filed before the return** or CPC disallows the relief.

## Surcharge and cess (both regimes)

The 10%/15% tiers are tested on TOTAL income; the 25%/37% tiers are tested on total income **excluding dividends and s.111A/112/112A income** (First Schedule clauses (c)/(d)):

| Test | Surcharge on income-tax |
|---|---|
| Total income > 50,00,000 | 10% |
| Total income > 1,00,00,000 | 15% |
| Income excluding dividend/CG > 2,00,00,000 | 25% |
| Income excluding dividend/CG > 5,00,00,000 | 37% old regime only - **new regime caps at 25%** |

- **Clause (e):** when total income crosses 2 crore only because of dividend/111A/112/112A income (the exclusive figure stays at or under 2cr), the surcharge is a **flat 15% on the entire tax** - never 25% on the salary side. The engine implements this.
- **15% surcharge ceiling** on tax attributable to dividends and capital gains u/s 111A/112/112A, regardless of total income. (Engine attributes top-slab-rate tax to dividends for this ceiling - an approximation it flags above 2 crore.)
- **Marginal relief on surcharge** at each threshold: the extra (tax+surcharge) over the tax at the threshold cannot exceed the income above the threshold. For the 25%/37% tiers the threshold is measured on the exclusive figure. Engine computes this.
- **Health & Education Cess: 4%** on (tax + surcharge), always, after rebate.

## Special rates

| Section | Income | Rate | Notes |
|---|---|---|---|
| s.111A | STCG, STT-paid equity/equity-MF (≤12m) | **20%** | post-23-Jul-2024 rate applies all FY |
| s.112A | LTCG, same assets >12m | **12.5% above 1,25,000** | exemption aggregates across all 112A gains for the FY; 31-Jan-2018 grandfathering still applies |
| s.112 | Other LTCG (property etc.) | **12.5%** no indexation | land/building bought on/before 22-Jul-2024: tax on that asset is CAPPED at 20% of the indexed gain (2nd proviso to s.112(1)(a)) - a tax-level cap, not a different gain figure. **Always feed the UNINDEXED gain** (that is what enters total income). The engine cannot apply the cap and warns; if 20% x indexed gain is lower, that asset needs the offline utility or a CA |
| s.115BBH | VDA/crypto | **30% flat** | cost of acquisition only; no loss set-off or carry-forward; no basic-exemption set-off; no 87A |
| s.115BB / s.115BBJ | Lottery, game shows, online-game winnings | **30% flat** | schema field `other_sources.winnings`; TDS arrives u/s 194B/194BA; no basic-exemption set-off, no deductions, no 87A; NOT excluded from the 25%-tier surcharge test and NOT under the 15% surcharge ceiling |

- Qualifying specified MF units bought on/after 1 Apr 2023 (s.50AA): always short-term, slab rate → engine's `stcg_slab` bucket.
- Residents may absorb unused basic exemption against 111A/112A/112 gains (never VDA). New regime absorbs highest-rate first; old regime evaluates the lawful orders because the rebate can change which is cheapest.
- Chapter VI-A deductions cannot be set against special-rate CG/VDA income (engine enforces).

## Interest and fees

- **s.234A** (late filing): 1% simple per month or part on the tax still unpaid, from the day after the due date to the filing date. Nil if a refund is due or everything was paid by the due date.
- **s.234B** (advance-tax default): applies only if assessed tax (liability − TDS/TCS) ≥ 10,000 AND advance tax paid < 90% of it. 1% per month or part on the shortfall from 1 Apr 2026 until it is paid.
- **Payments after the year** ([s.140A(1), Explanation](https://wm.incometaxindia.gov.in/w/section-140a-64); [s.234B(2)](https://wm.incometaxindia.gov.in/w/section-234b-40)): a self-assessment payment is adjusted first towards the late fee, then towards interest charged up to that day (234A, 234B, 234C), and only the balance towards tax. Tax left unpaid keeps bearing 234A/234B interest, so a challan for the bare tax does not stop interest. The engine reports the split for each challan in `interest_and_fees.payment_allocation`. The department's AY 2026-27 utility applies payments the same way, month by month; see [payment-corrections-1.3.3.md](https://github.com/karanb192/itr-wala/blob/main/docs/payment-corrections-1.3.3.md). One known difference: where 234B is not chargeable (advance tax ≥ 90%, or net tax under 10,000), that utility still lets notional 234B interest absorb payments when it computes 234A. The engine does not, so its 234A can be lower there (₹96 and ₹2 in the two cases found in 3,000); reconcile that case in the utility. Where capital gains, dividends or winnings are present, 234C may be overstated (next bullet) and the engine marks the result `interest_and_fees.unverified`.
- A payment dated after `filing_date`, or before the income year began, is refused: a return claims only tax paid from the start of its year to the day it is filed.
- **s.234C** (deferment): cumulative installments 15% / 45% / 75% / 100% by 15 Jun / 15 Sep / 15 Dec / 15 Mar. When interest on a FY 2025-26 return is worked out, a payment counts through 16 Jun 2025, 20 Sep 2025, 15 Dec 2025 and 16 Mar 2026, the days the department's AY 2026-27 utility uses. 15 June 2025 and 15 March 2026 were Sundays ([CBDT Circular 676](https://wm.incometaxindia.gov.in/w/676-circular-no.-676-dated-14-1-1994)); the 20 September day rests on the utility alone. See [instalment-dates-1.3.4.md](https://github.com/karanb192/itr-wala/blob/main/docs/instalment-dates-1.3.4.md). Shortfall charged 1% × 3 months (first three) or 1% × 1 month (March). Safe harbour: no Q1/Q2 interest if ≥12%/36% paid. Those lines, and each instalment, are tested on the return form's own base (`tax.instalment_interest_base`, see Rounding), as the department's utility does. Eligible timing exceptions are NOT modelled; quarterly data cannot be entered in the schema, so verify that part externally. For eligible 44AD/44ADA returns with salary or ordinary interest, version 1.3.2 estimates early-quarter interest using the ITR-3 component. Other eligible cases retain the March calculation. Treat engine interest as provisional and follow [mixed-income verification](advance-tax.md#mixed-income-verification). For estimates rather than return interest, use [advance-tax.md](advance-tax.md).
- **s.207(2) senior carve-out**: resident 60+ with no business/professional income owes no advance tax → no 234B/234C. Engine applies this automatically from `age_category`.
- **Rule 119A**: the base amount for 234A/B/C is rounded DOWN to a multiple of 100 before applying 1%.
- **s.234F late fee**: 5,000 if filed after the due date; **1,000 if total income ≤ 5,00,000**. The income-based filing obligation uses income **before Chapter VI-A deductions**, so deductions below the basic exemption do not cancel the fee. Income within the exemption does not cancel it either when a return is mandatory for another reason. The engine applies one of those itself: TDS plus TCS of 25,000 or more, 50,000 for residents who were 60 or more at any time in the year. It counts tax deducted, from the 26AS or AIS total when entered, not the credit claimed. For the rest, ask the user and set `filing_required` to true: business turnover above 60 lakh, professional receipts above 10 lakh, savings-account deposits of 50 lakh or more, current-account deposits above 1 crore, spending above 2 lakh on foreign travel for the user or anyone else (neighbouring countries and notified pilgrimages do not count), electricity bills above 1 lakh, an asset outside India (foreign RSUs included) that an ordinarily resident person owns, benefits from or has signing authority over (not a beneficiary whose income from it is taxed in the owner's hands), or income above the exemption before relief under sections 54 to 54GB. The department's utility does not test the last two, so the portal can show no fee there. Sources: [s.139(1)](https://www.incometaxindia.gov.in/w/section-139-59), [Rule 12AB](https://wm.incometaxindia.gov.in/w/rule-12ab), [s.234F](https://wm.incometaxindia.gov.in/w/section-234f).

## Rounding

- **s.288A**: total income rounded to the nearest 10 before slab tax; the slab portion is the rounded total less special-rate income, floored at zero. Special-rate buckets are not independently rounded to tens. **Tax lines**: slab tax, each special-rate line, surcharge after marginal relief and cess are each rounded to the rupee, as the return form carries them; their sum is `tax.net_tax_liability`, the whole-rupee figure that the ₹10,000 and 90% tests, late-filing and shortfall interest, the payment split and the regime comparison use. The comparison's `savings` on a return is the difference between the two amounts payable or refundable after that final rounding. Instalment interest (s.234C) uses the form's own base, `tax.instalment_interest_base`: slab tax before rounding plus the special-rate lines, surcharge in the return's ratio, less the rebate, with cess, rounded once; it can sit a rupee from the liability. See [rounding-1.3.6.md](https://github.com/karanb192/itr-wala/blob/main/docs/rounding-1.3.6.md). **s.288B**: the amount payable or refundable is rounded to the nearest 10, once; `tax.total_tax_liability` is the whole-rupee liability shown to the nearest 10. [Statute](https://www.incometaxindia.gov.in/w/section-288a).

Employer NPS uses `employer_type`: Central/State Government 14% in both regimes;
other employers 10% old, 14% new. Missing salary basis or employer classification
makes the affected output provisional. Medical-insurance claims have an absolute
1,00,000 ceiling, with family-specific eligibility still supplied from evidence.
[Department deduction limits](https://www.incometaxindia.gov.in/w/deductions).

## Sources

- https://cleartax.in/last-date-to-file-itr · https://taxguru.in/income-tax/ay-2026-27-itr-due-dates-finance-act-2026.html
- https://cleartax.in/s/income-tax-slabs · https://1finance.co.in/blog/old-tax-regime-slabs-fy-2025-26/
- https://tax2win.in/guide/section-87a · https://taxguru.in/income-tax/tax-planning-fy-2025-26-understanding-rebate-rules-ltcg-section-112a-new-regime.html · https://taxguru.in/income-tax/section-87a-rebate-stcg-111a-tax-planning-fy-2025-26.html
- https://cleartax.in/s/marginal-relief-surcharge · https://www.incometaxindia.gov.in/w/tax-rates%E2%80%8B
- https://cleartax.in/s/long-term-capital-gains-ltcg-tax · https://tax2win.in/guide/calculate-capital-gains-tax-on-shares · https://cleartax.in/s/cryptocurrency-taxation-guide
- https://cleartax.in/s/interest-imposed-by-income-tax-department-under-section-234c · https://www.taxbuddy.com/blog/section-234b-234c-interest-calculation · https://cleartax.in/s/late-tax-return
- https://www.taxbuddy.com/blog/80ccd-2-in-new-tax-regime

**Reminder: every rupee figure shown to the user must come from `tax_engine.py` output. If this doc and the engine ever disagree, the engine wins - and file a bug.**
