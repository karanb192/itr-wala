#!/usr/bin/env python3
"""Property-based fuzzer for both supported years and computation purposes.

Generates random schema-valid income.json inputs biased toward statutory
boundaries (slab edges, 87A thresholds, the 1,25,000 s.112A exemption,
surcharge tiers) and asserts invariants that must hold for every
resident-individual computation:

  1  compute() never raises on schema-valid input.
  2  Determinism: identical input -> byte-identical json.dumps output.
  3  Rounding: total_income and total_tax_liability are non-negative
     multiples of 10 (s.288A/288B); final_payable_or_refund is a multiple
     of 10.
  4  Bounds: rebate (s.87A / s.156) <= 60,000 (new) / 12,500 (old); interest >= 0;
     234F in {0, 1000, 5000}; surcharge marginal relief <= surcharge;
     rebate and its marginal relief never both positive.
  5  Cess equals 4% of (tax_after_rebate + surcharge - relief), rounded to the rupee.
  6  net_tax_liability equals its whole-rupee components exactly, and
     total_tax_liability is that figure rounded to ten.
  7  Regime comparison: savings == |new - old| and the recommendation is
     the cheaper regime.
  8  New-regime monotonicity: adding 1,000..1,00,000 of income to one field
     never lowers the new-regime total_tax_liability by more than 10 rupees,
     one s.288B rounding quantum - surcharge-tier tests run on the s.288A-
     rounded total income, so a bump can lawfully flip a tier boundary and
     land the rounded payable one quantum lower (old regime exempt: its
     5,00,000 87A rebate cliff is statutory).
  9  Advance-tax credits, eligibility, statutory schedule, dated payments and
     next unpaid target reconcile independently with the input.
 10  A presumptive label without positive presumptive income is rejected.
 11  Payments after the year: each one splits exactly into fee-and-interest,
     tax and excess, never more to charges than were charged or to tax than
     was due; paying more on the
     same day never raises interest and lowers the final figure by at least
     the extra amount (one s.288B quantum of tolerance).
 12  The new-regime rebate limit read the other way: the regime is computed
     and settled again on the other test, a second figure is reported with
     its warning exactly when the two annual taxes differ, it carries that
     tax, interest and final amount, and the reading that counts
     special-rate income in the limit is never the lower one.
 13  Settlement: whole-rupee liability plus interest and fee, less every
     credit and payment, rounds once to ten and equals the final figure.
 14  Declaring the interest as a minor child's lowers old-regime income by
     that interest or 1,500, never raises old-regime tax, and leaves
     new-regime tax alone.

Zero dependencies (Python 3.9+ stdlib). Fully deterministic for a given
--seed: every random draw flows from one random.Random(seed).

Usage:
    python3 fuzz_engine.py                        # 2000 cases, seed 42
    python3 fuzz_engine.py --cases 20000 --seed 7 --verbose
    python3 fuzz_engine.py --financial-year 2026-27 --purpose advance_tax

Exit 0: every invariant held. Exit 1: a shrunk repro JSON is printed for
each violated invariant (at most 5) with a per-invariant tally - save the
repro to a file and replay with `python3 tax_engine.py repro.json --json`.
Exit 2: the generator itself emitted schema-invalid input (fuzzer bug).
"""

import argparse
import copy
import json
import math
import random
import sys
from datetime import date, timedelta

if sys.version_info < (3, 9):
    sys.exit("itr-wala needs Python 3.9 or newer (found %d.%d)." % sys.version_info[:2])

import tax_engine
from validate_income import check as validate_check
from tax_years import YEARS

# ---------------------------------------------------------------------------
# Boundary-biased generators
# ---------------------------------------------------------------------------

# Rupee points where both supported years' rules bend: slabs, rebate thresholds,
# the 112A exemption, basic exemptions, surcharge tiers.
MAGIC_AMOUNTS = [
    0, 1,
    125_000, 250_000, 300_000, 400_000, 500_000,
    800_000, 1_000_000, 1_200_000, 1_275_000, 1_600_000,
    2_000_000, 2_400_000,
    5_000_000, 10_000_000, 20_000_000, 50_000_000,
]
DELTAS = [-1_000, -100, -10, -5, -1, 0, 1, 5, 10, 100, 1_000]
AMOUNT_CAP = 1_000_000_000            # 100 crore; the validator warns beyond
DEDUCTION_MAGIC = [0, 1, 10_000, 25_000, 50_000, 100_000, 150_000, 200_000, 500_000]

BUMP_FIELDS = ("salary.gross", "other_sources.other", "stcg_111a", "ltcg_112a", "vda")

MAX_SHOWN = 5          # repros printed per run
SHRINK_BUDGET = 500    # predicate evaluations per repro shrink


