# Late fee when income is within the basic exemption, 1.3.8

Versions up to 1.3.7 charged the late fee (section 234F) only when income was above the
basic exemption. A return can be mandatory below that too, and then a late one carries
the fee.

## Who is affected

A FY 2025-26 return filed after its due date, with income within the basic exemption, when
any of these applied during the year:

| Condition | What 1.3.8 does |
|---|---|
| TDS plus TCS of ₹25,000 or more, or ₹50,000 for residents who were 60 or more at any time in the year | Adds the fee itself |
| Business turnover above ₹60 lakh | Adds the fee when `filing_required` is true |
| Professional receipts above ₹10 lakh | Same |
| Savings-account deposits of ₹50 lakh or more | Same |
| Current-account deposits above ₹1 crore | Same |
| Spending above ₹2 lakh on foreign travel, for yourself or anyone else. Neighbouring countries and notified pilgrimages do not count | Same |
| Electricity bills above ₹1 lakh | Same |
| An asset outside India, foreign RSUs included, that an ordinarily resident person owns, benefits from or has signing authority over. A beneficiary whose income from it is taxed in the owner's hands is excluded | Same |
| Income above the basic exemption before capital-gains relief under sections 54 to 54GB | Same |

The basic exemption is ₹4,00,000 in the new regime, and ₹2,50,000, ₹3,00,000 or ₹5,00,000 by
age in the old one. The fee in these cases is ₹1,000, because total income is within
₹5,00,000. The skill asks about every condition after the first when a late return falls here.

TDS means tax deducted during the year. The engine takes the 26AS total from `source_totals`,
else the AIS total, else the higher of the credit claimed and the Form 16 total. The result is
marked provisional when 26AS and AIS disagree, or `age_category` is missing, and the fee
depends on it.

## Example

Interest income of ₹3,00,000, TDS of ₹30,000, due 31 July 2026, filed 28 December 2026.

| | 1.3.7 | 1.3.8 |
|---|---|---|
| Tax | ₹0 | ₹0 |
| Late fee | ₹0 | ₹1,000 |
| Refund | ₹30,000 | ₹29,000 |

## Sources

- Who must file: [section 139(1), seventh proviso](https://wm.incometaxindia.gov.in/w/section-139-59)
  and [Rule 12AB](https://wm.incometaxindia.gov.in/w/rule-12ab).
- The fee: [section 234F](https://wm.incometaxindia.gov.in/w/section-234f).
- The department's AY 2026-27 offline utility (v1.2.5) charges the fee the same way. Its
  ITR-2 fee formula and this engine agreed on all 6,000 generated returns compared. There the
  filer answers "Yes" when only the seventh proviso requires the return.
- The last two conditions come from the fourth and sixth provisos, which require the return on
  their own. When one applies the answer is "No", even if TDS crossed its limit too. The
  utility's fee formula does not test them, so the portal can show no fee where the engine,
  following the section, shows ₹1,000.

## Tax Year 2026-27

The equivalent TDS condition for this year has not been verified, so the engine does not
apply it. `filing_required` works for both years.

## Check an existing result

1. Go through the conditions in the table. Set `filing_required` to true if any after the
   first applied.
2. Check that `age_category` is entered.
3. Keep the original filing date, due date and challan dates, and run the engine again. New
   computation JSON identifies engine `1.3.8` or later.

An unchanged file picks up only the TDS and TCS condition. If you filed on the portal and
answered the seventh-proviso question correctly, the fee is already in the return, except
under the last two conditions.
