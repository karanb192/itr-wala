# Filing instructions corrected in 1.3.7

Version 1.3.7 changes the instructions the skill follows and adds one optional input, for a
minor child's interest. An existing input gives the same tax as version 1.3.6. A return can
still need a second look, because some instructions in version 1.3.6 and earlier could put a wrong figure or a
wrong form into a FY 2025-26 return, or leave a payment out of it.

## Who should recheck

| Recheck if | Earlier instruction | Now |
|---|---|---|
| A minor child's interest was added to a parent's income and the return uses the new regime | Take off ₹1,500 per child before entering it | Enter the full amount and list the child's share. The engine applies the exemption in the old regime only, because the new regime does not allow it: [s.115BAC(2)(i)](https://wm.incometaxindia.gov.in/w/section-115bac-7) |
| Old regime with education-loan interest (80E) | No time limit or lender condition was mentioned | Allowed for the year interest is first paid and the next seven, on a loan from a bank, a notified financial institution or an approved charity: [s.80E](https://wm.incometaxindia.gov.in/w/section-80e-59) |
| Old regime with electric-vehicle loan interest (80EEB) | No sanction date or lender condition was mentioned | Only loans from a bank or eligible NBFC, sanctioned from 1 April 2019 to 31 March 2023: [s.80EEB](https://wm.incometaxindia.gov.in/w/section-80eeb) |
| Old regime with rent claimed under 80GG | A declaration was called enough | Form 10BA must be filed before the return: [ITR-4 FAQ, Q31](https://www.incometax.gov.in/iec/foportal/help/all-topics/e-filing-services/file-itr-4-sugam-online) |
| You were unsure between ITR-3 and ITR-4 and filed ITR-4 | Pick the higher-numbered form | ITR-4 is the narrower form. Pick ITR-3 when in doubt |
| ITR-4 with lottery or game winnings, racehorse income or deferred start-up ESOP tax | These were missing from the ITR-4 exclusions | ITR-3: [ITR-4 FAQ, Q2](https://www.incometax.gov.in/iec/foportal/help/all-topics/e-filing-services/file-itr-4-sugam-online) |
| 44AD or 44ADA return where cash in hand was filled from the presumptive profit | Presumptive profit was called a defensible cash balance | Enter the actual balances as on 31 March: [notified ITR-4](https://www.incometax.gov.in/iec/foportal/sites/default/files/2026-04/Notification%20No.45_2026.pdf) |
| Tax was deducted on cash withdrawals under section 194N, and you added the withdrawal as income or left the credit out | Every TDS entry was said to mean income | The withdrawal is not income. Claim the credit and add nothing: [s.198](https://wm.incometaxindia.gov.in/w/section-198-63) |
| You paid advance or self-assessment tax and looked for it only in Form 26AS | 26AS was said to list these payments | They are in AIS and on the challan receipts. Check that every payment is in the return: [AIS FAQ, Q-6](https://www.incometax.gov.in/iec/foportal/ais-faq) |

Having two house properties is not a reason to recheck. ITR-1 and ITR-4 accept two for
AY 2026-27 ([ITR-1 FAQ](https://www.incometax.gov.in/iec/foportal/help/all-topics/e-filing-services/ITR1-FAQ?mobile-app=1)).
Earlier versions sent these users to ITR-2 or ITR-3, which remain valid forms for them.

## Check a return you already filed

1. Keep the saved input and output, and work on a copy.
2. Keep the original `financial_year`, `filing_date`, `due_date`, challan dates and the
   regime you filed in. If the filing date is missing the engine uses today, which can add
   a late fee and interest you never owed.
3. For the rows about income, loans, rent or a missed payment, correct only that entry, run
   the engine again, and compare the result with the filed return and any intimation.
4. The engine cannot check the rest. Compare those with the filed return itself: the form
   number, the ITR-4 exclusions, the cash and bank balances entered, and the Form 10BA
   acknowledgement and its date.

## If the filed return was wrong

A return filed for FY 2025-26, on time or belated, can be revised up to 31 March 2027, or
until the assessment is completed if that is earlier. From 1 January 2027 a revision
carries a fee of ₹1,000 when total income is up to ₹5 lakh and ₹5,000 above that
([ITR-1 FAQ, Q19 to Q21](https://www.incometax.gov.in/iec/foportal/help/all-topics/e-filing-services/ITR1-FAQ?mobile-app=1)).
This skill does not compute that fee or adjust for a refund already received, so confirm
both on the portal.

If you have not filed yet, this is not a revision. A belated return for FY 2025-26 closes
on 31 December 2026.

## A minor child's interest

Enter the full interest in `other_sources`, and list each child's share in
`income.minor_child_interest`. The engine exempts up to ₹1,500 per child in the old regime.
This can decide the regime when the two are close. The exemption on a child's other income,
such as dividends, is still not modelled.