def rand_amount(rng):
    """Boundary-biased rupee amount: magic points +/- small deltas, else
    log-uniform across 1 .. 100 crore, else zero. Occasionally fractional
    (paise creep in real broker exports)."""
    roll = rng.random()
    if roll < 0.55:
        v = rng.choice(MAGIC_AMOUNTS) + rng.choice(DELTAS)
    elif roll < 0.90:
        v = int(math.exp(rng.uniform(0.0, math.log(AMOUNT_CAP))))
    else:
        v = 0
    if rng.random() < 0.05:
        v += 0.5
    return min(max(v, 0), AMOUNT_CAP)


def rand_deduction(rng):
    """Deduction-sized amount biased toward the Chapter VI-A caps."""
    if rng.random() < 0.6:
        v = rng.choice(DEDUCTION_MAGIC) + rng.choice(DELTAS)
    else:
        v = int(math.exp(rng.uniform(0.0, math.log(3_000_000))))
    return max(v, 0)


def rand_payment_date(rng, magic_dates, start, span_days):
    if rng.random() < 0.6:
        d = rng.choice(magic_dates) + timedelta(days=rng.randint(-3, 3))
    else:
        d = start + timedelta(days=rng.randint(0, span_days))
    return d.isoformat()


def rand_payments(rng, proxy, magic_dates, start, span_days):
    out = []
    for _ in range(rng.randint(1, 3)):
        if proxy > 0 and rng.random() < 0.6:
            amount = int(proxy * rng.uniform(0.0, 0.6))
        else:
            amount = rand_amount(rng)
        out.append({"date": rand_payment_date(rng, magic_dates, start, span_days),
                    "amount": amount})
    return out


def _sum_amounts(node):
    """Recursive sum of every number in a subtree - rough income proxy so
    generated TDS/advance-tax amounts land near realistic magnitudes."""
    if isinstance(node, dict):
        return sum(_sum_amounts(v) for v in node.values())
    if isinstance(node, list):
        return sum(_sum_amounts(v) for v in node)
    if isinstance(node, (int, float)) and not isinstance(node, bool):
        return node
    return 0


