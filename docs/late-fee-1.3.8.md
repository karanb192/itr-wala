# Late fee when income is within the basic exemption, 1.3.8

Versions up to 1.3.7 charged the late fee (section 234F) only when income was above the
basic exemption. A return can be mandatory below that too, and then a late one carries
the fee.

## Who is affected

A FY 2025-26 return filed after its due date, with income within the basic exemption, when
any of these applied during the year:

| Condition | What 1.3.8 does |
|---|---|
| TDS plus TCS of ₹25,000 or more, or ₹50,000 for residents aged 60 or more | Adds the fee itself |
| Business turnover above ₹60 lakh | Adds the fee when `filing_required` is true |
| Professional receipts above ₹10 lakh | Same |
| Savings-account deposits of ₹50 lakh or more | Same |
| Current-account deposits above ₹1 crore | Same |
| Foreign travel spending above ₹2 lakh | Same |
| Electricity bills above ₹1 lakh | Same |
| An asset or signing authority outside India, foreign RSUs included, held by an ordinarily resident person | Same |
| Income above the basic exemption before capital-gains relief under sections 54 to 54GB | Same |

The basic exemption is ₹4,00,000 in the new regime, and ₹2,50,000, ₹3,00,000 or ₹5,00,000 by
age in the old one. The fee in these cases is ₹1,000, because total income is within
₹5,00,000. The skill asks about every condition after the first when a late return falls here.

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
  filer answers "Yes" to filing under the seventh proviso; answer it truthfully.
- The last two conditions come from the fourth and sixth provisos. The utility's fee formula
  does not test them, so the portal can show no fee where the engine, following the section,
  shows ₹1,000.

## Tax Year 2026-27

The equivalent TDS condition for this year has not been verified, so the engine does not
apply it. `filing_required` works for both years.

## Check an existing result

Keep the original filing date, due date and challan dates, and run the engine again. New
computation JSON identifies engine `1.3.8` or later. A return prepared on the portal with
that question answered correctly already carries the fee.
