# Savings in the regime comparison, 1.3.9

The regime comparison ends with a line such as "saves Rs. 42,810". From 1.3.9, on a return,
that figure is the difference between the two amounts payable or refundable, which is what
a filer pays less or receives more.

## What changed

The return rounds the amount payable or refundable to the nearest ₹10
([section 288B](https://wm.incometaxindia.gov.in/w/section-288b)). Earlier versions
compared the two regime totals, tax with interest and fees, before that rounding. Versions
1.3.6 to 1.3.8 carried those totals in whole rupees and showed no saving when both regimes
settled at the same amount, so their figure could sit up to ₹10 from the real difference.

| Return | New regime settles at | Old regime settles at | 1.3.8 said | 1.3.9 says |
|---|---|---|---|---|
| The bundled example | ₹720 payable | ₹43,530 payable | saves ₹42,811 | saves ₹42,810 |
| Liabilities ₹1,17,028 and ₹1,17,025, TDS ₹1,15,003 | ₹2,030 payable | ₹2,020 payable | saves ₹3 | saves ₹10 |
| The same liabilities, TDS ₹1,15,000 | ₹2,030 payable | ₹2,030 payable | no saving | no saving |
| Liabilities ₹1,50,800 and ₹2,96,400, TDS ₹2,90,005 | ₹1,39,210 refundable | ₹6,400 payable | saves ₹1,45,600 | saves ₹1,45,610 |

## What did not change

- Tax, interest, fees, the amount payable or refundable, and the recommended regime.
- `comparison.new_total` and `comparison.old_total`, which stay the whole-rupee liabilities
  with interest and fees.
- Advance-tax plans. A plan settles nothing, so its saving stays the gap between the two
  annual totals.

When the difference shown is not the gap between the two totals, the comparison note says
the regimes are compared on the amounts payable or refundable.

## Check an existing result

Nothing needs refiling. To see the new figure, keep the original filing date, due date and
challan dates in the input and run the engine again. A file with no `filing_date` is computed
as filed today, which can change interest, the late fee and the regimes open to you. New
computation JSON identifies engine `1.3.9` or later.