def gen_case(rng, financial_year="2025-26", purpose="return"):
    """One random schema-valid input. Sections go missing or empty at random
    so defaults get fuzzed too."""
    y = YEARS[financial_year]["start_year"]
    instalment_dates = [date(y, 6, 15), date(y, 9, 15), date(y, 12, 15), date(y + 1, 3, 15)]
    assessment_dates = [date(y + 1, 7, 25), date(y + 1, 7, 31), date(y + 1, 8, 31)]
    due_dates = [date(y + 1, m, 31).isoformat() for m in (7, 8, 10)]
    inp = {"financial_year": financial_year, "purpose": purpose}
    if rng.random() < 0.9:
        inp["regime"] = "both"      # omitted -> engine defaults to both anyway
    if rng.random() < 0.9:
        inp["age_category"] = rng.choice(
            ("regular", "regular", "regular", "senior", "super_senior"))

    income = {}
    if rng.random() < 0.75:
        sal = {"gross": rand_amount(rng)}
        if rng.random() < 0.35:
            # Sometimes a plausible fraction of gross, sometimes unrelated
            # (exempt > gross is a boundary the engine must clamp).
            sal["exempt_allowances"] = (rand_amount(rng) if rng.random() < 0.3
                                        else int(sal["gross"] * rng.uniform(0.0, 0.5)))
        if rng.random() < 0.25:
            sal["professional_tax"] = rng.choice((0, 200, 2_400, 2_500, 4_999, 5_000, 6_000))
        if rng.random() < 0.25:
            sal["basic_plus_da"] = int(sal["gross"] * rng.uniform(0.3, 0.6))
        if rng.random() < 0.25:
            sal["employer_type"] = rng.choice(("government", "other"))
        income["salary"] = sal

    props = []
    sop_used = 0
    for _ in range(rng.choice((0, 0, 0, 0, 1, 1, 2, 3))):
        # s.23(4): at most two self-occupied properties (validator enforces).
        if rng.random() < 0.5 and sop_used < 2:
            sop_used += 1
            p = {"type": "self_occupied",
                 "interest_paid": rng.choice((0, 100_000, 199_990, 200_000,
                                              200_010, 350_000, rand_amount(rng)))}
        else:
            p = {"type": "let_out", "rent_received": rand_amount(rng)}
            if rng.random() < 0.5:
                # Fraction of rent, or unrelated (municipal > rent: the engine
                # clamps NAV to 0 - s.24(a) caps the deduction at the annual
                # value, so no loss may come from the tax excess).
                p["municipal_taxes"] = (int(p["rent_received"] * rng.uniform(0.0, 0.3))
                                        if rng.random() < 0.7 else rand_amount(rng))
            if rng.random() < 0.7:
                p["interest_paid"] = rand_amount(rng)
        props.append(p)
    if props or rng.random() < 0.05:
        income["house_property"] = props

    cg = {}
    for key in ("stcg_111a", "ltcg_112a", "ltcg_other", "stcg_slab", "vda"):
        if rng.random() < 0.35:
            cg[key] = rand_amount(rng)
    if cg or rng.random() < 0.05:
        income["capital_gains"] = cg

    os_ = {}
    for key in ("savings_interest", "fd_interest", "dividends", "family_pension", "other"):
        if rng.random() < 0.3:
            os_[key] = rand_amount(rng)
    if os_ or rng.random() < 0.05:
        income["other_sources"] = os_

    if rng.random() < 0.2:
        income["business_presumptive_income"] = rand_amount(rng)
        if income["business_presumptive_income"] > 0 and rng.random() < 0.8:
            income["presumptive_section"] = rng.choice(("44AD", "44ADA"))
    if income or rng.random() < 0.5:
        inp["income"] = income
    if income.get("business_presumptive_income", 0) > 0 and rng.random() < 0.5:
        inp["business_regime"] = rng.choice(("old", "new"))

    ded = {}
    for key in ("80c", "80ccd_1b", "80ccd_2", "80d", "80tta_ttb", "80g", "other"):
        if rng.random() < 0.25:
            amount = rand_deduction(rng)
            ded[key] = min(amount, 100_000) if key == "80d" else amount
    if ded:
        inp["deductions"] = ded

    proxy = _sum_amounts(income)
    tp = {}
    if rng.random() < 0.5:
        tp["tds"] = (int(proxy * rng.uniform(0.0, 0.35))
                     if proxy > 0 and rng.random() < 0.7 else rand_amount(rng))
    if rng.random() < 0.15:
        tp["tcs"] = rand_deduction(rng)
    if rng.random() < 0.45:
        tp["advance_tax"] = rand_payments(rng, proxy * 0.3, instalment_dates,
                                          date(y, 4, 1), 364)
    if rng.random() < 0.3:
        tp["self_assessment"] = rand_payments(rng, proxy * 0.3, assessment_dates,
                                              date(y + 1, 4, 1), 270)
    if tp:
        inp["taxes_paid"] = tp

    if rng.random() < 0.8:
        inp["due_date"] = rng.choice(due_dates)
    if rng.random() < 0.5:
        f = (date.fromisoformat(rng.choice(due_dates))
             + timedelta(days=rng.randint(-5, 5)))
    else:
        f = date(y + 1, 6, 1) + timedelta(days=rng.randint(0, 213))
    inp["filing_date"] = f.isoformat()
    if purpose == "return" and rng.random() < 0.05:
        inp.pop("filing_date")
    if purpose == "return":
        # A return claims only tax paid by the day it is filed.
        filed = inp.get("filing_date", fuzz_today(inp).isoformat())
        for p in tp.get("self_assessment", []):
            p["date"] = min(p["date"], filed)
    if purpose == "advance_tax":
        del inp["filing_date"]
        inp.pop("due_date", None)
        boundaries = [date(y, 4, 1), date(y, 6, 15), date(y, 9, 15),
                      date(y, 12, 15), date(y + 1, 3, 15), date(y + 1, 3, 31)]
        as_of = (rng.choice(boundaries) if rng.random() < 0.5 else
                 date(y, 4, 1) + timedelta(days=rng.randint(0, 364)))
        inp["as_of_date"] = as_of.isoformat()
        tp.pop("self_assessment", None)
        tp["advance_tax"] = [p for p in tp.get("advance_tax", [])
                              if p["date"] <= inp["as_of_date"]]
        inp["taxes_paid"] = tp
        if rng.random() < 0.8:
            inp["expected_tax_credits"] = {k: tp.get(k, 0) + rand_deduction(rng)
                                           for k in ("tds", "tcs")}
    if rng.random() < 0.1:
        inp["residential_status"] = "resident"
    if purpose == "return" and rng.random() < 0.3:
        # Tax deducted in the year can differ from the credit claimed. The
        # validator refuses a claim above the 26AS total.
        claimed = tp.get("tds", 0)
        near = rng.choice((claimed, 24_999, 25_000, 49_999, 50_000))
        totals = {k: max(0, near + rng.choice((-1, 0, 0, 1)))
                  for k in ("form26as_total_tds", "ais_total_tds") if rng.random() < 0.7}
        if "form26as_total_tds" in totals:
            totals["form26as_total_tds"] = max(totals["form26as_total_tds"], claimed)
        inp["source_totals"] = totals
        if rng.random() < 0.3:
            # Around the basic exemption, where these totals decide the late fee.
            inp["income"] = {"other_sources": {"other": rng.randint(0, 520_000)}}
            inp.pop("deductions", None)
            inp.pop("business_regime", None)
    return inp


def apply_bump(inp, field, delta):
    """Return a deep copy of inp with `delta` rupees added to one income
    field (creating the path if the section was absent)."""
    out = copy.deepcopy(inp)
    income = out.setdefault("income", {})
    if field == "salary.gross":
        sal = income.setdefault("salary", {})
        # Hold the NPS ceiling fixed: increasing its fallback salary basis
        # can lawfully increase deductions while salary stays below 75,000.
        if inp.get("deductions", {}).get("80ccd_2", 0) > 0 and "basic_plus_da" not in sal:
            sal["basic_plus_da"] = sal.get("gross", 0)
        sal["gross"] = sal.get("gross", 0) + delta
    elif field == "other_sources.other":
        os_ = income.setdefault("other_sources", {})
        os_["other"] = os_.get("other", 0) + delta
    else:
        cg = income.setdefault("capital_gains", {})
        cg[field] = cg.get(field, 0) + delta
    return out


# ---------------------------------------------------------------------------
# Invariants
# ---------------------------------------------------------------------------

def fuzz_today(inp):
    return date(int(inp.get("financial_year", "2025-26")[:4]) + 1, 7, 20)


def advance_plan_errors(inp, liability, plan):
    from decimal import Decimal, ROUND_HALF_UP
    def rounded(value):
        return int((Decimal(str(value)) / 10).quantize(Decimal("1"), rounding=ROUND_HALF_UP) * 10)
    taxes = inp.get("taxes_paid", {})
    credits = inp.get("expected_tax_credits", taxes)
    credit = sum(credits.get(k, 0) for k in ("tds", "tcs"))
    net = max(0, liability - credit)
    income = inp.get("income", {})
    exempt = (inp.get("age_category") in ("senior", "super_senior")
              and income.get("business_presumptive_income", 0) == 0)
    required = net >= 10_000 and not exempt
    paid = sum(p["amount"] for p in taxes.get("advance_tax", []))
    y = int(inp["financial_year"][:4])
    dates = [(f"{y}-06-15", 15), (f"{y}-09-15", 45),
             (f"{y}-12-15", 75), (f"{y + 1}-03-15", 100)]
    def amounts(head):
        # Numbers only: a record beside the income fields is not income.
        return sum(v for v in income.get(head, {}).values()
                   if isinstance(v, (int, float)) and not isinstance(v, bool))
    non_business = (income.get("salary", {}).get("gross", 0)
                    + amounts("capital_gains") + amounts("other_sources")
                    + sum(p.get("rent_received", 0) for p in income.get("house_property", [])))
    if income.get("business_presumptive_income", 0) > 0 and (
            income.get("presumptive_section") in ("44AD", "44ADA") or
            (inp["financial_year"] == "2025-26" and "presumptive_section" not in income and non_business == 0)):
        dates = dates[-1:]
    rows = []
    for day, pct in dates if required else []:
        need = Decimal(str(net)) * pct / 100
        by_deadline = sum(p["amount"] for p in taxes.get("advance_tax", []) if p["date"] <= day)
        rows.append({"due_date": day, "cumulative_percent": pct, "cumulative_required": rounded(need),
                     "paid_by_deadline": round(by_deadline), "paid_to_date": round(paid),
                     "shortfall_at_deadline": rounded(max(0, need - Decimal(str(by_deadline)))),
                     "outstanding_now": rounded(max(0, need - Decimal(str(paid)))),
                     "deadline_passed": day < inp["as_of_date"]})
    remaining = rounded(max(0, net - paid))
    upcoming = next((r for r in rows if r["due_date"] >= inp["as_of_date"] and r["outstanding_now"]), None)
    payment = None
    if required and remaining:
        payment = {"due_date": upcoming["due_date"] if upcoming else f"{y + 1}-03-31",
                   "amount": upcoming["outstanding_now"] if upcoming else remaining,
                   "kind": "instalment" if upcoming else "year_end_top_up"}
    expected = {"expected_tds_tcs": round(credit), "net_advance_tax_liability": round(net),
                "senior_exempt": exempt, "advance_tax_required": required,
                "advance_tax_paid": round(paid), "annual_remaining": remaining,
                "excess_advance_tax": rounded(max(0, paid - net)),
                "schedule": rows, "next_payment": payment}
    wrong = [key for key, value in expected.items() if plan.get(key) != value]
    late = plan.get("next_payment")
    if late and late["kind"] == "year_end_top_up" and rows and inp["as_of_date"] <= rows[-1]["due_date"]:
        wrong.append("a balance is pushed to the year end while the last instalment is still open")
    return wrong


def run_case(inp, bump_field, bump_delta):
    """Run every invariant against one input. Returns a list of violations:
    {"invariant", "message", "input", "bump"} - "input" is the exact dict
    that exhibits the failure (the bumped one for a bumped-input crash)."""
    fails = []

    def fail(inv, msg, case=inp, bump=None):
        fails.append({"invariant": inv, "message": msg, "input": case, "bump": bump})

    try:
        r1 = tax_engine.compute(inp, today=fuzz_today(inp))
    except Exception as e:                                     # invariant 1
        fail("1-no-raise", f"compute() raised {type(e).__name__}: {e}")
        return fails
    r2 = tax_engine.compute(inp, today=fuzz_today(inp))
    if json.dumps(r1) != json.dumps(r2):                       # invariant 2
        fail("2-determinism", "two identical compute() calls returned different JSON")

    interest = {k: v for k in ("savings_interest", "fd_interest")  # invariant 14
                if (v := (inp.get("income", {}).get("other_sources") or {}).get(k))}
    if interest and "minor_child_interest" not in inp["income"]:
        child = dict(inp, income=dict(inp["income"], minor_child_interest=[interest]))
        r3 = tax_engine.compute(child, today=fuzz_today(inp))
        if "new" in r1 and r3["new"]["tax"] != r1["new"]["tax"]:
            fail("14-minor-child", "[new] the exemption changed new-regime tax")
        if "old" in r1:
            fall = (r1["old"]["heads"]["other_sources"]["total"]
                    - r3["old"]["heads"]["other_sources"]["total"])
            if abs(fall - min(1_500, sum(interest.values()))) > 0.011:
                fail("14-minor-child", f"[old] other-sources income fell by {fall}")
            # Leaving a surcharge threshold's marginal relief can round up a rupee.
            if r3["old"]["tax"]["net_tax_liability"] > r1["old"]["tax"]["net_tax_liability"] + 1:
                fail("14-minor-child", "[old] the exemption raised the tax")

    for rk in ("new", "old"):
        if rk not in r1:
            continue
        c = r1[rk]
        t, fees = c["tax"], c.get("interest_and_fees")
        pre = f"[{rk}] "
        if c["total_income"] % 10 or c["total_income"] < 0:    # invariant 3
            fail("3-rounding", pre + f"total_income={c['total_income']}")
        if t["total_tax_liability"] % 10 or t["total_tax_liability"] < 0:
            fail("3-rounding", pre + f"total_tax_liability={t['total_tax_liability']}")
        if fees and fees["final_payable_or_refund"] % 10:
            fail("3-rounding",
                 pre + f"final_payable_or_refund={fees['final_payable_or_refund']}")

        cap = 60_000 if rk == "new" else 12_500                # invariant 4
        if t["rebate_87a"] > cap:
            fail("4-bounds", pre + f"rebate_87a={t['rebate_87a']} > {cap}")
        if fees:
            for k in ("234A", "234B", "234C", "234F"):
                if fees[k] < 0:
                    fail("4-bounds", pre + f"{k}={fees[k]} is negative")
            if fees["234F"] not in (0, 1_000, 5_000):
                fail("4-bounds", pre + f"234F={fees['234F']} not in {{0, 1000, 5000}}")
            totals, paid = inp.get("source_totals") or {}, inp.get("taxes_paid") or {}
            by_source = [totals[k] + paid.get("tcs", 0) for k in ("form26as_total_tds", "ais_total_tds") if k in totals]
            by_source = by_source or [paid.get("tds", 0) + paid.get("tcs", 0)]
            trigger = 25_000 if inp.get("age_category", "regular") == "regular" else 50_000
            if (inp.get("financial_year", "2025-26") == "2025-26"
                    and inp.get("due_date") and inp.get("filing_date", "") > inp["due_date"]):
                expected = c["gross_total_income"] > c["basic_exemption"] or by_source[0] >= trigger
                if bool(fees["234F"]) != expected:
                    fail("4-bounds", pre + f"late return with TDS and TCS of {by_source}: 234F={fees['234F']}")
                conflict = (c["gross_total_income"] <= c["basic_exemption"]
                            and len({x >= trigger for x in by_source}) > 1)
                if conflict and not c.get("input_verification_required"):
                    fail("4-bounds", pre + f"TDS totals {by_source} disagree on the late fee without a check")
        else:
            mismatches = advance_plan_errors(inp, t["net_tax_liability"], c["advance_tax"])
            if mismatches:
                fail("9-advance-plan", pre + "input-derived plan mismatch: " + ", ".join(mismatches))
        if fees:                                               # invariant 11
            rows = fees.get("payment_allocation", [])
            if any(abs(a["to_fee_and_interest"] + a["to_tax"] + a["excess"] - a["amount"]) > 0.011
                   for a in rows):
                fail("11-payments", pre + "a payment does not split into charges, tax and excess")
            paid = inp.get("taxes_paid", {})
            net = max(0, t["net_tax_liability"] - sum(paid.get(k, 0) for k in ("tds", "tcs"))
                      - sum(a["amount"] for a in paid.get("advance_tax", [])))
            if sum(a["to_tax"] for a in rows) > net + 0.011:
                fail("11-payments", pre + "more applied to tax than was due")
            given = sorted(a["amount"] for a in paid.get("self_assessment", []) if a["amount"])
            if sorted(a["amount"] for a in rows) != given:
                fail("11-payments", pre + "allocation rows do not match the payments entered")
            if sum(a["to_fee_and_interest"] for a in rows) > fees["total_interest_and_fee"] + 0.011:
                fail("11-payments", pre + "more applied to fee and interest than was charged")
            # invariant 13: whole-rupee liability, charges and credits settle
            # to the final figure with one rounding to ten.
            balance = (t["net_tax_liability"] + fees["total_interest_and_fee"]
                       - sum(paid.get(k, 0) for k in ("tds", "tcs"))
                       - sum(a["amount"] for k in ("advance_tax", "self_assessment")
                             for a in paid.get(k, [])))
            settled = (-1 if balance < 0 else 1) * int((round(abs(balance), 2) + 5) // 10 * 10)
            if fees["final_payable_or_refund"] != settled:
                fail("13-settlement", pre + f"final {fees['final_payable_or_refund']} but liability, "
                     f"charges and credits settle to {settled}")
        if t["surcharge_marginal_relief"] > t["surcharge"]:
            fail("4-bounds", pre + f"surcharge_marginal_relief="
                 f"{t['surcharge_marginal_relief']} > surcharge={t['surcharge']}")
        if t["rebate_87a"] > 0 and t["marginal_relief_87a"] > 0:
            fail("4-bounds", pre + "rebate_87a and marginal_relief_87a both positive")
        other = t.get("rebate_limit_alternative")              # invariant 12
        if rk == "old":
            if other is not None:
                fail("12-rebate-readings", pre + "second figure reported for the old regime")
        else:
            lead = tax_engine.year_rules(inp)["rebate_limit_test"]
            both = {test: tax_engine.compute_regime(inp, "new", test)["tax"]
                    for test in ("slab_income", "total_income")}
            net = {test: tax["net_tax_liability"] for test, tax in both.items()}
            alt = both["slab_income" if lead == "total_income" else "total_income"]
            second, shown = alt["net_tax_liability"], alt["total_tax_liability"]
            if net[lead] != t["net_tax_liability"] or net["total_income"] < net["slab_income"]:
                fail("12-rebate-readings", pre + f"readings {net} against {t['net_tax_liability']}")
            if (other is not None) != (second != t["net_tax_liability"]) or (other is not None and (
                    other.get("net_tax_liability") != second
                    or other.get("total_tax_liability") != shown
                    or other.get("difference") != second - t["net_tax_liability"]
                    or (fees is None and other.get("regime_total") != second)
                    or (fees is not None and other.get("regime_total") != second + other.get("total_interest_and_fee", -1))
                    or (fees is not None and not isinstance(other.get("unverified"), list)))):
                fail("12-rebate-readings", pre + f"second figure {other} but the other reading gives {second}")
            if (other is not None) != any(w.startswith("Rebate (") for w in c["warnings"]):
                fail("12-rebate-readings", pre + "second figure and its warning do not go together")
            if other is not None and fees is not None:
                settled = tax_engine.compute_interest_and_fee(
                    tax_engine.compute_regime(inp, "new", "slab_income" if lead == "total_income" else "total_income"),
                    inp, fuzz_today(inp))
                if (other.get("total_interest_and_fee") != settled["total_interest_and_fee"]
                        or other.get("final_payable_or_refund") != settled["final_payable_or_refund"]
                        or other.get("unverified") != settled.get("unverified", [])):
                    fail("12-rebate-readings", pre + f"second figure settles as {other} but the other "
                         f"reading settles to {settled['final_payable_or_refund']}")

        base = t["tax_after_rebate"] + t["surcharge"] - t["surcharge_marginal_relief"]
        if abs(t["cess"] - 0.04 * base) > 0.5:                 # invariant 5
            fail("5-cess", pre + f"cess={t['cess']} but 4% of {base} = {0.04 * base:.2f}")
        owed = max(0, base + t["cess"] - t["relief_89"])       # invariant 6
        if t["net_tax_liability"] != owed or abs(t["total_tax_liability"] - owed) > 5:
            fail("6-liability", pre + f"net_tax_liability={t['net_tax_liability']}, "
                 f"total_tax_liability={t['total_tax_liability']} vs components {owed}")

    comp = r1.get("comparison")                                # invariant 7
    if comp:
        n, o = comp["new_total"], comp["old_total"]
        finals = {rk: r1[rk]["interest_and_fees"]["final_payable_or_refund"]
                  for rk in ("new", "old") if "interest_and_fees" in r1[rk]}
        level = len(finals) == 2 and finals["new"] == finals["old"]
        settled = abs(finals["new"] - finals["old"]) if len(finals) == 2 else abs(n - o)
        if comp["savings"] != settled or abs(settled - abs(n - o)) > 10:
            fail("7-comparison", f"savings={comp['savings']} with totals {n}, {o} and finals {finals}")
        if len(finals) == 2 and (n - o) * (finals["new"] - finals["old"]) < 0:
            fail("7-comparison", f"totals {n}, {o} and finals {finals} point to different regimes")
        rec = comp["recommended_regime"]
        business = inp.get("income", {}).get("business_presumptive_income", 0) > 0
        due = date.fromisoformat(inp.get("due_date", f"{int(inp.get('financial_year', '2025-26')[:4])+1}-07-31"))
        filing = date.fromisoformat(inp["filing_date"]) if inp.get("filing_date") else fuzz_today(inp)
        locked = (inp.get("business_regime") if business else
                  "new" if inp.get("purpose") != "advance_tax" and filing > due else None)
        if locked and rec != locked:
            fail("7-comparison", f"recommended={rec} despite confirmed regime {locked}")
        if not locked and ((n < o and rec != "new") or (o < n and rec != ("new" if level else "old"))):
            fail("7-comparison", f"recommended={rec} but new={n} old={o} finals={finals}")
        if not locked and len(finals) == 2 and finals[rec] > min(finals.values()):
            fail("7-comparison", f"recommended={rec} has the higher final amount {finals}")
        other = r1["new"]["tax"].get("rebate_limit_alternative")

        def pick(total, final):
            return "new" if total <= o or (final is not None and final == finals.get("old")) else "old"

        decides = bool(other and not locked and pick(other["regime_total"], other.get("final_payable_or_refund"))
                       != pick(n, finals.get("new")))
        if bool(comp.get("rebate_reading_decides")) != decides or (decides and not comp["conditional"]):
            fail("7-comparison", f"rebate_reading_decides={comp.get('rebate_reading_decides')} but the other "
                 f"reading {'changes' if decides else 'does not change'} the cheaper regime")
        for rk, total in (("new", n), ("old", o)):
            cost = r1[rk]["tax"]["net_tax_liability"] + r1[rk].get(
                "interest_and_fees", {}).get("total_interest_and_fee", 0)
            if total != cost:
                fail("7-comparison", f"{rk}_total={total} but liability plus charges is {cost}")

    paid = inp.get("taxes_paid", {}).get("self_assessment")
    if paid and inp.get("purpose") != "advance_tax":           # invariant 11
        more = copy.deepcopy(inp)
        more["taxes_paid"]["self_assessment"][0]["amount"] += bump_delta
        rm = tax_engine.compute(more, today=fuzz_today(more))
        for rk in ("new", "old"):
            if rk not in r1:
                continue
            a, b = r1[rk]["interest_and_fees"], rm[rk]["interest_and_fees"]
            if b["total_interest_and_fee"] > a["total_interest_and_fee"]:
                fail("11-payments", f"[{rk}] paying {bump_delta} more raised interest "
                     f"{a['total_interest_and_fee']} -> {b['total_interest_and_fee']}")
            if b["final_payable_or_refund"] > a["final_payable_or_refund"] - bump_delta + 10:
                fail("11-payments", f"[{rk}] paying {bump_delta} more moved the final figure "
                     f"{a['final_payable_or_refund']} -> {b['final_payable_or_refund']}")

    bumped = apply_bump(inp, bump_field, bump_delta)           # invariant 8
    try:
        rb = tax_engine.compute(bumped, today=fuzz_today(bumped))
    except Exception as e:
        fail("1-no-raise", f"compute() raised {type(e).__name__}: {e} (bumped input)",
             case=bumped)
        return fails
    if "new" in r1 and "new" in rb:
        before = r1["new"]["tax"]["total_tax_liability"]
        after = rb["new"]["tax"]["total_tax_liability"]
        # Tolerance = one s.288B quantum: tier thresholds are tested on the
        # s.288A-rounded total income, so a bump across a surcharge boundary
        # (with marginal relief pinning tax to the threshold benchmark) can
        # lawfully round the payable 10 rupees lower.
        if after < before - 10:
            fail("8-monotonic", f"+{bump_delta} to {bump_field}: new-regime "
                 f"total_tax_liability fell {before} -> {after}",
                 bump={"field": bump_field, "delta": bump_delta})
    return fails


# ---------------------------------------------------------------------------
# Repro shrinking - greedy delete + numeric bisection, budget-capped
# ---------------------------------------------------------------------------

def _paths(node, prefix=()):
    if isinstance(node, dict):
        for k in list(node):
            yield prefix + (k,)
            yield from _paths(node[k], prefix + (k,))
    elif isinstance(node, list):
        for i in range(len(node)):
            yield prefix + (i,)
            yield from _paths(node[i], prefix + (i,))


def _parent_of(root, path):
    node = root
    for step in path[:-1]:
        node = node[step]
    return node


def _still_fails(candidate, inv, bump_field, bump_delta):
    """Shrink predicate: candidate must stay schema-valid AND still violate
    the same invariant."""
    errors, _ = validate_check(candidate, today=fuzz_today(candidate))
    if errors:
        return False
    return any(v["invariant"] == inv for v in run_case(candidate, bump_field, bump_delta))


def shrink(violation, bump_field, bump_delta, budget=SHRINK_BUDGET):
    """Minimize a failing input: drop whole sections/keys first, then
    bisect each remaining number toward 0. Best-effort and budget-capped -
    the result always still violates the invariant."""
    inv = violation["invariant"]
    best = copy.deepcopy(violation["input"])

    def deletion_pass():
        nonlocal best, budget
        progress = True
        while progress and budget > 0:
            progress = False
            for path in sorted(_paths(best), key=len):
                cand = copy.deepcopy(best)
                try:
                    parent = _parent_of(cand, path)
                    del parent[path[-1]]
                except (KeyError, IndexError, TypeError):
                    continue
                budget -= 1
                if _still_fails(cand, inv, bump_field, bump_delta):
                    best = cand
                    progress = True
                    break              # structure changed; re-enumerate paths
                if budget <= 0:
                    break

    def numeric_pass():
        nonlocal budget
        progress = True
        while progress and budget > 0:
            progress = False
            for path in list(_paths(best)):
                try:
                    parent = _parent_of(best, path)
                    val = parent[path[-1]]
                except (KeyError, IndexError, TypeError):
                    continue
                if (not isinstance(val, (int, float)) or isinstance(val, bool)
                        or not val or budget <= 0):
                    continue

                def try_value(v):
                    nonlocal budget
                    old = parent[path[-1]]
                    parent[path[-1]] = v
                    budget -= 1
                    if _still_fails(best, inv, bump_field, bump_delta):
                        return True
                    parent[path[-1]] = old
                    return False

                if try_value(0):
                    progress = True
                    continue
                lo, hi = 0, val        # lo passes, hi still fails
                while hi - lo > 1 and budget > 0:
                    mid = int((lo + hi) // 2)
                    if try_value(mid):
                        hi = mid
                    else:
                        lo = mid
                if hi < val:
                    progress = True

    deletion_pass()
    numeric_pass()
    deletion_pass()                    # zeroed numbers may free whole sections
    return best


# ---------------------------------------------------------------------------
# Entry
# ---------------------------------------------------------------------------

def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Property-based fuzzer for tax_engine.compute().")
    ap.add_argument("--cases", type=int, default=2000,
                    help="number of random cases (default 2000)")
    ap.add_argument("--seed", type=int, default=42,
                    help="RNG seed; same seed -> same cases (default 42)")
    ap.add_argument("--verbose", action="store_true",
                    help="progress every 500 cases + each violation as found")
    ap.add_argument("--financial-year", choices=tuple(YEARS), default="2025-26")
    ap.add_argument("--purpose", choices=("return", "advance_tax"), default="return")
    args = ap.parse_args(argv)

    rng = random.Random(args.seed)
    tally = {}                 # invariant id -> violation count
    kept = []                  # first (violation, bump) per invariant id
    seen = set()
    verbose_shown = 0

    for case_no in range(1, args.cases + 1):
        inp = gen_case(rng, args.financial_year, args.purpose)
        bump_field = rng.choice(BUMP_FIELDS)
        bump_delta = rng.randint(1_000, 100_000)

        errors, _ = validate_check(inp, today=fuzz_today(inp))
        if errors:
            print(f"FUZZER BUG (case {case_no}): generator emitted schema-invalid input:",
                  file=sys.stderr)
            for e in errors[:5]:
                print(f"  {e}", file=sys.stderr)
            print(json.dumps(inp, sort_keys=True), file=sys.stderr)
            return 2

        if rng.random() < 0.05:
            invalid = copy.deepcopy(inp)
            inc = invalid.setdefault("income", {})
            inc.pop("business_presumptive_income", None)
            if rng.random() < 0.5:
                inc["business_presumptive_income"] = 0
            inc["presumptive_section"] = rng.choice(("44AD", "44ADA"))
            rejected, _ = validate_check(invalid, today=fuzz_today(invalid))
            try:
                tax_engine.compute(invalid, today=fuzz_today(invalid))
            except ValueError as exc:
                engine_rejected = "positive business_presumptive_income" in str(exc)
            else:
                engine_rejected = False
            if not any("positive business_presumptive_income" in e for e in rejected) or not engine_rejected:
                print("FAIL - presumptive label without income accepted: " + json.dumps(invalid, sort_keys=True))
                return 1

        for v in run_case(inp, bump_field, bump_delta):
            tally[v["invariant"]] = tally.get(v["invariant"], 0) + 1
            if v["invariant"] not in seen and len(kept) < MAX_SHOWN:
                seen.add(v["invariant"])
                kept.append((v, bump_field, bump_delta))
            if args.verbose and verbose_shown < 20:
                verbose_shown += 1
                print(f"case {case_no}: {v['invariant']} - {v['message']}")
        if args.verbose and case_no % 500 == 0:
            print(f"... {case_no}/{args.cases} cases, "
                  f"{sum(tally.values())} violation(s) so far")

    if not tally:
        print(f"OK - {args.cases} cases (seed {args.seed}), all invariants held.")
        return 0

    print(f"FAIL - {sum(tally.values())} violation(s) across {args.cases} cases "
          f"(seed {args.seed}). Violations per invariant:")
    for inv in sorted(tally):
        print(f"  {inv}: {tally[inv]}")
    for idx, (v, bf, bd) in enumerate(kept, 1):
        small = shrink(v, bf, bd)
        fresh = [w for w in run_case(small, bf, bd) if w["invariant"] == v["invariant"]]
        msg = fresh[0]["message"] if fresh else v["message"]
        print(f"\n--- violation {idx}/{len(kept)}: {v['invariant']} ---")
        print(f"  {msg}")
        if v["invariant"] == "8-monotonic":
            print(f"  bump: {bf} += {bd}")
        print(f"  repro: {json.dumps(small, sort_keys=True)}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
