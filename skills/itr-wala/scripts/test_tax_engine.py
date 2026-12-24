"""Golden tests for tax_engine.py - every expected value hand-derived from
FY 2025-26 (AY 2026-27) rules. Run: python3 -m unittest test_tax_engine -v
"""

import unittest
from copy import deepcopy
from datetime import date

from tax_engine import compute as engine_compute


def compute(inp, today=date(2026, 7, 20)):
    return engine_compute(inp, today=today)


def new_liab(r):
    return r["new"]["tax"]["total_tax_liability"]


def old_liab(r):
    return r["old"]["tax"]["total_tax_liability"]


class TestReviewedPropertyAndFeeCases(unittest.TestCase):
    def cases(self, **fields):
        for fy, year in (("2025-26", 2025), ("2026-27", 2026)):
            for purpose in ("return", "advance_tax"):
                inp = {"financial_year": fy, "purpose": purpose, **deepcopy(fields)}
                inp.update({"filing_date": f"{year+1}-09-15"} if purpose == "return"
                           else {"as_of_date": f"{year}-12-10"})
                yield inp

    def test_business_election_survives_late_return(self):
        from tax_engine import render_table
        for inp in self.cases(income={"business_presumptive_income": 900_000,
                                     "presumptive_section": "44ADA"}, business_regime="old"):
            result = compute(inp)
            self.assertEqual(result["comparison"]["recommended_regime"], "old")
            self.assertGreater(result["comparison"]["old_total"], result["comparison"]["new_total"])
            self.assertIn("APPLICABLE: OLD", render_table(result))
            self.assertNotIn("CANNOT", render_table(result))
            inp["business_regime"] = "new"
            self.assertEqual(compute(inp)["comparison"]["recommended_regime"], "new")
            del inp["business_regime"]
            result = compute(inp)
            self.assertTrue(result["comparison"]["conditional"])
            self.assertIn("PROVISIONAL COMPARISON", render_table(result))
            self.assertNotIn("RECOMMENDED:", render_table(result))

    def test_loss_allocation_preserves_equity_gain_threshold(self):
        for inp in self.cases(regime="old", income={
                "house_property": [{"type": "let_out", "interest_paid": 200_000}],
                "capital_gains": {"ltcg_112a": 200_000, "ltcg_other": 1_000_000}}):
            result = compute(inp)
            # (10L net gains - 1.25L equity threshold - 2.5L exemption) * 12.5% * 1.04.
            self.assertEqual(old_liab(result), 81_250)
            allocation = result["old"]["heads"]["house_property"]["capital_gains_setoff"]
            self.assertEqual(sum(allocation.values()), 200_000)
            self.assertLessEqual(allocation.get("112a", 0), 75_000)

    def test_loss_allocation_handles_rebate_and_exhausted_gains(self):
        for inp in self.cases(regime="old", income={
                "house_property": [{"type": "let_out", "interest_paid": 200_000}],
                "capital_gains": {"stcg_111a": 250_000, "ltcg_112a": 200_000, "ltcg_other": 200_000}}):
            self.assertEqual(old_liab(compute(inp)), 0)
            inp["income"]["capital_gains"] = {"ltcg_112a": 100_000}
            result = compute(inp)
            self.assertEqual(old_liab(result), 0)
            self.assertEqual(result["old"]["heads"]["house_property"]["capital_gains_setoff"], {"112a": 100_000})

    def test_nps_missing_basis_remains_readable_but_provisional(self):
        from tax_engine import render_table
        from validate_income import check
        for inp in self.cases(income={"salary": {"gross": 2_000_000}}, deductions={"80ccd_2": 500_000}):
            self.assertEqual(check(inp)[0], [])
            result = compute(inp)
            self.assertEqual(new_liab(result), 134_160)
            self.assertTrue(result["new"]["input_verification_required"])
            self.assertIn("INPUT VERIFICATION REQUIRED", render_table(result))
            inp["income"]["salary"].update(basic_plus_da=1_000_000, employer_type="other")
            result = compute(inp)
            self.assertEqual(result["new"]["deductions"]["80ccd_2"], 140_000)
            self.assertNotIn("input_verification_required", result["new"])
            inp["income"]["salary"]["basic_plus_da"] = 0
            self.assertEqual(compute(inp)["new"]["deductions"]["80ccd_2"], 0)

    def test_government_nps_and_medical_ceiling(self):
        for inp in self.cases(income={"salary": {"gross": 1_500_000, "basic_plus_da": 1_000_000,
                                                "employer_type": "government"}},
                              deductions={"80ccd_2": 140_000, "80d": 300_000}):
            result = compute(inp)
            self.assertEqual(result["old"]["deductions"]["80ccd_2"], 140_000)
            self.assertEqual(result["old"]["deductions"]["80d"], 100_000)
            self.assertNotIn("80d", result["new"]["deductions"])
            inp["income"]["salary"]["employer_type"] = "other"
            self.assertEqual(compute(inp)["old"]["deductions"]["80ccd_2"], 100_000)

    def test_income_fuzz_holds_nps_ceiling_constant(self):
        from fuzz_engine import apply_bump, run_case
        inp = {"deductions": {"80ccd_2": 11}, "income": {
            "capital_gains": {"ltcg_other": 357_135}, "other_sources": {"dividends": 887_520}}}
        bumped = apply_bump(inp, "salary.gross", 28_158)
        self.assertEqual(bumped["income"]["salary"]["basic_plus_da"], 0)
        self.assertEqual(compute(inp)["new"]["deductions"], compute(bumped)["new"]["deductions"])
        self.assertEqual(run_case(inp, "salary.gross", 28_158), [])

    def test_slab_tax_uses_rounded_income(self):
        for inp in self.cases(income={"salary": {"gross": 1_000_073}}):
            result = compute(inp)
            self.assertEqual(result["old"]["total_income"], 950_070)
            # 12,500 + 20% of 4,50,070 = 1,02,514; cess 4,100.56 is 4,101 to
            # the rupee; 1,06,615 rounds to 1,06,620 (s.288B).
            self.assertEqual(result["old"]["tax"]["net_tax_liability"], 106_615)
            self.assertEqual(old_liab(result), 106_620)
            inp["income"] = {"salary": {"gross": 1_500_073}, "capital_gains": {"ltcg_112a": 125_001}}
            result = compute(inp)
            self.assertEqual(result["new"]["total_income"], 1_550_070)
            self.assertEqual(result["new"]["tax"]["slab_income"], 1_425_069)
            self.assertEqual(new_liab(result), 97_510)

    def test_self_occupied_cap_is_shared_before_rental_income(self):
        # s.24(b) / s.22(5): rent net 2.10L less aggregate SOP interest 2L.
        # Old taxable income 6.40L: (12,500 + 28,000) * 1.04 = 42,120.
        for fy, year in (("2025-26", 2025), ("2026-27", 2026)):
            for purpose in ("return", "advance_tax"):
                inp = {"financial_year": fy, "purpose": purpose, "regime": "old",
                       "income": {"salary": {"gross": 680_000}, "house_property": [
                           {"type": "self_occupied", "interest_paid": 200_000},
                           {"type": "self_occupied", "interest_paid": 200_000},
                           {"type": "let_out", "rent_received": 300_000}]}}
                inp.update({"filing_date": f"{year+1}-07-20"} if purpose == "return"
                           else {"as_of_date": f"{year}-12-10"})
                with self.subTest(fy=fy, purpose=purpose):
                    result = compute(inp)
                    self.assertEqual(old_liab(result), 42_120)
                    self.assertEqual(result["old"]["heads"]["house_property"]["income"], 10_000)
                    self.assertEqual(result, compute(inp, today=date(2035, 10, 20)))
                    inp["income"]["house_property"].reverse()
                    self.assertEqual(old_liab(compute(inp)), 42_120)

    def test_fee_uses_income_before_chapter_deductions(self):
        # s.139(1) / s.263(1): 3L before VI-A/VIII requires an old-regime return.
        # Taxable income 2L fixes the late fee at 1,000, despite zero income tax.
        for fy, year in (("2025-26", 2025), ("2026-27", 2026)):
            inp = {"financial_year": fy, "filing_date": f"{year+1}-09-15",
                   "income": {"business_presumptive_income": 300_000,
                              "presumptive_section": "44AD"},
                   "deductions": {"80c": 100_000}}
            with self.subTest(fy=fy):
                result = compute(inp)
                self.assertEqual(result["old"]["interest_and_fees"]["234F"], 1_000)
                self.assertEqual(result["new"]["interest_and_fees"]["234F"], 0)


class TestMinorChildExemption(unittest.TestCase):
    """s.10(32) and Schedule III Sl. No. 17: 1,500 per minor child, denied in
    the new regime by s.115BAC(2)(i) and s.202(2)."""

    def both(self, children, other, fy="2025-26", **more):
        year = int(fy[:4]) + 1
        inp = {"financial_year": fy, "regime": "both", "filing_date": f"{year}-07-28",
               "due_date": f"{year}-07-31", "income": {"other_sources": other}, **more}
        if children is not None:
            inp["income"]["minor_child_interest"] = children
        return compute(inp)

    def test_old_regime_only_and_per_child(self):
        # 10L of deposits, children 5,000 and 800: exempt 1,500 + 800 = 2,300.
        for fy in ("2025-26", "2026-27"):
            with self.subTest(fy=fy):
                r = self.both([{"fd_interest": 5_000}, {"fd_interest": 800}], {"fd_interest": 1_000_000}, fy)
                self.assertEqual(r["old"]["total_income"], 997_700)
                self.assertEqual(r["old"]["heads"]["other_sources"]["minor_child_exemption"], 2_300)
                self.assertEqual(r["new"]["total_income"], 1_000_000)
                self.assertNotIn("minor_child_exemption", r["new"]["heads"]["other_sources"])
                self.assertTrue(any("taxed in full" in w for w in r["new"]["warnings"]))

    def test_no_children_changes_nothing(self):
        other = {"fd_interest": 1_000_000, "savings_interest": 9_000}
        self.assertEqual(self.both(None, other), self.both([], other))

    def test_deposit_interest_is_exempted_before_savings_interest(self):
        # The child has 1,000 of each: 1,000 of deposit and 500 of savings are exempt.
        # 80TTA then rests on 9,000 - 500 = 8,500. Income 10,09,000 - 1,500 - 8,500.
        r = self.both([{"fd_interest": 1_000, "savings_interest": 1_000}],
                      {"fd_interest": 1_000_000, "savings_interest": 9_000})
        self.assertEqual(r["old"]["deductions"]["80tta_ttb"], 8_500)
        self.assertEqual(r["old"]["total_income"], 999_000)

    def test_exemption_can_change_the_cheaper_regime(self):
        # Old regime: 15L - 4.9L - 50,000 + 3.03L - 1.5L = 11,13,000; less 3,000 = 11,10,000.
        # 1,12,500 + 30% of 1,10,000 = 1,45,500; with cess 1,51,320 (1,52,256 without
        # the exemption). New: 17,28,000, 1,20,000 + 20% of 1,28,000; with cess 1,51,424.
        income = {"salary": {"gross": 1_500_000, "exempt_allowances": 490_000},
                  "other_sources": {"fd_interest": 303_000}}
        base = {"regime": "both", "filing_date": "2026-07-28", "due_date": "2026-07-31",
                "deductions": {"80c": 150_000}, "taxes_paid": {"tds": 100_000}}
        plain = compute(dict(base, income=income))
        self.assertEqual(plain["comparison"]["recommended_regime"], "new")
        with_children = compute(dict(base, income=dict(
            income, minor_child_interest=[{"fd_interest": 2_000}, {"fd_interest": 4_000}])))
        self.assertEqual(with_children["comparison"]["recommended_regime"], "old")
        self.assertEqual(with_children["old"]["tax"]["net_tax_liability"], 151_320)
        self.assertEqual(with_children["new"], dict(plain["new"], warnings=with_children["new"]["warnings"]))

    def test_malformed_or_uncounted_child_interest_is_refused(self):
        other = {"fd_interest": 5_000}
        for bad in ("x", {"fd_interest": 1}, [1], [{}], [{"interest": 1}], [{"fd_interest": -1}],
                    [{"fd_interest": True}], [{"fd_interest": float("nan")}], None,
                    [{"fd_interest": 3_000}, {"fd_interest": 2_001}], [{"savings_interest": 1}]):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "minor_child_interest"):
                compute({"filing_date": "2026-07-28",
                         "income": {"other_sources": other, "minor_child_interest": bad}})


class TestLateFeeWithinBasicExemption(unittest.TestCase):
    """s.234F reaches everyone required to file under s.139. Rule 12AB(iii)
    requires a return at 25,000 of TDS plus TCS, 50,000 for residents aged 60+."""

    def fees(self, regime="new", **more):
        # 3L is under the 4L new-regime exemption, so tax is nil.
        inp = {"regime": regime, "income": {"other_sources": {"fd_interest": 300_000}},
               "due_date": "2026-07-31", "filing_date": "2026-12-28", **more}
        return compute(inp)[regime]["interest_and_fees"]

    def test_tds_and_tcs_make_the_return_mandatory(self):
        # Total income is under 5L, so the fee is 1,000: refund 30,000 - 1,000.
        i = self.fees(taxes_paid={"tds": 30_000})
        self.assertEqual((i["234F"], i["final_payable_or_refund"]), (1_000, -29_000))
        self.assertIn("makes the return mandatory", i["late_fee_note"])
        for tds, tcs, fee in ((24_999, 0, 0), (25_000, 0, 1_000), (20_000, 4_999, 0), (20_000, 5_000, 1_000)):
            with self.subTest(tds=tds, tcs=tcs):
                self.assertEqual(self.fees(taxes_paid={"tds": tds, "tcs": tcs})["234F"], fee)

    def test_residents_over_sixty_have_the_higher_trigger(self):
        for age in ("senior", "super_senior"):
            for tds, fee in ((49_999, 0), (50_000, 1_000)):
                with self.subTest(age=age, tds=tds):
                    self.assertEqual(self.fees(age_category=age, taxes_paid={"tds": tds})["234F"], fee)

    def test_declared_conditions_and_tds_trigger_only_one_fee(self):
        # The filer checks aggregate savings deposits (Rule 12AB(iv)) outside
        # the engine. A second reason to file cannot reduce the refund again.
        for given, tds, fee, net in (
            (None, 0, 0, 0),
            (False, 0, 0, 0),
            (True, 0, 1_000, 1_000),
            (False, 20_000, 0, -20_000),
            (True, 20_000, 1_000, -19_000),
            (False, 25_000, 1_000, -24_000),
            (True, 25_000, 1_000, -24_000),
        ):
            more = {} if given is None else {"filing_required": given}
            with self.subTest(given=given, tds=tds):
                i = self.fees(age_category="regular", taxes_paid={"tds": tds}, **more)
                self.assertEqual((i["234F"], i["final_payable_or_refund"]), (fee, net))
                self.assertEqual("set filing_required" in i["late_fee_note"], not fee)
        with self.assertRaisesRegex(ValueError, "filing_required"):
            self.fees(filing_required="no")

    def test_on_time_return_has_no_fee(self):
        i = self.fees(taxes_paid={"tds": 30_000}, filing_required=True, filing_date="2026-07-31")
        self.assertEqual((i["234F"], i["final_payable_or_refund"]), (0, -30_000))
        self.assertNotIn("late_fee_note", i)

    def test_tax_deducted_decides_not_the_credit_claimed(self):
        # Rule 12AB(iii) counts tax deducted in the year: 26AS leads, then AIS.
        for totals, claimed, fee in (({"form26as_total_tds": 25_000}, 24_999, 1_000),
                                     ({"form26as_total_tds": 24_999}, 25_000, 0),
                                     ({"form26as_total_tds": 24_999, "ais_total_tds": 25_000}, 0, 0),
                                     ({"ais_total_tds": 25_000}, 0, 1_000),
                                     # Form 16 covers one employer, so it can only raise the claim.
                                     ({"form16_total_tds": 25_000}, 0, 1_000),
                                     ({"form16_total_tds": 5_000}, 25_000, 1_000)):
            with self.subTest(totals=totals, claimed=claimed):
                i = self.fees(source_totals=totals, taxes_paid={"tds": claimed}, income={"salary": {"gross": 300_000}})
                self.assertEqual(i["234F"], fee)

    def test_an_assumed_age_that_decides_the_fee_needs_checking(self):
        def check(tds, income, **more):
            r = compute({"income": {"other_sources": {"other": income}}, "taxes_paid": {"tds": tds},
                         "due_date": "2026-07-31", "filing_date": "2026-12-28", **more})
            return [any("Age omitted" in c for c in r[k].get("input_verification_required", []))
                    for k in ("new", "old")] + [r["comparison"]["conditional"]]
        # 2.4L is under every exemption, so only the 25,000 / 50,000 triggers differ by age.
        for tds, expected in ((24_999, False), (25_000, True), (49_999, True), (50_000, False)):
            with self.subTest(tds=tds):
                self.assertEqual(check(tds, 240_000), [expected] * 3)
        # 2.8L is over the old-regime exemption below 60 only.
        self.assertEqual(check(0, 280_000), [False, True, True])
        # 4L is within the old-regime exemption at 80 only.
        self.assertEqual(check(0, 400_000), [False, True, True])
        self.assertEqual(check(30_000, 240_000, age_category="regular"), [False] * 3)
        self.assertEqual(check(30_000, 240_000, filing_required=True), [False] * 3)
        self.assertEqual(check(30_000, 240_000, filing_date="2026-07-31"), [False] * 3)

    def test_an_assumed_age_that_changes_the_fee_band_needs_checking(self):
        # Old regime: 5.3L less 80TTB of 40,000 is 4.9L at 60, so 1,000 and not 5,000.
        inp = {"regime": "old", "due_date": "2026-08-31", "filing_date": "2026-12-28", "business_regime": "old",
               "income": {"business_presumptive_income": 490_000, "other_sources": {"fd_interest": 40_000}}}
        r = compute(inp)["old"]
        self.assertEqual(r["interest_and_fees"]["234F"], 5_000)
        self.assertEqual(len(r["input_verification_required"]), 1)
        self.assertIn("Age omitted", r["input_verification_required"][0])
        r = compute(dict(inp, age_category="senior"))["old"]
        self.assertEqual(r["interest_and_fees"]["234F"], 1_000)
        self.assertNotIn("input_verification_required", r)

    def test_conflicting_tds_totals_that_decide_the_fee_need_checking(self):
        def checks(form26as, ais, **more):
            r = compute({"age_category": "regular", "income": {"other_sources": {"other": 240_000}},
                         "source_totals": {"form26as_total_tds": form26as, "ais_total_tds": ais},
                         "due_date": "2026-07-31", "filing_date": "2026-12-28", **more})
            found = r["new"].get("input_verification_required", [])
            self.assertEqual(r["comparison"]["conditional"], bool(found))
            return ["TDS totals" in c for c in found], ["Age omitted" in c for c in found]
        for totals, conflict in (((24_999, 25_000), True), ((25_000, 24_999), True),
                                 ((25_000, 60_000), False), ((0, 24_999), False)):
            with self.subTest(totals=totals):
                self.assertEqual(checks(*totals)[0], [True] * conflict)
        self.assertEqual(checks(24_999, 25_000, filing_required=True), ([], []))
        self.assertEqual(checks(24_999, 25_000, filing_date="2026-07-31"), ([], []))
        self.assertEqual(checks(20_000, 20_000, taxes_paid={"tcs": 5_000}), ([], []))
        # Under 60 the fee is due on either total; at 60 only one of them reaches 50,000.
        del_age = {"income": {"other_sources": {"other": 240_000}}, "due_date": "2026-07-31",
                   "filing_date": "2026-12-28", "source_totals": {"form26as_total_tds": 50_000, "ais_total_tds": 49_999}}
        self.assertEqual(len(compute(del_age)["new"]["input_verification_required"]), 2)

    def test_text_report_explains_the_late_fee(self):
        from tax_engine import render_table
        inp = {"regime": "new", "income": {"other_sources": {"fd_interest": 300_000}},
               "due_date": "2026-07-31", "filing_date": "2026-12-28"}
        self.assertIn("set filing_required to true", render_table(compute(inp)))
        self.assertIn("makes the return mandatory", render_table(compute(dict(inp, taxes_paid={"tds": 30_000}))))

    def test_highest_exemption_stays_in_the_1000_band(self):
        # The old regime at 80+ has the highest exemption, 5L: still the 1,000 band.
        i = self.fees("old", age_category="super_senior", taxes_paid={"tds": 50_000},
                      income={"other_sources": {"other": 500_000}})
        self.assertEqual(i["234F"], 1_000)

    def test_tax_year_2026_27_leaves_the_tds_trigger_to_the_user(self):
        inp = {"financial_year": "2026-27", "regime": "new", "filing_date": "2027-09-15",
               "income": {"other_sources": {"fd_interest": 300_000}}, "taxes_paid": {"tds": 30_000}}
        self.assertEqual(compute(inp)["new"]["interest_and_fees"]["234F"], 0)
        self.assertEqual(compute(dict(inp, filing_required=True))["new"]["interest_and_fees"]["234F"], 1_000)


class TestMixedPresumptiveVerification(unittest.TestCase):
    def test_warning_covers_both_years_purposes_and_sections(self):
        from tax_engine import render_table
        for fy, year in (("2025-26", 2025), ("2026-27", 2026)):
            for purpose in ("return", "advance_tax"):
                for label in ("44AD", "44ADA"):
                    for other in ({"salary": {"gross": 1_500_000}},
                                  {"other_sources": {"fd_interest": 200_000}},
                                  {"capital_gains": {"ltcg_112a": 200_000}},
                                  {"house_property": [{"type": "let_out", "rent_received": 200_000}]}):
                        with self.subTest(fy=fy, purpose=purpose, label=label, other=other):
                            inp = {"financial_year": fy, "purpose": purpose,
                                   "income": dict(other, business_presumptive_income=3_000_000,
                                                  presumptive_section=label)}
                            inp.update({"filing_date": f"{year + 1}-07-20"} if purpose == "return"
                                       else {"as_of_date": f"{year}-12-10"})
                            r = compute(inp)
                            review = r["verification_required"]
                            self.assertEqual(review["regimes"], ["new", "old"])
                            for regime in review["regimes"]:
                                self.assertIn(review["message"], r[regime]["warnings"])
                            rendered = render_table(r)
                            self.assertLess(rendered.index("VERIFICATION REQUIRED"),
                                            rendered.index("[NEW REGIME]"))
                            self.assertEqual(rendered.count(review["message"]), 1)
                            if fy == "2026-27":
                                self.assertIn("TY 2026-27 utility treatment is unverified", review["message"])

    def test_issue_probe_and_historical_replay(self):
        inp = {"regime": "new", "filing_date": "2026-07-31",
               "income": {"salary": {"gross": 1_500_000},
                          "business_presumptive_income": 800_000, "presumptive_section": "44AD"},
               "taxes_paid": {"advance_tax": [{"date": "2026-03-10", "amount": 300_000}]}}
        r = compute(inp)
        self.assertEqual(r["new"]["interest_and_fees"]["234C"], 3945)
        self.assertEqual(r["verification_required"]["regimes"], ["new"])
        self.assertEqual(r, compute(inp, today=date(2035, 10, 20)))
        self.assertEqual(r["new"]["tax"]["total_tax_liability"], 266_500)

    def test_itr3_mixed_return_with_annual_rebate_surcharge_and_credits(self):
        # AY 2026-27 common utility v1.2.5, ITR-3. At 12.75L salary the
        # non-business taxable income is 12L, but the full return has no rebate.
        # 62,400 × 15/45/75%, each shortfall floored to 100 × 3%, gives 2,523.
        for regime, salary, profit, tds, june, expected in [
            ("new", 1_275_000, 800_000, 0, 0, 2523),
            ("new", 1_275_000, 800_000, 0, 30_000, 504),
            ("new", 1_500_000, 4_500_000, 0, 0, 4338),
            ("new", 1_500_000, 800_000, 50_000, 0, 1920),
            ("old", 1_500_000, 800_000, 0, 0, 10422),
            ("old", 1_500_000, 800_000, 50_000, 0, 8397),
        ]:
            for label in ("44AD", "44ADA"):
                with self.subTest(regime=regime, salary=salary, profit=profit, tds=tds, june=june, label=label):
                    payments = [{"date": "2026-03-10", "amount": 2_000_000}]
                    if june:
                        payments.append({"date": "2025-06-10", "amount": june})
                    inp = {"regime": regime, "business_regime": regime, "filing_date": "2026-07-31",
                           "income": {"salary": {"gross": salary}, "business_presumptive_income": profit,
                                      "presumptive_section": label},
                           "taxes_paid": {"tds": tds, "advance_tax": payments}}
                    r = compute(inp)
                    self.assertEqual(r[regime]["interest_and_fees"]["234C"], expected)
                    self.assertEqual(r["verification_required"]["regimes"], [regime])

    def test_itr3_component_payment_cutoffs_and_liability_threshold(self):
        for salary, tds, payment_day, amount, march, expected in (
                (1_500_000, 0, "2025-06-16", 97_500, 300_000, 0),
                (1_500_000, 0, "2025-06-17", 97_500, 300_000, 438),
                (1_500_000, 0, "2025-09-20", 97_500, 300_000, 438),
                (1_500_000, 0, "2025-09-21", 97_500, 300_000, 1752),
                (987_650, 138_231, "2025-06-10", 3562, 0, 64)):
            with self.subTest(salary=salary, payment_day=payment_day):
                payments = [{"date": payment_day, "amount": amount}]
                if march:
                    payments.append({"date": "2026-03-10", "amount": march})
                inp = {"regime": "new", "filing_date": "2026-07-31",
                       "income": {"salary": {"gross": salary}, "business_presumptive_income": 800_000,
                                  "presumptive_section": "44AD"},
                       "taxes_paid": {"advance_tax": payments, "tds": tds}}
                result = compute(inp)
                self.assertEqual(result["new"]["interest_and_fees"]["234C"], expected)
                self.assertIn("new", result["verification_required"]["regimes"])

    def test_timed_income_cannot_inherit_salary_only_split(self):
        inp = {"income": {"business_presumptive_income": 800_000, "presumptive_section": "44AD",
                          "other_sources": {"dividends": 1_500_000}},
               "business_regime": "new", "filing_date": "2026-07-31",
               "taxes_paid": {"advance_tax": [{"date": "2026-03-10", "amount": 600_000}]}}
        r = compute(inp)
        self.assertEqual(r["new"]["interest_and_fees"]["234C"], 0)
        self.assertEqual(r["verification_required"]["regimes"], ["new", "old"])
        self.assertTrue(r["comparison"]["conditional"])

    def test_split_does_not_change_the_next_year_or_payment_advice(self):
        income = {"salary": {"gross": 1_500_000}, "business_presumptive_income": 800_000,
                  "presumptive_section": "44ADA"}
        for fy, year in (("2025-26", 2025), ("2026-27", 2026)):
            r = compute({"financial_year": fy, "purpose": "advance_tax", "regime": "new",
                         "as_of_date": f"{year}-06-01", "expected_tax_credits": {}, "income": income})
            self.assertEqual(r["new"]["advance_tax"]["next_payment"],
                             {"kind": "instalment", "amount": 266500, "due_date": f"{year + 1}-03-15"})
            self.assertIn("verification_required", r)
        r = compute({"financial_year": "2026-27", "income": income, "filing_date": "2027-07-31",
                     "taxes_paid": {"advance_tax": [{"date": "2027-03-10", "amount": 300_000}]}})
        self.assertEqual(r["new"]["interest_and_fees"]["234C"], 0)
        self.assertIn("TY 2026-27 utility treatment is unverified", r["verification_required"]["message"])

    def test_no_warning_for_unaffected_inputs_or_credit_covered_liability(self):
        for fy, year in (("2025-26", 2025), ("2026-27", 2026)):
            for purpose in ("return", "advance_tax"):
                base = {"financial_year": fy, "purpose": purpose, "regime": "new",
                        "income": {"business_presumptive_income": 3_000_000,
                                   "presumptive_section": "44AD"}}
                base.update({"filing_date": f"{year + 1}-07-20"} if purpose == "return"
                            else {"as_of_date": f"{year}-12-10"})
                self.assertNotIn("verification_required", compute(base))
                salary = deepcopy(base)
                salary["income"] = {"salary": {"gross": 3_000_000}}
                self.assertNotIn("verification_required", compute(salary))
                covered = deepcopy(base)
                covered["income"]["salary"] = {"gross": 1_500_000}
                credit_key = "expected_tax_credits" if purpose == "advance_tax" else "taxes_paid"
                covered[credit_key] = {"tds": 2_000_000}
                self.assertNotIn("verification_required", compute(covered))

    def test_warning_only_lists_regimes_with_advance_tax_liability(self):
        r = compute({"income": {"salary": {"gross": 500_000},
                                 "business_presumptive_income": 500_000,
                                 "presumptive_section": "44AD"}})
        self.assertEqual(r["verification_required"]["regimes"], ["old"])

    def test_legacy_optional_heads_and_single_property_remain_accepted(self):
        for field in ("house_property", "capital_gains", "other_sources"):
            inp = {"income": {"business_presumptive_income": 3_000_000,
                              "presumptive_section": "44AD", field: None}}
            self.assertNotIn("verification_required", compute(inp))
        r = compute({"income": {"business_presumptive_income": 3_000_000,
                                 "presumptive_section": "44AD",
                                 "house_property": {"type": "let_out", "rent_received": 200_000}}})
        self.assertEqual(r["verification_required"]["regimes"], ["new", "old"])


class TestNewRegime(unittest.TestCase):
    def test_salary_1275k_is_zero(self):
        # 12.75L - 75k std = 12L slab income -> tax 60k, 87A rebate 60k -> 0
        r = compute({"income": {"salary": {"gross": 1_275_000}}})
        self.assertEqual(new_liab(r), 0)

    def test_salary_25l(self):
        # 24.25L -> 300000 + 30%*25000 = 307500; *1.04 = 319800
        r = compute({"income": {"salary": {"gross": 2_500_000}}})
        self.assertEqual(new_liab(r), 319_800)

    def test_marginal_relief_at_121l(self):
        # Other income 12.1L (no std ded): slab tax 61500 > excess 10000
        # -> pay 10000 + 4% cess = 10400
        r = compute({"income": {"other_sources": {"other": 1_210_000}}})
        self.assertEqual(new_liab(r), 10_400)

    def test_ltcg_stays_out_of_the_fy2025_26_rebate_limit(self):
        r = compute({"income": {"salary": {"gross": 1_275_000},
                                "capital_gains": {"ltcg_112a": 200_000}}})
        # Income without the gain is 12L, so the slab tax of 60,000 is
        # rebated in full. (2L - 1.25L) * 12.5% = 9,375; with cess = 9,750.
        self.assertEqual(new_liab(r), 9_750)
        self.assertEqual(r["new"]["tax"]["rebate_87a"], 60_000)

    def test_stcg_kept_out_of_rebate(self):
        # Salary 6.75L (slab 6L) + STCG 111A 1L; total 7L <= 12L so rebate applies
        # but only to slab tax (10000). STCG 20% = 20000 stays. *1.04 = 20800
        r = compute({"income": {"salary": {"gross": 675_000},
                                "capital_gains": {"stcg_111a": 100_000}}})
        self.assertEqual(new_liab(r), 20_800)

    def test_ltcg_only_absorbed_by_basic_exemption(self):
        # Only income: LTCG 112A 3L. Taxable after 1.25L exemption = 1.75L,
        # fully absorbed by unused 4L basic exemption -> 0
        r = compute({"income": {"capital_gains": {"ltcg_112a": 300_000}}})
        self.assertEqual(new_liab(r), 0)

    def test_surcharge_10pct_at_60l_salary(self):
        # 59.25L slab: 300000 + 30%*3525000 = 1357500; +10% surcharge = 1493250
        # no marginal relief (excess income 925000 > extra tax); *1.04 = 1552980
        r = compute({"income": {"salary": {"gross": 6_000_000}}})
        self.assertEqual(new_liab(r), 1_552_980)

    def test_surcharge_marginal_relief_on_ltcg_heavy_income(self):
        # LTCG 112A 50,00,010 only. Taxable = 50,00,010 - 1,25,000 - 4,00,000(BE)
        # = 44,75,010 -> tax 5,59,376.25, surcharge 10% = 55,937.63.
        # Tax at the 50L threshold with the same mix = 44,75,000*12.5% = 5,59,375;
        # relief caps tax+surcharge at 5,59,375 + 10 -> 5,59,385 *1.04 = 5,81,760
        r = compute({"regime": "new",
                     "income": {"capital_gains": {"ltcg_112a": 5_000_010}}})
        self.assertEqual(new_liab(r), 581_760)
        self.assertGreater(r["new"]["tax"]["surcharge_marginal_relief"], 0)

    def test_surcharge_15pct_cap_and_relief_stcg_above_1cr(self):
        # STCG 111A 1,01,00,000: taxable 97,00,000 -> tax 19,40,000; 15% cap
        # surcharge 2,91,000; at 1cr threshold: 96,00,000*20%*1.10 = 21,12,000;
        # relief 19,000 -> 22,12,000 *1.04 = 23,00,480
        r = compute({"regime": "new",
                     "income": {"capital_gains": {"stcg_111a": 10_100_000}}})
        self.assertEqual(new_liab(r), 2_300_480)

    def test_surcharge_25pct_cap_new_regime_6cr(self):
        # Salary 6cr new regime: slab income 5,99,25,000 -> tax 1,75,57,500;
        # surcharge capped at 25% = 43,89,375 (no 37% tier in new regime);
        # no marginal relief (rate below 5cr threshold is also 25%);
        # *1.04 = 2,28,24,750
        r = compute({"regime": "new", "income": {"salary": {"gross": 60_000_000}}})
        self.assertEqual(new_liab(r), 22_824_750)
        self.assertEqual(r["new"]["tax"]["surcharge_rate"], 0.25)

    def test_vda_flat_30_no_rebate_no_basic_exemption(self):
        # Crypto only, 3L: 30% flat = 90000, no basic-exemption set-off,
        # no 87A against special income; *1.04 = 93600
        r = compute({"income": {"capital_gains": {"vda": 300_000}}})
        self.assertEqual(new_liab(r), 93_600)

    def test_sop_interest_ignored_in_new_but_allowed_in_old(self):
        # Salary 20L, self-occupied home-loan interest 2.5L
        # NEW: 19.25L -> 20k+40k+60k+65k = 185000 *1.04 = 192400
        # OLD: 19.5L - 2L(capped) = 17.5L -> 12500+100000+225000 = 337500 *1.04 = 351000
        r = compute({"income": {"salary": {"gross": 2_000_000},
                                "house_property": [{"type": "self_occupied",
                                                    "interest_paid": 250_000}]}})
        self.assertEqual(new_liab(r), 192_400)
        self.assertEqual(old_liab(r), 351_000)
        self.assertEqual(r["comparison"]["recommended_regime"], "new")


class TestOldRegime(unittest.TestCase):
    def test_salary_10l_with_80c(self):
        # 10L - 50k std = 9.5L; -1.5L 80C = 8L -> 12500 + 60000 = 72500 *1.04 = 75400
        r = compute({"income": {"salary": {"gross": 1_000_000}},
                     "deductions": {"80c": 150_000}})
        self.assertEqual(old_liab(r), 75_400)

    def test_80c_capped(self):
        r = compute({"income": {"salary": {"gross": 1_000_000}},
                     "deductions": {"80c": 300_000}})
        self.assertEqual(r["old"]["deductions"]["80c"], 150_000)

    def test_old_rebate_under_5l(self):
        # 5.4L - 50k std = 4.9L -> tax 12000 -> rebate 12000 -> 0
        r = compute({"income": {"salary": {"gross": 540_000}}})
        self.assertEqual(old_liab(r), 0)

    def test_rebate_survives_288a_rounding_band(self):
        # s.288A rounds total income to nearest 10: old-regime 5,00,004 -> 5,00,000
        # keeps the 12,500 rebate -> zero tax. New-regime slab 12,00,004 likewise.
        r = compute({"regime": "old",
                     "income": {"other_sources": {"other": 500_004}}})
        self.assertEqual(old_liab(r), 0)
        r2 = compute({"regime": "new", "income": {"salary": {"gross": 1_275_004}}})
        self.assertEqual(r2["new"]["tax"]["total_tax_liability"], 0)

    def test_senior_slabs(self):
        # Senior, FD interest 6L, 80TTB 50k -> TI 5.5L
        # slabs: 3L nil, 3-5L 5% = 10000, 5-5.5 20% = 10000 -> 20000 *1.04 = 20800
        r = compute({"age_category": "senior",
                     "income": {"other_sources": {"fd_interest": 600_000}}})
        self.assertEqual(old_liab(r), 20_800)


class TestRegressionLocks(unittest.TestCase):
    def test_234a_stops_at_self_assessment_payment(self):
        # Liability 2,08,000; a challan for exactly the tax is paid 5 days
        # after the due date and the return is filed in November. Charged by
        # 5 Aug: 234C 10,504 + 234F 5,000 + 234A 2,080 (Aug) + 234B 10,400
        # (Apr..Aug) = 27,984. The payment settles those first (s.140A(1)
        # Explanation), so tax of 27,984 stays unpaid and both interests run
        # three more months on 27,900: +837 each. 234A 2,917, not 4 months on
        # the whole tax (8,320).
        r = compute({"regime": "new",
                     "income": {"salary": {"gross": 2_075_000}},
                     "taxes_paid": {"self_assessment": [
                         {"date": "2026-08-05", "amount": 208_000}]},
                     "due_date": "2026-07-31", "filing_date": "2026-11-30"})
        i = r["new"]["interest_and_fees"]
        self.assertEqual(i["234A"], 2_917)
        self.assertEqual(i["234B"], 11_237)
        self.assertEqual(i["final_payable_or_refund"], 29_660)

    def test_234ab_mid_month_partial_payment_charges_month_once(self):
        # Liability 1,92,400 (salary 20L), SA 50,000 paid 15-Aug, filed 20-Sep.
        # Charged by 15-Aug: 234C 9,712 + 234F 5,000 + 234A 1,924 (Aug) +
        # 234B 9,620 (Apr..Aug) = 26,256, settled first; 23,744 reduces tax
        # to 1,68,656. Months count once from the anchor, so September adds
        # one month on 1,68,600 = 1,686 to each: 234A 3,610, 234B 11,306.
        # Charging August again on the balance would give 5,296.
        r = compute({"regime": "new", "income": {"salary": {"gross": 2_000_000}},
                     "taxes_paid": {"self_assessment": [
                         {"date": "2026-08-15", "amount": 50_000}]},
                     "due_date": "2026-07-31", "filing_date": "2026-09-20"})
        i = r["new"]["interest_and_fees"]
        self.assertEqual(i["234A"], 3_610)
        self.assertEqual(i["234B"], 11_306)
        self.assertEqual(i["final_payable_or_refund"], 172_030)

    def test_hp_loss_sets_off_against_ltcg(self):
        # s.71: let-out loss 2,00,000 + LTCG 112A 5,00,000 (old regime).
        # Loss absorbs the taxable gain; remainder soaked by basic exemption.
        # Total income 3,00,000 == GTI (never TI > GTI), tax = 0.
        r = compute({"regime": "old",
                     "income": {"house_property": [{"type": "let_out",
                                                    "interest_paid": 200_000}],
                                "capital_gains": {"ltcg_112a": 500_000}}})
        c = r["old"]
        self.assertEqual(c["tax"]["total_tax_liability"], 0)
        self.assertEqual(c["total_income"], 300_000)
        self.assertEqual(c["gross_total_income"], 300_000)

    def test_hp_muni_taxes_above_rent_make_no_loss(self):
        # s.23(2)/s.24(a): municipal taxes are deductible only up to the
        # annual value - NAV can never be negative. Rent 1L, muni 2L: the
        # NAV clamps to 0, so a let-out property with no interest produces
        # NO house-property loss at all (a negative NAV would have let a
        # 1L loss set off against other heads under s.71 - unlawful).
        r = compute({"regime": "old", "income": {"house_property": [
            {"type": "let_out", "rent_received": 100_000,
             "municipal_taxes": 200_000}]}})
        c = r["old"]
        self.assertEqual(c["heads"]["house_property"]["income"], 0)
        self.assertEqual(c["total_income"], 0)
        self.assertEqual(c["tax"]["total_tax_liability"], 0)
        self.assertTrue(any("Municipal taxes exceed rent" in w
                            for w in c["warnings"]))

    def test_hp_muni_taxes_above_rent_loss_limited_to_interest(self):
        # Same facts plus 50k interest: the loss is the interest ALONE
        # (50,000) - never 1,50,000. With salary 10L (old regime):
        # 10L - 50k std - 50k loss = 9L -> 92,500 + 4% = 96,200.
        r = compute({"regime": "old", "income": {
            "salary": {"gross": 1_000_000},
            "house_property": [{"type": "let_out", "rent_received": 100_000,
                                "municipal_taxes": 200_000,
                                "interest_paid": 50_000}]}})
        c = r["old"]
        self.assertEqual(c["heads"]["house_property"]["income"], -50_000)
        self.assertEqual(c["total_income"], 900_000)
        self.assertEqual(old_liab(r), 96_200)

    def test_hp_vacant_with_muni_taxes_no_loss(self):
        # Regression lock: a vacant let-out property (rent 0) paying muni
        # taxes 1L once booked a 1L loss. With the NAV clamp it contributes
        # nothing - only interest can create a house-property loss.
        r = compute({"income": {"house_property": [
            {"type": "let_out", "rent_received": 0,
             "municipal_taxes": 100_000}]}})
        for rk in ("new", "old"):
            self.assertEqual(r[rk]["heads"]["house_property"]["income"], 0)

    def test_hp_muni_taxes_equal_to_rent_income_is_interest_only(self):
        # Boundary: muni == rent -> NAV exactly 0; income is -interest only.
        r = compute({"regime": "old", "income": {"house_property": [
            {"type": "let_out", "rent_received": 100_000,
             "municipal_taxes": 100_000, "interest_paid": 100_000}]}})
        c = r["old"]
        self.assertEqual(c["heads"]["house_property"]["income"], -100_000)
        self.assertFalse(any("Municipal taxes exceed rent" in w
                             for w in c["warnings"]))

    def test_belated_return_forces_new_regime(self):
        # Old regime is cheaper here, but a belated return (s.139(4)) cannot
        # opt out of the new regime - recommendation must be forced to new.
        inp = {"income": {"salary": {"gross": 3_000_000,
                                     "exempt_allowances": 500_000},
                          "house_property": [{"type": "self_occupied",
                                              "interest_paid": 200_000}]},
               "deductions": {"80c": 150_000, "80ccd_1b": 50_000, "80d": 25_000},
               "due_date": "2026-07-31", "filing_date": "2026-09-10"}
        r = compute(inp)
        self.assertLess(r["comparison"]["old_total"], r["comparison"]["new_total"])
        self.assertEqual(r["comparison"]["recommended_regime"], "new")
        self.assertIn("belated", r["comparison"]["note"].lower())

    def test_old_rebate_not_applied_against_vda(self):
        # Old regime, slab 2,00,000 + VDA 1,00,000 (total 3L <= 5L): the 87A
        # rebate must NOT offset the 30% VDA tax -> 30,000 * 1.04 = 31,200
        r = compute({"regime": "old",
                     "income": {"other_sources": {"other": 200_000},
                                "capital_gains": {"vda": 100_000}}})
        self.assertEqual(old_liab(r), 31_200)

    def test_stray_advance_treated_as_self_assessment(self):
        # Advance tax dated after 31-Mar-2026 is not advance tax (s.211): it
        # must not suppress 234B/234C, but still counts as money paid. Tax
        # 1,09,200; by 30-Jun 234C 5,511 + 234B 3,276 (Apr..Jun) are settled
        # first, leaving tax of 17,987, which bears one more month: 179.
        r = compute({"regime": "new",
                     "income": {"other_sources": {"other": 1_500_000}},
                     "taxes_paid": {"advance_tax": [
                         {"date": "2026-06-30", "amount": 100_000}]},
                     "due_date": "2026-09-15", "filing_date": "2026-07-20"})
        i = r["new"]["interest_and_fees"]
        self.assertEqual(i["234B"], 3_455)   # not zero
        self.assertEqual(i["234C"], 5_511)   # unaffected by the stray payment

    def test_r10_monotonic_at_float_epsilon_boundary(self):
        # Fuzzer-found: a true half-point (259,025.0) carried as ...4.999...97
        # used to round down, making more income cost less tax.
        base = {"regime": "new",
                "income": {"business_presumptive_income": 51_521,
                           "capital_gains": {"ltcg_other": 1_274_900,
                                             "vda": 299_000},
                           "salary": {"gross": 771_850}}}
        bumped = {"regime": "new",
                  "income": {"business_presumptive_income": 51_521,
                             "capital_gains": {"ltcg_other": 1_274_900,
                                               "vda": 299_000},
                             "salary": {"gross": 771_850 + 52_880}}}
        self.assertGreaterEqual(compute(bumped)["new"]["tax"]["total_tax_liability"],
                                compute(base)["new"]["tax"]["total_tax_liability"])


class TestInterestAndFees(unittest.TestCase):
    def test_234f_late_fee_5000(self):
        r = compute({"income": {"salary": {"gross": 1_000_000}},
                     "deductions": {"80c": 150_000},
                     "taxes_paid": {"tds": 75_400},
                     "due_date": "2026-09-15", "filing_date": "2026-10-01"})
        i = r["old"]["interest_and_fees"]
        self.assertEqual(i["234F"], 5_000)
        self.assertEqual(i["234A"], 0)  # nothing unpaid

    def test_234b_and_234c_no_prepaid(self):
        # New regime, other income 15L: tax 105000 *1.04 = 109200, nothing prepaid,
        # filed on time (2026-07-31).
        # 234B: 109200 * 1% * 4 months (Apr-Jul) = 4368
        # 234C: floor100 bases: Q1 16300*3%=489, Q2 49100*3%=1473,
        #       Q3 81900*3%=2457, Q4 109200*1%=1092 -> 5511
        r = compute({"regime": "new",
                     "income": {"other_sources": {"other": 1_500_000}},
                     "due_date": "2026-09-15", "filing_date": "2026-07-31"})
        i = r["new"]["interest_and_fees"]
        self.assertEqual(r["new"]["tax"]["total_tax_liability"], 109_200)
        self.assertEqual(i["234B"], 4_368)
        self.assertEqual(i["234C"], 5_511)
        self.assertEqual(i["234F"], 0)

    def test_234b_stops_at_self_assessment_payment(self):
        # Liability 1,09,200, nothing prepaid, filed 2026-09-10 (on time).
        # A 2026-07-20 challan covering tax plus the interest charged to
        # that day (234C 5,511 + 234B Apr..Jul 4,368) stops 234B at 4,368,
        # not at the filing month (s.234B(2)).
        base = {"regime": "new",
                "income": {"other_sources": {"other": 1_500_000}},
                "due_date": "2026-09-15", "filing_date": "2026-09-10"}
        r = compute({**base, "taxes_paid": {"self_assessment": [
            {"date": "2026-07-20", "amount": 119_079}]}})
        i = r["new"]["interest_and_fees"]
        self.assertEqual(i["234B"], 4_368)
        self.assertEqual(i["234A"], 0)
        self.assertEqual(i["final_payable_or_refund"], 0)
        # A challan for the bare tax settles the 9,879 of interest first,
        # so that much tax stays unpaid for Aug and Sep: 2 x 98 more.
        r = compute({**base, "taxes_paid": {"self_assessment": [
            {"date": "2026-07-20", "amount": 109_200}]}})
        i = r["new"]["interest_and_fees"]
        self.assertEqual(i["234B"], 4_564)
        self.assertEqual(i["final_payable_or_refund"], 10_080)

    def test_presumptive_only_single_march_installment(self):
        # Presumptive 20L only (tax 2,08,000), 100% advance paid 10-Mar:
        # fully compliant under the single 15-Mar installment rule -> no 234B/C
        r = compute({"regime": "new",
                     "income": {"business_presumptive_income": 2_000_000, "presumptive_section": "44AD"},
                     "taxes_paid": {"advance_tax": [
                         {"date": "2026-03-10", "amount": 208_000}]},
                     "due_date": "2026-08-31", "filing_date": "2026-08-30"})
        i = r["new"]["interest_and_fees"]
        self.assertEqual(i["234B"], 0)
        self.assertEqual(i["234C"], 0)

    def test_234a_one_month_when_due_date_is_month_end(self):
        # Due 30-Nov, filed 31-Dec: the period 1-Dec..31-Dec is exactly one
        # month -> 1% once on 1,09,200 = 1,092 (day-of-month comparison must
        # not double-count month-end)
        r = compute({"regime": "new",
                     "income": {"other_sources": {"other": 1_500_000}},
                     "due_date": "2026-11-30", "filing_date": "2026-12-31"})
        self.assertEqual(r["new"]["interest_and_fees"]["234A"], 1_092)

    def test_final_payable_rounded_to_10_288b(self):
        # Liability 1,09,200, TDS 1,00,013 -> raw net 9,187, s.288B -> 9,190
        r = compute({"regime": "new",
                     "income": {"other_sources": {"other": 1_500_000}},
                     "taxes_paid": {"tds": 100_013},
                     "due_date": "2026-09-15", "filing_date": "2026-07-31"})
        self.assertEqual(r["new"]["interest_and_fees"]["final_payable_or_refund"], 9_190)

    def test_senior_no_business_exempt_from_234bc(self):
        # s.207(2): resident senior with no business income owes no advance tax
        r = compute({"age_category": "senior", "regime": "old",
                     "income": {"other_sources": {"fd_interest": 1_500_000}},
                     "due_date": "2026-07-31", "filing_date": "2026-07-30"})
        i = r["old"]["interest_and_fees"]
        self.assertEqual(i["234B"], 0)
        self.assertEqual(i["234C"], 0)

    def test_no_234f_below_basic_exemption(self):
        # Total income under 4L (new regime basic exemption) filed late -> no fee
        r = compute({"regime": "new",
                     "income": {"other_sources": {"other": 350_000}},
                     "due_date": "2026-07-31", "filing_date": "2026-09-01"})
        self.assertEqual(r["new"]["interest_and_fees"]["234F"], 0)

    def test_no_234bc_when_tds_covers(self):
        r = compute({"regime": "new",
                     "income": {"salary": {"gross": 2_500_000}},
                     "taxes_paid": {"tds": 319_800},
                     "due_date": "2026-09-15", "filing_date": "2026-07-31"})
        i = r["new"]["interest_and_fees"]
        self.assertEqual(i["234B"], 0)
        self.assertEqual(i["234C"], 0)
        self.assertEqual(i["final_payable_or_refund"], 0)


class TestSelfAssessmentPayments(unittest.TestCase):
    """s.140A(1) Explanation / s.266(3): a payment after the year settles the
    fee, then interest charged to that date, then tax."""

    def years(self):
        return (("2025-26", 2026), ("2026-27", 2027))

    def test_april_payment_of_bare_tax_leaves_interest_running(self):
        # Interest income 20L, tax 2,08,000, nothing prepaid. 234C 10,504.
        # 30-Apr challan of 2,08,000: 234B April 2,080; 12,584 of charges are
        # settled first, so tax of 12,584 stays unpaid. May..Jul on 12,500
        # adds 375: 234B 2,455, payable 12,959 -> 12,960.
        for fy, y in self.years():
            with self.subTest(fy=fy):
                r = compute({"financial_year": fy, "regime": "new",
                             "income": {"other_sources": {"other": 2_000_000}},
                             "taxes_paid": {"self_assessment": [
                                 {"date": f"{y}-04-30", "amount": 208_000}]},
                             "due_date": f"{y}-07-31", "filing_date": f"{y}-07-28"},
                            today=date(y, 7, 28))
                i = r["new"]["interest_and_fees"]
                self.assertEqual((i["234A"], i["234B"], i["234C"], i["234F"]),
                                 (0, 2_455, 10_504, 0))
                self.assertEqual(i["final_payable_or_refund"], 12_960)
                self.assertEqual(i["payment_allocation"], [
                    {"date": f"{y}-04-30", "amount": 208_000, "to_fee_and_interest": 12_584,
                     "to_tax": 195_416, "excess": 0, "tax_still_unpaid": 12_584}])
                self.assertTrue(any("payment_allocation" in a for a in i["assumptions"]))

    def test_may_payment_of_bare_tax(self):
        # The third example in docs/payment-corrections-1.3.3.md. Tax 1,09,200
        # paid 20-May, filed 28-Jul against a 31-Jul due date. Charged by
        # 20-May: 234C 5,511 + 234B Apr..May 2,184 = 7,695, so tax of 7,695
        # stays unpaid; Jun..Jul on 7,600 adds 152. Payable 7,847 -> 7,850.
        r = compute({"regime": "new", "income": {"other_sources": {"other": 1_500_000}},
                     "taxes_paid": {"self_assessment": [
                         {"date": "2026-05-20", "amount": 109_200}]},
                     "due_date": "2026-07-31", "filing_date": "2026-07-28"},
                    today=date(2026, 7, 28))
        i = r["new"]["interest_and_fees"]
        self.assertEqual((i["234B"], i["234C"]), (2_336, 5_511))
        self.assertEqual(i["final_payable_or_refund"], 7_850)

    def test_overpayment_is_reported_as_excess_not_tax(self):
        # Tax 2,08,000; 2,50,000 paid 30-Apr. Charges 12,584 (234C 10,504 +
        # April 234B 2,080), tax 2,08,000, and 29,416 is refundable.
        r = compute({"regime": "new", "income": {"other_sources": {"other": 2_000_000}},
                     "taxes_paid": {"self_assessment": [
                         {"date": "2026-04-30", "amount": 250_000}]},
                     "due_date": "2026-07-31", "filing_date": "2026-07-28"},
                    today=date(2026, 7, 28))
        i = r["new"]["interest_and_fees"]
        self.assertEqual(i["payment_allocation"], [
            {"date": "2026-04-30", "amount": 250_000, "to_fee_and_interest": 12_584,
             "to_tax": 208_000, "excess": 29_416, "tax_still_unpaid": 0}])
        self.assertEqual(i["final_payable_or_refund"], -29_420)

    def test_late_arising_income_marks_interest_unverified(self):
        # 234C treats a February share sale as if it arose before June, and
        # payments now meet that interest first, so the figures that follow
        # from it carry a flag until the utility has been checked.
        inp = {"regime": "new", "income": {"other_sources": {"other": 2_000_000},
                                           "capital_gains": {"stcg_111a": 1_000_000}},
               "taxes_paid": {"advance_tax": [{"date": "2026-03-10", "amount": 208_000}],
                              "self_assessment": [{"date": "2026-04-30", "amount": 208_000}]},
               "due_date": "2026-07-31", "filing_date": "2026-07-28"}
        r = compute(inp, today=date(2026, 7, 28))["new"]
        self.assertEqual(r["interest_and_fees"]["unverified"], ["234C_income_timing"])
        self.assertTrue(any("arose later" in w for w in r["warnings"]))
        del inp["income"]["capital_gains"]
        r = compute(inp, today=date(2026, 7, 28))["new"]
        self.assertNotIn("unverified", r["interest_and_fees"])
        self.assertFalse(any("arose later" in w for w in r["warnings"]))

    def test_payment_before_due_date_does_not_meet_a_later_fee(self):
        # Tax 2,08,000 paid 20-Jul (before the 31-Jul due date), return filed
        # 10-Aug. On 20-Jul only 234C 10,504 + 234B Apr..Jul 8,320 exist, so
        # tax of 18,824 stays unpaid. Filing late then adds the 5,000 fee,
        # 234A for August on 18,800 = 188 and one more 234B month = 188.
        r = compute({"regime": "new", "income": {"salary": {"gross": 2_075_000}},
                     "taxes_paid": {"self_assessment": [
                         {"date": "2026-07-20", "amount": 208_000}]},
                     "due_date": "2026-07-31", "filing_date": "2026-08-10"})
        i = r["new"]["interest_and_fees"]
        self.assertEqual((i["234A"], i["234B"], i["234C"], i["234F"]),
                         (188, 8_508, 10_504, 5_000))
        self.assertEqual(i["final_payable_or_refund"], 24_200)

    def test_small_late_payment_goes_wholly_to_fee_and_interest(self):
        # Tax 1,09,200, due 31-Jul, 5,000 paid 10-Aug, filed 20-Aug. Charges
        # on 10-Aug: 234C 5,511 + fee 5,000 + 234A 1,092 + 234B 5,460. The
        # payment is smaller than that, so no tax is discharged.
        r = compute({"regime": "new", "income": {"other_sources": {"other": 1_500_000}},
                     "taxes_paid": {"self_assessment": [
                         {"date": "2026-08-10", "amount": 5_000}]},
                     "due_date": "2026-07-31", "filing_date": "2026-08-20"})
        i = r["new"]["interest_and_fees"]
        self.assertEqual(i["payment_allocation"][0]["to_tax"], 0)
        self.assertEqual((i["234A"], i["234B"]), (1_092, 5_460))
        self.assertEqual(i["final_payable_or_refund"], 121_260)

    def test_two_payments_that_clear_everything(self):
        # Tax 1,09,200, filed on time on 31-Jul. 60,000 on 10-May meets
        # 234C 5,511 + 234B Apr..May 2,184 first: tax left 56,895. Jun..Jul
        # on 56,800 adds 1,136. A filing-day challan of 58,031 clears it.
        r = compute({"regime": "new", "income": {"other_sources": {"other": 1_500_000}},
                     "taxes_paid": {"self_assessment": [
                         {"date": "2026-05-10", "amount": 60_000},
                         {"date": "2026-07-31", "amount": 58_031}]},
                     "due_date": "2026-07-31", "filing_date": "2026-07-31"})
        i = r["new"]["interest_and_fees"]
        self.assertEqual(i["234B"], 3_320)
        self.assertEqual(i["final_payable_or_refund"], 0)
        self.assertEqual([a["tax_still_unpaid"] for a in i["payment_allocation"]], [56_895, 0])

    def test_senior_pays_only_late_return_interest(self):
        # Senior with no business income: no advance tax, so no 234B/234C.
        # Tax 1,09,200 paid 10-Aug, filed 15-Oct against a 31-Jul due date:
        # fee 5,000 + 234A August 1,092 come first, tax of 6,092 stays
        # unpaid for Sep and Oct: 2 x 60.
        r = compute({"regime": "new", "age_category": "senior",
                     "income": {"other_sources": {"other": 1_500_000}},
                     "taxes_paid": {"self_assessment": [
                         {"date": "2026-08-10", "amount": 109_200}]},
                     "due_date": "2026-07-31", "filing_date": "2026-10-15"})
        i = r["new"]["interest_and_fees"]
        self.assertEqual((i["234A"], i["234B"], i["234C"], i["234F"]), (1_212, 0, 0, 5_000))
        self.assertEqual(i["final_payable_or_refund"], 6_210)

    def test_payment_after_filing_date_is_refused(self):
        # A December challan cannot be claimed in a return filed in July:
        # crediting it hid 2,08,000 of the 2,26,820 payable.
        for fy, y in self.years():
            inp = {"financial_year": fy, "regime": "new",
                   "income": {"other_sources": {"other": 2_000_000}},
                   "due_date": f"{y}-07-31", "filing_date": f"{y}-07-28"}
            for field in ("self_assessment", "advance_tax"):
                with self.subTest(fy=fy, field=field):
                    late = {**inp, "taxes_paid": {field: [{"date": f"{y}-12-10", "amount": 208_000}]}}
                    with self.assertRaisesRegex(ValueError, "after filing_date"):
                        compute(late, today=date(y, 12, 16))
            r = compute(inp, today=date(y, 12, 16))
            self.assertEqual(r["new"]["interest_and_fees"]["final_payable_or_refund"], 226_820)
            same_day = {**inp, "taxes_paid": {"self_assessment": [
                {"date": f"{y}-07-28", "amount": 226_820}]}}
            self.assertEqual(compute(same_day, today=date(y, 12, 16))
                             ["new"]["interest_and_fees"]["final_payable_or_refund"], 0)

    def test_form16_figures_without_gross_salary_are_refused(self):
        # Leaving out salary.gross used to tax no salary: tax 0 and the whole
        # 2,92,500 of TDS shown as a refund. With gross it is tax 2,92,500
        # (24L - 75k = 23.25L: 2,00,000 + 25% of 3.25L = 2,81,250, plus cess).
        inp = {"regime": "new", "income": {"salary": {"form16_17_1": 2_400_000}},
               "taxes_paid": {"tds": 292_500}, "due_date": "2026-07-31", "filing_date": "2026-07-20"}
        with self.assertRaisesRegex(ValueError, "salary.gross is missing"):
            compute(inp)
        inp["income"]["salary"]["gross"] = None
        with self.assertRaisesRegex(ValueError, "salary.gross is missing"):
            compute(inp)
        tds_only = {"regime": "new", "taxes_paid": {"tds": 292_500},
                    "source_totals": {"form16_total_tds": 292_500},
                    "due_date": "2026-07-31", "filing_date": "2026-07-20"}
        for salary in ({}, {"income": {"salary": {"gross": 0}}}):
            with self.assertRaisesRegex(ValueError, "salary.gross is missing or zero"):
                compute({**tds_only, **salary})
        inp["income"]["salary"]["gross"] = 2_400_000
        r = compute(inp)
        self.assertEqual(new_liab(r), 292_500)
        self.assertEqual(r["new"]["interest_and_fees"]["final_payable_or_refund"], 0)

    def test_payment_before_the_income_year_is_refused(self):
        # A 30-Apr-2024 challan belongs to another year. Counting it turned
        # 2,26,820 payable into a refund.
        for fy, y in self.years():
            inp = {"financial_year": fy, "regime": "new",
                   "income": {"other_sources": {"other": 2_000_000}},
                   "due_date": f"{y}-07-31", "filing_date": f"{y}-07-28"}
            for field in ("self_assessment", "advance_tax"):
                with self.subTest(fy=fy, field=field):
                    early = {**inp, "taxes_paid": {field: [
                        {"date": f"{y - 2}-04-30", "amount": 250_000}]}}
                    with self.assertRaisesRegex(ValueError, "before FY " + fy):
                        compute(early, today=date(y, 7, 28))

    def test_null_filing_date_means_today_in_the_engine(self):
        # The validator refuses a null filing_date; the engine reads it as
        # omitted, and the payment window still applies.
        inp = {"regime": "new", "filing_date": None,
               "income": {"other_sources": {"other": 2_000_000}},
               "taxes_paid": {"self_assessment": [{"date": "2026-07-10", "amount": 1_000}]}}
        self.assertEqual(compute(inp)["new"]["interest_and_fees"]["payment_allocation"][0]["date"],
                         "2026-07-10")

    def test_payment_after_default_filing_date_is_refused(self):
        inp = {"regime": "new", "income": {"other_sources": {"other": 2_000_000}},
               "taxes_paid": {"self_assessment": [{"date": "2026-07-21", "amount": 1_000}]}}
        for filing in ({}, {"filing_date": None}):
            with self.assertRaisesRegex(ValueError, "default filing_date"):
                compute({**inp, **filing})

    def test_payment_date_in_another_format_is_refused(self):
        # Python 3.11+ reads 20261210 as a date; the engine must not, or a
        # December challan slips past the filing-date check on some versions.
        inp = {"regime": "new", "income": {"other_sources": {"other": 2_000_000}},
               "due_date": "2026-07-31", "filing_date": "2026-07-28"}
        for field in ("self_assessment", "advance_tax"):
            for bad in ("20261210", "10-12-2026", 20261210):
                with self.subTest(field=field, bad=bad):
                    with self.assertRaisesRegex(ValueError, "must be YYYY-MM-DD"):
                        compute({**inp, "taxes_paid": {field: [{"date": bad, "amount": 250_000}]}})


class TestRebateLimitReadings(unittest.TestCase):
    """The new-regime rebate limit read two ways. FY 2025-26 leads with the
    department's AY 2026-27 return utilities, which leave special-rate income
    out of the 12,00,000 test; its expected values are those utilities' own
    figures for the same returns. TY 2026-27 leads with the section's wording.
    Each year reports the tax on the other reading beside its own."""

    @staticmethod
    def run_case(net_salary, extra, year="2025-26", **more):
        income = {"salary": {"gross": net_salary + 75_000}}
        income.update(extra)
        return compute({"financial_year": year, "regime": "both", "income": income,
                        "due_date": "2026-07-31", "filing_date": "2026-07-28", **more},
                       today=date(2026, 7, 28))

    def test_fy2025_26_leads_with_the_utility_figure(self):
        # Net salary 12,00,000: slab tax 60,000, fully rebated on the
        # utility's test, so only the special-rate tax and its cess stay.
        #   112A gain 2,00,000: (2,00,000 - 1,25,000) x 12.5% = 9,375, + 4% = 9,750
        #   112A gain 1,00,000: inside the 1,25,000 exemption = 0
        #   111A gain 20,000 x 20% = 4,000, + 4% = 4,160
        #   112 gain 2,00,000 x 12.5% = 25,000, + 4% = 26,000
        #   VDA 1,00,000 x 30% = 30,000, + 4% = 31,200
        #   winnings 50,000 x 30% = 15,000, + 4% = 15,600
        # Net salary 12,10,000: slab tax 61,500 less marginal relief 51,500
        # leaves 10,000 (the income above 12,00,000).
        #   + 112A 9,375 = 19,375, + 4% = 20,150
        #   + 111A 4,000 = 14,000, + 4% = 14,560
        # On the section's wording total income is over the limit in every
        # row and the slab tax stays: add 60,000 x 1.04 = 62,400 to the
        # first six, except 111A 20,000, where marginal relief leaves the
        # 20,000 excess: 20,000 x 1.04 = 20,800. For 12,10,000: (61,500 +
        # 9,375) x 1.04 = 73,710, and 111A 20,000 leaves the 30,000 excess:
        # 30,000 x 1.04 = 31,200.
        from tax_engine import render_table
        cases = (
            (1_200_000, {"capital_gains": {"ltcg_112a": 200_000}}, 9_750, 72_150),
            (1_200_000, {"capital_gains": {"ltcg_112a": 100_000}}, 0, 62_400),
            (1_200_000, {"capital_gains": {"stcg_111a": 20_000}}, 4_160, 20_800),
            (1_200_000, {"capital_gains": {"ltcg_other": 200_000}}, 26_000, 88_400),
            (1_200_000, {"capital_gains": {"vda": 100_000}}, 31_200, 93_600),
            (1_200_000, {"other_sources": {"winnings": 50_000}}, 15_600, 52_000),
            (1_210_000, {"capital_gains": {"ltcg_112a": 200_000}}, 20_150, 73_710),
            (1_210_000, {"capital_gains": {"stcg_111a": 20_000}}, 14_560, 31_200),
        )
        for net_salary, extra, lead, other in cases:
            with self.subTest(net_salary=net_salary, extra=extra):
                result = self.run_case(net_salary, extra)
                tax = result["new"]["tax"]
                self.assertEqual(tax["total_tax_liability"], lead)
                second = tax["rebate_limit_alternative"]
                self.assertEqual(second["total_tax_liability"], other)
                self.assertEqual(second["difference"], other - lead)
                self.assertEqual(second["limit_tested_on"], "total income, special-rate income included")
                self.assertEqual(second["source"], "the wording of s.87A")
                warning = next(w for w in result["new"]["warnings"] if w.startswith("Rebate (s.87A)"))
                self.assertIn(f"Rs. {other:,} (Rs. {other - lead:,} more)", warning)
                self.assertIn("keep the higher figure in view", warning)
                self.assertFalse(result["comparison"]["conditional"])
                self.assertNotIn("rebate_limit_alternative", result["old"]["tax"])
                self.assertIn(f"REBATE LIMIT: Rs. {other:,}".replace(",", ""),
                              render_table(result).replace(",", ""))

    def test_interest_follows_the_lead_figure(self):
        # 9,750 is under the 10,000 advance-tax floor: no interest. The other
        # reading's 72,150, unpaid until 28 July 2026, carries deferment
        # interest on 15%, 45%, 75% and 100% (each rounded down to 100):
        # 10,800 x 3% + 32,400 x 3% + 54,100 x 3% + 72,100 x 1% = 3,640,
        # and shortfall interest 72,100 x 1% x 4 months = 2,884.
        result = self.run_case(1_200_000, {"capital_gains": {"ltcg_112a": 200_000}})
        self.assertEqual(result["new"]["interest_and_fees"]["total_interest_and_fee"], 0)
        self.assertEqual(result["new"]["interest_and_fees"]["final_payable_or_refund"], 9_750)
        second = result["new"]["tax"]["rebate_limit_alternative"]
        self.assertEqual(second["total_interest_and_fee"], 3_640 + 2_884)
        self.assertEqual(second["regime_total"], 72_150 + 3_640 + 2_884)
        # The engine has no dates for the gain, so that instalment interest is unverified.
        self.assertEqual(second["unverified"], ["234C_income_timing"])

    def test_a_few_rupees_between_the_readings_still_show(self):
        # Slab income 4,00,060 carries tax of 3, rebated on the department's
        # test. Equity gain 9,00,000: (9,00,000 - 1,25,000) x 12.5% = 96,875,
        # cess 3,875, liability 1,00,750. Less TDS 90,751 leaves 9,999, under
        # the 10,000 floor: no interest. On the section's wording the 3 stays:
        # 96,878 + 3,875 = 1,00,753, leaving 10,002. Both show as 1,00,750 to
        # the nearest ten, yet the second owes instalment interest of
        # (1,500 + 4,500 + 7,500) x 3% + 10,000 x 1% = 505 and shortfall
        # interest of 10,000 x 1% x 4 months = 400.
        result = compute({"financial_year": "2025-26", "regime": "new", "due_date": "2026-07-31",
                          "filing_date": "2026-07-28", "taxes_paid": {"tds": 90_751},
                          "income": {"other_sources": {"other": 400_060},
                                     "capital_gains": {"ltcg_112a": 900_000}}},
                         today=date(2026, 7, 28))
        tax = result["new"]["tax"]
        self.assertEqual((tax["net_tax_liability"], tax["total_tax_liability"]), (100_750, 100_750))
        self.assertEqual(result["new"]["interest_and_fees"]["total_interest_and_fee"], 0)
        second = tax["rebate_limit_alternative"]
        self.assertEqual((second["net_tax_liability"], second["total_tax_liability"]), (100_753, 100_750))
        self.assertEqual(second["difference"], 3)
        self.assertEqual(second["total_interest_and_fee"], 905)

    def test_surcharge_caution_survives_the_rebate(self):
        # Income 50,80,000, just over the 50,00,000 surcharge line. Without
        # the rebate the engine grants an estimated marginal relief and says
        # so. With it the engine grants none, where the department's utility
        # still does, so the caution has to stay.
        result = compute({"financial_year": "2025-26", "regime": "new", "filing_date": "2026-07-28",
                          "due_date": "2026-07-31",
                          "income": {"other_sources": {"other": 800_000},
                                     "capital_gains": {"stcg_111a": 4_280_000}}},
                         today=date(2026, 7, 28))
        self.assertEqual(result["new"]["tax"]["rebate_87a"], 20_000)
        self.assertEqual(result["new"]["tax"]["surcharge_marginal_relief"], 0)
        self.assertTrue(any("Cross-check the surcharge with the portal utility" in w
                            for w in result["new"]["warnings"]))

    def test_comparison_is_provisional_when_the_reading_decides_the_regime(self):
        # Old regime: 12,75,000 - 3,00,000 exempt - 50,000 = 9,25,000, less
        # deductions 2,25,000 = 7,00,000. Tax 12,500 + 40,000 = 52,500, plus
        # 112A 9,375 = 61,875, + 4% = 64,350; with interest it sits between
        # the new regime's 9,750 and the other reading's 78,674.
        from tax_engine import render_table
        income = {"salary": {"gross": 1_275_000, "exempt_allowances": 300_000},
                  "capital_gains": {"ltcg_112a": 200_000}}
        result = compute({"financial_year": "2025-26", "income": income,
                          "deductions": {"80c": 150_000, "80ccd_1b": 50_000, "80d": 25_000},
                          "due_date": "2026-07-31", "filing_date": "2026-07-28"},
                         today=date(2026, 7, 28))
        self.assertEqual(result["old"]["tax"]["total_tax_liability"], 64_350)
        comparison = result["comparison"]
        self.assertEqual(comparison["recommended_regime"], "new")
        self.assertTrue(comparison["conditional"])
        self.assertTrue(comparison["rebate_reading_decides"])
        self.assertIn("point to different regimes", comparison["note"])
        self.assertIn("78,674; its instalment interest needs verification", comparison["note"])
        self.assertIn("PROVISIONAL COMPARISON: the two readings of the rebate limit",
                      render_table(result))

    def test_no_second_figure_when_the_readings_agree(self):
        for net_salary, extra in ((1_200_000, {}), (1_000_000, {"capital_gains": {"ltcg_112a": 100_000}}),
                                  (2_000_000, {"capital_gains": {"stcg_111a": 200_000}})):
            for year in ("2025-26", "2026-27"):
                with self.subTest(net_salary=net_salary, extra=extra, year=year):
                    result = self.run_case(net_salary, extra, year,
                                           due_date=f"20{year[-2:]}-07-31",
                                           filing_date=f"20{year[-2:]}-07-28")
                    self.assertNotIn("rebate_limit_alternative", result["new"]["tax"])
                    self.assertFalse(any(w.startswith("Rebate (") for w in result["new"]["warnings"]))
                    self.assertNotIn("rebate_reading_decides", result["comparison"])

    def test_tax_year_2026_27_keeps_the_higher_figure(self):
        # No return utility exists for this year. The plan keeps the wording
        # of the section (72,150) and reports the earlier year's utility
        # test (9,750) beside it; 9,750 alone would fall under the 10,000
        # floor and schedule no instalments.
        result = compute({"financial_year": "2026-27", "regime": "new", "purpose": "advance_tax",
                          "as_of_date": "2026-06-01",
                          "income": {"salary": {"gross": 1_275_000},
                                     "capital_gains": {"ltcg_112a": 200_000}}})
        tax = result["new"]["tax"]
        self.assertEqual(tax["total_tax_liability"], 72_150)
        self.assertEqual(tax["rebate_limit_alternative"]["total_tax_liability"], 9_750)
        self.assertEqual(tax["rebate_limit_alternative"]["difference"], -62_400)
        self.assertEqual(tax["rebate_limit_alternative"]["limit_tested_on"],
                         "income without special-rate income")
        plan = result["new"]["advance_tax"]
        self.assertTrue(plan["advance_tax_required"])
        self.assertEqual(plan["annual_tax_liability"], 72_150)
        warning = next(w for w in result["new"]["warnings"] if w.startswith("Rebate (s.156)"))
        self.assertIn("Rs. 9,750 (Rs. 62,400 less)", warning)
        self.assertIn("keeps the higher figure", warning)



class TestInstalmentCutoffs(unittest.TestCase):
    """Interest on a FY 2025-26 return counts payments through the days the
    department's AY 2026-27 utility uses: 16 Jun, 20 Sep, 15 Dec, 16 Mar."""

    # Other income 15L, new regime: tax 1,09,200, so the cumulative targets
    # are 16,380 / 49,140 / 81,900 / 1,09,200.
    def interest(self, june, september, december, march, fy="2025-26", y=2025):
        r = compute({"financial_year": fy, "regime": "new",
                     "income": {"other_sources": {"other": 1_500_000}},
                     "taxes_paid": {"advance_tax": [
                         {"date": june, "amount": 16_380}, {"date": september, "amount": 32_760},
                         {"date": december, "amount": 32_760}, {"date": march, "amount": 27_300}]},
                     "due_date": f"{y + 1}-07-31", "filing_date": f"{y + 1}-07-28"},
                    today=date(y + 1, 7, 28))
        return r["new"]["interest_and_fees"]

    def test_payments_on_the_cutoff_days_bear_no_interest(self):
        # Against the 15th these were late: 16,300 x 3% + 32,700 x 3% +
        # 27,300 x 1% = 489 + 981 + 273 = 1,743.
        i = self.interest("2025-06-16", "2025-09-20", "2025-12-15", "2026-03-16")
        self.assertEqual((i["234C"], i["234B"], i["final_payable_or_refund"]), (0, 0, 0))
        self.assertTrue(any("16 Jun 2025, 20 Sep 2025, 15 Dec 2025, 16 Mar 2026" in a
                            for a in i["assumptions"]))

    def test_the_day_after_each_cutoff_is_late(self):
        on_time = ("2025-06-16", "2025-09-20", "2025-12-15", "2026-03-16")
        # June: nothing paid by 16 Jun, 16,300 x 3%. September: only 16,380
        # paid by 20 Sep against 49,140, 32,700 x 3%. December: 49,140 paid
        # against 81,900, 32,700 x 3%. March: 81,900 against 1,09,200, 273.
        for slot, late_day, expected in ((0, "2025-06-17", 489), (1, "2025-09-21", 981),
                                         (2, "2025-12-16", 981), (3, "2026-03-17", 273)):
            with self.subTest(late_day=late_day):
                days = list(on_time)
                days[slot] = late_day
                self.assertEqual(self.interest(*days)["234C"], expected)

    def test_presumptive_march_instalment_counts_16_march(self):
        # 44AD profit 20L, tax 2,08,000, one instalment. 15 Mar 2026 was a
        # Sunday: paid on the 16th it is on time, on the 17th 2,080 is due.
        for day, expected in (("2026-03-16", 0), ("2026-03-17", 2_080)):
            with self.subTest(day=day):
                r = compute({"financial_year": "2025-26", "regime": "new", "business_regime": "new",
                             "income": {"business_presumptive_income": 2_000_000,
                                        "presumptive_section": "44AD"},
                             "taxes_paid": {"advance_tax": [{"date": day, "amount": 208_000}]},
                             "due_date": "2026-08-31", "filing_date": "2026-07-28"},
                            today=date(2026, 7, 28))
                self.assertEqual(r["new"]["interest_and_fees"]["234C"], expected)

    def test_assumption_names_the_days_that_calculation_used(self):
        single = compute({"financial_year": "2025-26", "regime": "new", "business_regime": "new",
                          "income": {"business_presumptive_income": 2_000_000,
                                     "presumptive_section": "44AD"},
                          "due_date": "2026-08-31", "filing_date": "2026-07-28"},
                         today=date(2026, 7, 28))["new"]["interest_and_fees"]["assumptions"]
        self.assertTrue(any(a.startswith("Instalment payments are counted through 16 Mar 2026,")
                            for a in single), single)
        mixed = compute({"financial_year": "2025-26", "regime": "new", "business_regime": "new",
                         "income": {"salary": {"gross": 1_500_000},
                                    "business_presumptive_income": 800_000,
                                    "presumptive_section": "44AD"},
                         "due_date": "2026-08-31", "filing_date": "2026-07-28"},
                        today=date(2026, 7, 28))["new"]["interest_and_fees"]
        self.assertEqual(mixed["234C_method"], "ay2026_27_itr3_component")
        self.assertTrue(any("16 Jun 2025, 20 Sep 2025, 15 Dec 2025, 16 Mar 2026" in a
                            for a in mixed["assumptions"]), mixed["assumptions"])

    def test_safe_harbour_is_tested_on_the_return_forms_own_base(self):
        # Other income 15,00,020: tax 1,05,003, with cess 1,09,203.12, which
        # the form rounds to 1,09,203 for instalment interest. 36% of that is
        # 39,313 to the rupee. 39,260 + 52 by 20 Sep is one rupee short: 45%
        # is 49,141, short by 9,829, so 9,800 x 3% = 294. One rupee more
        # meets the line.
        def run(day, amount):
            return compute({"financial_year": "2025-26", "regime": "new",
                            "income": {"other_sources": {"other": 1_500_020}},
                            "taxes_paid": {"advance_tax": [
                                {"date": "2025-06-13", "amount": 39_260},
                                {"date": day, "amount": amount},
                                {"date": "2025-12-15", "amount": 69_888}]},
                            "due_date": "2026-07-31", "filing_date": "2026-07-28"},
                           today=date(2026, 7, 28))["new"]
        short = run("2025-09-20", 52)
        self.assertEqual((short["tax"]["net_tax_liability"], short["tax"]["total_tax_liability"],
                          short["tax"]["instalment_interest_base"]), (109_203, 109_200, 109_203))
        for day, amount, interest in (("2025-09-20", 52, 294), ("2025-09-20", 53, 0),
                                      ("2025-09-21", 53, 294), ("2025-09-20", 60, 0),
                                      ("2025-09-20", 40, 294)):
            result = run(day, amount)
            self.assertEqual(result["interest_and_fees"]["234C"], interest)
            self.assertNotIn("unverified", result["interest_and_fees"])

    def test_instalment_base_can_sit_a_rupee_under_the_liability(self):
        # Other income 23,99,590: tax 2,99,897.50. The liability rounds the
        # tax first: 2,99,898 + cess 11,996 = 3,11,894. The form's instalment
        # base rounds once: 2,99,897.50 x 1.04 = 3,11,893.40, so 3,11,893.
        # 36% of the base is 1,12,281 to the rupee, exactly what was paid on
        # 10 June, so June and September draw nothing. December: 75% is
        # 2,33,920, short by 1,21,639, so 1,21,600 x 3% = 3,648. March:
        # 3,11,893 - 1,12,281 = 1,99,612, so 1,99,600 x 1% = 1,996.
        result = compute({"financial_year": "2025-26", "regime": "new",
                          "income": {"other_sources": {"other": 2_399_590}},
                          "taxes_paid": {"advance_tax": [{"date": "2025-06-10", "amount": 112_281}]},
                          "due_date": "2026-07-31", "filing_date": "2026-07-28"},
                         today=date(2026, 7, 28))["new"]
        self.assertEqual((result["tax"]["net_tax_liability"], result["tax"]["instalment_interest_base"]),
                         (311_894, 311_893))
        self.assertEqual(result["interest_and_fees"]["234C"], 3_648 + 1_996)
        self.assertEqual(result["interest_and_fees"]["final_payable_or_refund"], 213_240)

    def test_rebate_and_surcharge_together_raise_the_forms_instalment_base(self):
        # Slab income 12,00,000: tax 60,000, rebated. Equity gain 50,00,000:
        # (50,00,000 - 1,25,000) x 12.5% = 6,09,375. Surcharge 10% = 60,938,
        # cess 4% of 6,70,313 = 26,813, liability 6,97,126. The form adds
        # surcharge before it takes off the rebate: 6,69,375 x (1 + 60,938 /
        # 6,09,375) - 60,000 = 6,76,313.05, with cess 7,03,366. With the whole
        # liability paid on 10 June, March is short by 6,240 on that base:
        # 6,200 x 1% = 62, which the department's utility also charges.
        result = compute({"financial_year": "2025-26", "regime": "new",
                          "income": {"other_sources": {"other": 1_200_000},
                                     "capital_gains": {"ltcg_112a": 5_000_000}},
                          "taxes_paid": {"advance_tax": [{"date": "2025-06-10", "amount": 697_126}]},
                          "due_date": "2026-07-31", "filing_date": "2026-07-28"},
                         today=date(2026, 7, 28))["new"]
        self.assertEqual((result["tax"]["net_tax_liability"], result["tax"]["instalment_interest_base"]),
                         (697_126, 703_366))
        self.assertEqual(result["interest_and_fees"]["234C"], 62)
        self.assertEqual(result["interest_and_fees"]["final_payable_or_refund"], 60)
        self.assertTrue(any("adds surcharge before taking off the rebate" in w for w in result["warnings"]))

    def test_relief_with_paise_is_carried_in_whole_rupees(self):
        # Salary 15,75,020: tax 1,05,003 + cess 4,200 = 1,09,203. Relief of
        # 1,001.50 is taken as 1,002, leaving 1,08,201. Less TDS 98,202 that
        # is 9,999, under the advance-tax floor: no interest, 10,000 payable.
        result = compute({"financial_year": "2025-26", "regime": "new", "relief_89": 1_001.50,
                          "income": {"salary": {"gross": 1_575_020}}, "taxes_paid": {"tds": 98_202},
                          "due_date": "2026-07-31", "filing_date": "2026-07-28"},
                         today=date(2026, 7, 28))["new"]
        self.assertEqual((result["tax"]["relief_89"], result["tax"]["net_tax_liability"]), (1_002, 108_201))
        self.assertEqual(result["interest_and_fees"]["total_interest_and_fee"], 0)
        self.assertEqual(result["interest_and_fees"]["final_payable_or_refund"], 10_000)

    def test_comparison_uses_whole_rupees_on_both_sides(self):
        # New: 16,25,180 - 75,000 = 15,50,180; tax 60,000 + 15% of 3,50,180 =
        # 1,12,527, cess 4,501, liability 1,17,028. Old: 16,25,180 - 5,75,100
        # - 50,000 = 10,00,080; tax 1,12,500 + 24 = 1,12,524, cess 4,501,
        # liability 1,17,025. Less TDS 1,15,003: 2,025 and 2,022, so 2,030
        # against 2,020 payable. The filer pays 10 less, not the 3 between
        # the liabilities, which both show as 1,17,030 to the nearest ten.
        result = compute({"financial_year": "2025-26", "taxes_paid": {"tds": 115_003},
                          "income": {"salary": {"gross": 1_625_180, "exempt_allowances": 575_100}},
                          "due_date": "2026-07-31", "filing_date": "2026-07-28"},
                         today=date(2026, 7, 28))
        comparison = result["comparison"]
        self.assertEqual((comparison["new_total"], comparison["old_total"]), (117_028, 117_025))
        self.assertEqual((comparison["recommended_regime"], comparison["savings"]), ("old", 10))
        self.assertEqual([result[rk]["interest_and_fees"]["final_payable_or_refund"]
                          for rk in ("new", "old")], [2_030, 2_020])
        self.assertIn("each rounded to ten rupees (s.288B)", comparison["note"])

    def test_savings_is_the_difference_in_what_is_settled(self):
        def compare(tds, **more):
            r = compute({"financial_year": "2025-26", "taxes_paid": {"tds": tds},
                         "income": {"salary": {"gross": 1_625_180, "exempt_allowances": 575_100}},
                         "due_date": "2026-07-31", "filing_date": "2026-07-28", **more},
                        today=date(2026, 7, 28))
            return ([r[rk]["interest_and_fees"]["final_payable_or_refund"] for rk in ("new", "old")],
                    r["comparison"]["recommended_regime"], r["comparison"]["savings"])
        # Liabilities 1,17,028 and 1,17,025 as above. Two refunds: less TDS
        # 1,20,001 they are 2,973 and 2,976 refundable, so 2,970 against 2,980.
        self.assertEqual(compare(120_001), ([-2_970, -2_980], "old", 10))
        # Whole tens on both sides: less TDS 1,15,008 they are 2,020 and 2,017
        # payable, so 2,020 against 2,020 and no saving.
        self.assertEqual(compare(115_008), ([2_020, 2_020], "new", 0))
        # Less TDS 1,17,026: 2 payable and 1 refundable both settle at nil.
        self.assertEqual(compare(117_026), ([0, 0], "new", 0))

    def test_savings_across_a_payable_and_a_refund(self):
        # New: 18,00,000 - 75,000 = 17,25,000; tax 20,000 + 40,000 + 60,000 +
        # 20% of 1,25,000 = 1,45,000, cess 5,800, liability 1,50,800. Old:
        # 18,00,000 - 50,000 - 1,50,000 - 25,000 = 15,75,000; tax 12,500 +
        # 1,00,000 + 30% of 5,75,000 = 2,85,000, cess 11,400, liability 2,96,400.
        # Less TDS 2,90,006: 1,39,206 refundable against 6,394 payable, so a
        # refund of 1,39,210 against 6,390 to pay: 1,45,600 apart.
        r = compute({"financial_year": "2025-26", "taxes_paid": {"tds": 290_006},
                     "income": {"salary": {"gross": 1_800_000}},
                     "deductions": {"80c": 150_000, "80d": 25_000},
                     "due_date": "2026-07-31", "filing_date": "2026-07-28"}, today=date(2026, 7, 28))
        self.assertEqual([r[rk]["interest_and_fees"]["final_payable_or_refund"] for rk in ("new", "old")],
                         [-139_210, 6_390])
        c = r["comparison"]
        self.assertEqual((c["new_total"], c["old_total"], c["recommended_regime"], c["savings"]),
                         (150_800, 296_400, "new", 145_600))
        self.assertNotIn("rounded to ten", c["note"])
        # One rupee less TDS, 2,90,005: 1,39,205 refundable against 6,395 payable
        # settle at 1,39,210 and 6,400. That is 1,45,610, ten more than the gap
        # between the liabilities.
        r = compute({"financial_year": "2025-26", "taxes_paid": {"tds": 290_005},
                     "income": {"salary": {"gross": 1_800_000}},
                     "deductions": {"80c": 150_000, "80d": 25_000},
                     "due_date": "2026-07-31", "filing_date": "2026-07-28"}, today=date(2026, 7, 28))
        self.assertEqual([r[rk]["interest_and_fees"]["final_payable_or_refund"] for rk in ("new", "old")],
                         [-139_210, 6_400])
        self.assertEqual(r["comparison"]["savings"], 145_610)

    def test_a_closed_regime_is_compared_without_calling_it_a_saving(self):
        # Filed a day late the old regime is closed. Liabilities 1,17,028 and
        # 1,17,025 less TDS 1,15,003 leave 2,025 and 2,022. Each adds the 5,000
        # late fee and one month's interest on 2,000, which is 20: 7,045 and
        # 7,042, so 7,050 against 7,040.
        r = compute({"financial_year": "2025-26", "taxes_paid": {"tds": 115_003},
                     "income": {"salary": {"gross": 1_625_180, "exempt_allowances": 575_100}},
                     "due_date": "2026-07-31", "filing_date": "2026-08-01"},
                    today=date(2026, 8, 1))
        self.assertEqual([r[rk]["interest_and_fees"]["final_payable_or_refund"] for rk in ("new", "old")],
                         [7_050, 7_040])
        c = r["comparison"]
        self.assertEqual((c["recommended_regime"], c["eligibility_locked"], c["savings"]), ("new", True, 10))
        self.assertIn("compared on the two amounts payable or refundable", c["note"])
        self.assertNotIn("saving", c["note"])

    def test_advance_tax_plans_compare_the_annual_totals(self):
        # A plan settles nothing, so the saving stays the gap between the totals.
        r = compute({"financial_year": "2026-27", "purpose": "advance_tax", "as_of_date": "2026-12-10",
                     "income": {"salary": {"gross": 1_625_180, "exempt_allowances": 575_100}}})
        c = r["comparison"]
        self.assertEqual(c["savings"], abs(c["new_total"] - c["old_total"]))
        self.assertNotIn("rounded to ten", c["note"])

    def test_regimes_level_after_rounding_keep_the_default(self):
        # The same return with TDS 1,15,000: 1,17,028 - 1,15,000 = 2,028 and
        # 1,17,025 - 1,15,000 = 2,025 both round to 2,030 payable. The three
        # rupees are not a saving, so the default regime stands.
        result = compute({"financial_year": "2025-26", "taxes_paid": {"tds": 115_000},
                          "income": {"salary": {"gross": 1_625_180, "exempt_allowances": 575_100}},
                          "due_date": "2026-07-31", "filing_date": "2026-07-28"},
                         today=date(2026, 7, 28))
        comparison = result["comparison"]
        self.assertEqual([result[rk]["interest_and_fees"]["final_payable_or_refund"]
                          for rk in ("new", "old")], [2_030, 2_030])
        self.assertEqual((comparison["new_total"], comparison["old_total"]), (117_028, 117_025))
        self.assertEqual((comparison["recommended_regime"], comparison["savings"]), ("new", 0))
        self.assertIn("settle to the same amount", comparison["note"])
        # Filed a day late the old regime is closed, and the note must not
        # call it cheaper while the two are level.
        late = compute({"financial_year": "2025-26", "taxes_paid": {"tds": 115_000},
                        "income": {"salary": {"gross": 1_625_180, "exempt_allowances": 575_100}},
                        "due_date": "2026-07-31", "filing_date": "2026-08-01"},
                       today=date(2026, 8, 1))["comparison"]
        self.assertEqual((late["recommended_regime"], late["savings"]), ("new", 0))
        self.assertNotIn("would be cheaper", late["note"])

    def test_a_reading_that_decides_by_a_few_rupees_is_still_marked(self):
        # Old: 12,75,000 - 7,07,450 - 50,000 = 5,17,550; tax 12,500 + 3,510
        # + 111A 4,004 = 20,014, cess 801, liability 20,815. New on the
        # department's test: 4,004 + 160 = 4,164. New on the section's
        # wording: relief leaves the 20,020 over the limit, cess 801, 20,821.
        result = compute({"financial_year": "2025-26", "taxes_paid": {"tds": 20_003},
                          "income": {"salary": {"gross": 1_275_000, "exempt_allowances": 707_450},
                                     "capital_gains": {"stcg_111a": 20_020}},
                          "due_date": "2026-07-31", "filing_date": "2026-07-28"},
                         today=date(2026, 7, 28))
        self.assertEqual(result["new"]["tax"]["net_tax_liability"], 4_164)
        self.assertEqual(result["old"]["tax"]["net_tax_liability"], 20_815)
        self.assertEqual(result["new"]["tax"]["rebate_limit_alternative"]["regime_total"], 20_821)
        self.assertTrue(result["comparison"]["rebate_reading_decides"])
        self.assertTrue(result["comparison"]["conditional"])

    def test_a_september_payment_also_lowers_later_interest(self):
        # Tax 2,08,000; 20,000 paid 20 Sep 2025, 1,88,000 paid 5 Aug 2026,
        # filed 30 Nov against a 31 Jul due date. 234C: 31,200 x 3% +
        # 73,600 x 3% + 1,36,000 x 3% + 1,88,000 x 1% = 936 + 2,208 + 4,080
        # + 1,880 = 9,104 (with the 15th, September was 93,600 x 3% and the
        # total 9,704). On 5 Aug the fee 5,000, August 234A 1,880 and 234B
        # Apr..Aug 9,400 join it: 25,384 is met first and stays unpaid as
        # tax. Sep..Nov add 3 x 253 to each of 234A and 234B.
        r = compute({"financial_year": "2025-26", "regime": "new",
                     "income": {"other_sources": {"other": 2_000_000}},
                     "taxes_paid": {"advance_tax": [{"date": "2025-09-20", "amount": 20_000}],
                                    "self_assessment": [{"date": "2026-08-05", "amount": 188_000}]},
                     "due_date": "2026-07-31", "filing_date": "2026-11-30"},
                    today=date(2026, 11, 30))["new"]["interest_and_fees"]
        self.assertEqual((r["234A"], r["234B"], r["234C"], r["234F"]), (2_639, 10_159, 9_104, 5_000))
        self.assertEqual(r["final_payable_or_refund"], 26_900)

    def test_tax_year_2026_27_keeps_the_fifteenth(self):
        # No utility exists for this year and none of its dates is a Sunday.
        i = self.interest("2026-06-15", "2026-09-15", "2026-12-15", "2027-03-15", "2026-27", 2026)
        self.assertEqual(i["234C"], 0)
        self.assertFalse(any("counted through" in a for a in i["assumptions"]))
        i = self.interest("2026-06-16", "2026-09-15", "2026-12-15", "2027-03-16", "2026-27", 2026)
        self.assertEqual(i["234C"], 489 + 273)

    def test_planning_targets_stay_on_the_statutory_dates(self):
        r = compute({"financial_year": "2025-26", "purpose": "advance_tax", "regime": "new",
                     "as_of_date": "2025-12-10", "income": {"other_sources": {"other": 1_500_000}}})
        self.assertEqual([s["due_date"] for s in r["new"]["advance_tax"]["schedule"]],
                         ["2025-06-15", "2025-09-15", "2025-12-15", "2026-03-15"])


class TestLegacyPresumptiveDetection(unittest.TestCase):
    """A FY 2025-26 file with presumptive income, no section and no other
    income keeps the single March instalment. The test reads named fields."""

    def test_named_income_fields_decide_it(self):
        from tax_years import (CAPITAL_GAIN_FIELDS, OTHER_SOURCE_FIELDS,
                               single_presumptive_instalment)
        from validate_income import SCHEMA
        # Amount fields only: a nested record added to the schema is not one.
        def amounts(head):
            return {k for k, kind in SCHEMA["income"][head].items() if kind == "num"}
        self.assertEqual(set(CAPITAL_GAIN_FIELDS), amounts("capital_gains"))
        self.assertEqual(set(OTHER_SOURCE_FIELDS), amounts("other_sources"))
        base = {"income": {"business_presumptive_income": 2_000_000}}
        self.assertTrue(single_presumptive_instalment(base))
        for head, fields in (("capital_gains", CAPITAL_GAIN_FIELDS),
                             ("other_sources", OTHER_SOURCE_FIELDS)):
            for field in fields:
                with self.subTest(field=field):
                    inp = {"income": {"business_presumptive_income": 2_000_000, head: {field: 1}}}
                    self.assertFalse(single_presumptive_instalment(inp))

    def test_a_record_beside_the_fields_is_not_income(self):
        from tax_years import single_presumptive_instalment
        inp = {"income": {"business_presumptive_income": 2_000_000,
                          "capital_gains": {"brought_forward": {"stcl": 50_000}},
                          "other_sources": {"accrual": [0, 0, 0, 0, 0]}}}
        self.assertTrue(single_presumptive_instalment(inp))


class TestStructure(unittest.TestCase):
    def test_comparison_present_and_consistent(self):
        r = compute({"income": {"salary": {"gross": 1_800_000}},
                     "deductions": {"80c": 150_000, "80d": 25_000}})
        c = r["comparison"]
        self.assertIn(c["recommended_regime"], ("new", "old"))
        self.assertEqual(c["savings"], abs(r["new"]["interest_and_fees"]["final_payable_or_refund"]
                                           - r["old"]["interest_and_fees"]["final_payable_or_refund"]))

    def test_total_income_rounded_to_10(self):
        r = compute({"income": {"other_sources": {"other": 512_344}}})
        self.assertEqual(r["new"]["total_income"] % 10, 0)


class TestSurchargeTiers(unittest.TestCase):
    """First Schedule Part III Para A: the 25%/37% tiers are tested on total
    income EXCLUDING dividend and s.111A/112/112A income; when only the
    inclusive figure crosses 2cr, clause (e) applies a flat 15%."""

    def test_flat_15_when_cg_pushes_past_2cr(self):
        # Slab 1.5cr (salary 1,50,75,000) + 112A 1cr. Exclusive income 1.5cr
        # <= 2cr -> clause (e): 15% on ALL tax, not 25% on the slab part.
        # Slab tax 40,80,000 + 112A tax 12,34,375 = 53,14,375; surcharge 15%
        # = 7,97,156.25; cess 4% -> 63,55,992.5 -> r10 = 63,55,990.
        r = compute({"regime": "new", "income": {
            "salary": {"gross": 15_075_000},
            "capital_gains": {"ltcg_112a": 10_000_000}}, "filing_date": "2026-07-20"})
        t = r["new"]["tax"]
        self.assertEqual(t["surcharge_rate"], 0.15)
        self.assertEqual(new_liab(r), 6_355_990)

    def test_25pct_when_exclusive_income_past_2cr(self):
        # Slab 2.5cr + 112A 1cr: exclusive 2.5cr > 2cr -> 25% on slab tax
        # (70,80,000 -> 17,70,000) but 15% on the 112A tax (12,34,375 ->
        # 1,85,156.25). Cess 4% -> 1,06,80,312.5 -> r10 = 1,06,80,310.
        r = compute({"regime": "new", "income": {
            "salary": {"gross": 25_075_000},
            "capital_gains": {"ltcg_112a": 10_000_000}}, "filing_date": "2026-07-20"})
        t = r["new"]["tax"]
        self.assertEqual(t["surcharge_rate"], 0.25)
        self.assertEqual(new_liab(r), 10_680_310)

    def test_marginal_relief_at_2cr_exclusive(self):
        # Pure salary, slab 2,00,10,000: 25% tier by 10,000. Benchmark at the
        # threshold: slab_tax(2cr) = 55,80,000 at the flat 15% below-rate ->
        # 64,17,000, plus the 10,000 excess. Actual 55,83,000 * 1.25 =
        # 69,78,750 -> relief 5,51,750; capped total 64,27,000; cess ->
        # 66,84,080.
        r = compute({"regime": "new", "income": {"salary": {"gross": 20_085_000}},
                     "filing_date": "2026-07-20"})
        t = r["new"]["tax"]
        self.assertEqual(t["surcharge_marginal_relief"], 551_750)
        self.assertEqual(new_liab(r), 6_684_080)


class TestSetoffAndAbsorption(unittest.TestCase):
    def test_basic_exemption_prefers_112a_when_rebate_in_play(self):
        # Old regime: FD 2L (slab), 111A 50k, 112A 1.75L. TI 4.25L <= 5L.
        # Absorbing the rebate-INELIGIBLE 112A taxable (50k) with the unused
        # 50k basic exemption leaves 10,000 of 111A tax, wiped by the 12,500
        # rebate -> 0. (111A-first would leave 6,250 of 112A tax standing.)
        r = compute({"regime": "old", "income": {
            "other_sources": {"fd_interest": 200_000},
            "capital_gains": {"stcg_111a": 50_000, "ltcg_112a": 175_000}},
            "filing_date": "2026-07-20"})
        self.assertEqual(old_liab(r), 0)

    def test_basic_exemption_prefers_111a_when_rebate_capacity_short(self):
        # Old regime: 111A 3L + 112A 2L, nothing else. TI 5L. Absorbing 111A
        # first (2.5L) leaves 111A tax 10,000 (rebate-covered) + 112A taxable
        # 75k -> 9,375 tax -> 9,750 with cess. 112A-first would cost 12,500 +
        # cess. The engine must pick the cheaper order per composition.
        r = compute({"regime": "old", "income": {
            "capital_gains": {"stcg_111a": 300_000, "ltcg_112a": 200_000}},
            "filing_date": "2026-07-20"})
        self.assertEqual(old_liab(r), 9_750)

    def test_hp_loss_sets_off_against_gross_112a_gain(self):
        # s.71 works at the income stage: HP loss 1L sets off against the FULL
        # 2L 112A gain (not the post-exemption 75k), so TI = 1,00,000, the
        # 1.25L exemption then covers the net gain, tax 0, and NO carry-forward
        # remains.
        r = compute({"regime": "old", "income": {
            "house_property": [{"type": "let_out", "rent_received": 0,
                                "interest_paid": 100_000}],
            "capital_gains": {"ltcg_112a": 200_000}}, "filing_date": "2026-07-20"})
        c = r["old"]
        self.assertEqual(c["total_income"], 100_000)
        self.assertEqual(old_liab(r), 0)
        self.assertFalse(any("could not be set off" in w for w in c["warnings"]))


class TestCoverageAdditions(unittest.TestCase):
    def test_retirement_exemption_survives_new_regime(self):
        # Gross 20L incl. 5L exempt leave encashment (s.10(10AA)): slab
        # 20L - 5L - 75k = 14.25L -> tax 93,750 -> 97,500 with cess.
        r = compute({"regime": "new", "income": {
            "salary": {"gross": 2_000_000, "exempt_retirement": 500_000}},
            "filing_date": "2026-07-20"})
        self.assertEqual(new_liab(r), 97_500)

    def test_winnings_stay_out_of_the_fy2025_26_rebate_limit(self):
        # Income without the winnings is 12L: slab tax 60k is rebated in
        # full and only the winnings tax stays; 30,000 * 1.04 = 31,200.
        # With the winnings counted there is no relief: 90,000 * 1.04 = 93,600.
        r = compute({"regime": "new", "income": {
            "salary": {"gross": 1_275_000},
            "other_sources": {"winnings": 100_000}}, "filing_date": "2026-07-20"})
        t = r["new"]["tax"]
        self.assertEqual(t["rebate_87a"], 60_000)
        self.assertEqual(new_liab(r), 31_200)
        self.assertEqual(t["rebate_limit_alternative"]["total_tax_liability"], 93_600)

    def test_family_pension_57iia_deduction(self):
        # 90k family pension: 1/3 = 30k, capped 25k new / 15k old ->
        # TI 65,000 / 75,000 (both under the exemption, tax 0).
        r = compute({"income": {"other_sources": {"family_pension": 90_000}},
                     "filing_date": "2026-07-20"})
        self.assertEqual(r["new"]["total_income"], 65_000)
        self.assertEqual(r["old"]["total_income"], 75_000)

    def test_relief_89_nets_after_cess(self):
        # Liability 1,92,400 (salary 20L new regime) minus 30k s.89 relief.
        r = compute({"regime": "new", "income": {"salary": {"gross": 2_000_000}},
                     "relief_89": 30_000, "filing_date": "2026-07-20"})
        self.assertEqual(new_liab(r), 162_400)

    def test_relief_89_cannot_go_negative(self):
        r = compute({"regime": "new", "income": {"salary": {"gross": 2_000_000}},
                     "relief_89": 10_000_000, "filing_date": "2026-07-20"})
        self.assertEqual(new_liab(r), 0)

    def test_24b_and_112_warnings_present(self):
        r = compute({"regime": "old", "income": {
            "salary": {"gross": 2_000_000},
            "house_property": [{"type": "self_occupied", "interest_paid": 150_000}],
            "capital_gains": {"ltcg_other": 500_000}}, "filing_date": "2026-07-20"})
        w = r["old"]["warnings"]
        self.assertTrue(any("s.24(b)" in x and "30,000" in x for x in w))
        self.assertTrue(any("indexed gain" in x.lower() for x in w))


class TestIncomeYearsAndAdvanceTax(unittest.TestCase):
    def estimate(self, fy="2026-27", as_of="2026-12-10", **fields):
        inp = {"financial_year": fy, "purpose": "advance_tax", "as_of_date": as_of,
               "regime": "new", "income": {"other_sources": {"other": 2_000_000}},
               "expected_tax_credits": {"tds": 8_000}}
        inp.update(fields)
        return compute(inp)

    def test_december_target_nets_expected_credits_and_paid_challans(self):
        # 20L income: tax 2L + 4% = 208,000. Annual TDS 8,000 leaves
        # 200,000; December 75% = 150,000, less 90,000 paid = 60,000.
        r = self.estimate(taxes_paid={"tds": 4_000, "advance_tax": [
            {"date": "2026-06-15", "amount": 30_000},
            {"date": "2026-09-15", "amount": 60_000}]})
        p = r["new"]["advance_tax"]
        self.assertEqual(p["annual_tax_liability"], 208_000)
        self.assertEqual(p["net_advance_tax_liability"], 200_000)
        self.assertEqual([s["cumulative_required"] for s in p["schedule"]],
                         [30_000, 90_000, 150_000, 200_000])
        self.assertEqual(p["next_payment"], {"due_date": "2026-12-15", "amount": 60_000,
                                              "kind": "instalment"})
        self.assertEqual(p["annual_remaining"], 110_000)
        self.assertNotIn("interest_and_fees", r["new"])

    def test_same_rates_for_both_years_without_global_state_leak(self):
        for fy, as_of in (("2025-26", "2025-12-10"), ("2026-27", "2026-12-10"),
                          ("2025-26", "2025-12-10")):
            r = self.estimate(fy, as_of)
            self.assertEqual(r["fy"], fy)
            self.assertEqual(new_liab(r), 208_000)
            self.assertEqual(r["new"]["advance_tax"]["next_payment"]["due_date"],
                             as_of[:4] + "-12-15")

    def test_shared_rate_goldens_in_each_year(self):
        # Independent expected values also used by the original golden suite.
        # Income descriptions retain raw values; no engine result is the oracle.
        cases = [
            ({"income": {"salary": {"gross": 1_275_000}}}, "new", 0),
            ({"income": {"salary": {"gross": 2_500_000}}}, "new", 319_800),
            ({"income": {"other_sources": {"other": 1_210_000}}}, "new", 10_400),
            ({"income": {"salary": {"gross": 6_000_000}}}, "new", 1_552_980),
            ({"income": {"capital_gains": {"ltcg_112a": 5_000_010}}}, "new", 581_760),
            ({"income": {"capital_gains": {"vda": 300_000}}}, "new", 93_600),
            ({"income": {"salary": {"gross": 1_000_000}}, "deductions": {"80c": 150_000}}, "old", 75_400),
            ({"age_category": "senior", "income": {"other_sources": {"fd_interest": 600_000}}}, "old", 20_800),
            ({"income": {"salary": {"gross": 2_000_000}}, "relief_89": 30_000}, "new", 162_400),
            ({"income": {"salary": {"gross": 2_000_000},
                         "house_property": [{"type": "self_occupied", "interest_paid": 250_000}]}}, "old", 351_000),
        ]
        for fy, day in (("2025-26", "2026-07-20"), ("2026-27", "2027-07-20")):
            for fields, regime, expected in cases:
                with self.subTest(fy=fy, fields=fields, regime=regime):
                    r = compute(dict(fields, financial_year=fy, filing_date=day, regime=regime))
                    self.assertEqual(r[regime]["tax"]["total_tax_liability"], expected)

    def test_march_final_instalment(self):
        p = self.estimate(as_of="2027-03-15")["new"]["advance_tax"]
        self.assertEqual(p["next_payment"], {"due_date": "2027-03-15", "amount": 200_000,
                                              "kind": "instalment"})

    def test_after_march_instalment_is_year_end_top_up(self):
        p = self.estimate(as_of="2027-03-16")["new"]["advance_tax"]
        self.assertEqual(p["next_payment"], {"due_date": "2027-03-31", "amount": 200_000,
                                              "kind": "year_end_top_up"})

    def test_paid_on_deadline_counts(self):
        p = self.estimate(as_of="2026-12-15", taxes_paid={"advance_tax": [
            {"date": "2026-12-15", "amount": 150_000}]})["new"]["advance_tax"]
        self.assertEqual(p["schedule"][2]["shortfall_at_deadline"], 0)
        self.assertEqual(p["next_payment"]["amount"], 50_000)
        self.assertEqual(p["next_payment"]["due_date"], "2027-03-15")

    def test_late_paid_amount_counts_for_next_payment_but_not_past_deadline(self):
        p = self.estimate(taxes_paid={"advance_tax": [
            {"date": "2026-10-01", "amount": 100_000}]})["new"]["advance_tax"]
        self.assertEqual(p["schedule"][1]["paid_by_deadline"], 0)
        self.assertEqual(p["schedule"][1]["shortfall_at_deadline"], 90_000)
        self.assertEqual(p["schedule"][1]["outstanding_now"], 0)
        self.assertEqual(p["next_payment"]["amount"], 50_000)

    def test_presumptive_with_interest_uses_single_march_instalment(self):
        for fy, as_of, march in (("2025-26", "2025-12-10", "2026-03-15"),
                                ("2026-27", "2026-12-10", "2027-03-15")):
            r = self.estimate(fy, as_of, expected_tax_credits={}, income={
                "business_presumptive_income": 2_000_000, "presumptive_section": "44ADA",
                "other_sources": {"fd_interest": 100_000}})
            p = r["new"]["advance_tax"]
            # 21L: tax 225,000 * 1.04 = 234,000, entirely due in March.
            self.assertEqual(p["annual_tax_liability"], 234_000)
            self.assertEqual(len(p["schedule"]), 1)
            self.assertEqual(p["next_payment"]["due_date"], march)
            self.assertEqual(p["next_payment"]["amount"], 234_000)

    def test_senior_without_business_exempt(self):
        for age in ("senior", "super_senior"):
            p = self.estimate(age_category=age)["new"]["advance_tax"]
            self.assertTrue(p["senior_exempt"])
            self.assertEqual(p["schedule"], [])
            self.assertIsNone(p["next_payment"])

    def test_senior_with_presumptive_business_not_exempt(self):
        p = self.estimate(age_category="senior", income={
            "business_presumptive_income": 2_000_000, "presumptive_section": "44AD"})["new"]["advance_tax"]
        self.assertFalse(p["senior_exempt"])
        self.assertEqual(len(p["schedule"]), 1)

    def test_ten_thousand_threshold(self):
        for credit, required in ((198_010, False), (198_000, True)):
            p = self.estimate(expected_tax_credits={"tds": credit})["new"]["advance_tax"]
            self.assertEqual(p["advance_tax_required"], required)

    def test_full_withholding_and_overpayments_never_suggest_negative_payment(self):
        p = self.estimate(expected_tax_credits={"tds": 300_000})["new"]["advance_tax"]
        self.assertFalse(p["advance_tax_required"])
        p = self.estimate(taxes_paid={"advance_tax": [
            {"date": "2026-10-01", "amount": 300_000}]})["new"]["advance_tax"]
        self.assertIsNone(p["next_payment"])
        self.assertEqual(p["annual_remaining"], 0)

    def test_new_act_labels_and_legacy_output_keys(self):
        r = self.estimate(income={"capital_gains": {"stcg_111a": 500_000,
                              "ltcg_112a": 500_000, "vda": 10_000},
                              "other_sources": {"winnings": 10_000}})
        self.assertIsNone(r["ay"])
        self.assertEqual(r["tax_year"], "2026-27")
        self.assertEqual(r["sections"]["round_tax"], "516")
        sections = [s["section"] for s in r["new"]["tax"]["special"]]
        self.assertEqual(sections, ["s.196 STCG (equity)", "s.198 LTCG (equity)",
                                   "s.194(1), Table 4 VDA/crypto", "s.194(1), Tables 1/5 winnings"])
        self.assertIn("rebate_87a", r["new"]["tax"])

    def test_new_act_warning_translation_preserves_rupee_amounts(self):
        r = self.estimate(relief_89=89, income={"capital_gains": {"ltcg_other": 500_000}})
        warnings = r["new"]["warnings"]
        self.assertTrue(any("s.157 of 89 applied" in w for w in warnings), warnings)
        self.assertTrue(any("s.197" in w for w in warnings), warnings)
        self.assertEqual(r["new"]["tax"]["special"][0]["section"], "s.197 LTCG (other)")

    def test_special_income_marginal_relief_is_limited_to_slab_tax(self):
        # TI 12.5L: 6L slab tax 10k + 6.5L STCG tax 130k. Excess 50k;
        # nominal relief 90k is capped at slab tax 10k: 130k * 1.04 = 135,200.
        # FY 2025-26 tests the 6L alone, so the same 10k is a full rebate.
        for fy, day, rebate, relief in (("2025-26", "2026-07-20", 10_000, 0),
                                        ("2026-27", "2027-07-20", 0, 10_000)):
            r = compute({"financial_year": fy, "regime": "new", "filing_date": day,
                         "income": {"other_sources": {"other": 600_000},
                                    "capital_gains": {"stcg_111a": 650_000}}})
            self.assertEqual(r["new"]["tax"]["rebate_87a"], rebate)
            self.assertEqual(r["new"]["tax"]["marginal_relief_87a"], relief)
            self.assertEqual(new_liab(r), 135_200)
            self.assertNotIn("rebate_limit_alternative", r["new"]["tax"])

    def test_exempt_equity_gain_still_counts_for_rebate_threshold(self):
        # 12L slab + 1.25L exempt CG: TI 13.25L exceeds 12L; slab tax
        # 60k has no marginal relief against 1.25L excess: 62,400 with cess.
        r = self.estimate(income={"other_sources": {"other": 1_200_000},
                                 "capital_gains": {"ltcg_112a": 125_000}})
        self.assertEqual(new_liab(r), 62_400)

    def test_professional_tax_is_actual_paid_not_an_invented_cap(self):
        # 10L salary - 50k standard - 6k paid = 944k. Tax 12,500 +
        # (944k - 500k)*20% = 101,300, with cess = 105,350 rounded.
        for fy, day in (("2025-26", "2026-07-20"), ("2026-27", "2027-07-20")):
            r = compute({"financial_year": fy, "regime": "old", "filing_date": day,
                         "income": {"salary": {"gross": 1_000_000, "professional_tax": 6_000}}})
            self.assertEqual(old_liab(r), 105_350)

    def test_new_year_return_dates_and_interest(self):
        # 208k tax, no prepayments: late filing Aug5 gives 423=2080,
        # 424=5*2080=10400, 425=208000*(.15*3+.45*3+.75*3+1)*1%
        # =10504 and fee=5000.
        r = compute({"financial_year": "2026-27", "regime": "new",
                     "income": {"other_sources": {"other": 2_000_000}},
                     "filing_date": "2027-08-05"})
        i = r["new"]["interest_and_fees"]
        self.assertEqual([i[k] for k in ("234A", "234B", "234C", "234F")],
                         [2_080, 10_400, 10_504, 5_000])

    def test_mixed_presumptive_return_interest_uses_march_only(self):
        r = compute({"financial_year": "2026-27", "regime": "new",
                     "income": {"business_presumptive_income": 2_000_000, "presumptive_section": "44ADA",
                                "other_sources": {"fd_interest": 100_000}},
                     "filing_date": "2027-08-20"})
        i = r["new"]["interest_and_fees"]
        self.assertEqual(i["234A"], 0)
        self.assertEqual(i["234F"], 0)
        self.assertEqual(i["234C"], 2_340)

    def test_legacy_omission_keeps_year_and_warns(self):
        r = compute({"income": {}, "filing_date": "2026-07-20"})
        self.assertEqual(r["fy"], "2025-26")
        self.assertEqual(r["ay"], "2026-27")
        self.assertTrue(any("financial_year omitted" in w for w in r["new"]["warnings"]))

    def test_unsupported_year_and_invalid_context_fail_closed(self):
        cases = [{"financial_year": "2024-25"}, {"financial_year": []},
                 {"purpose": "estimate"}, {"purpose": "advance_tax", "as_of_date": "2025-12-10"},
                 {"financial_year": "2026-27", "filing_date": "2026-12-10"}]
        for inp in cases:
            with self.subTest(inp=inp), self.assertRaises(ValueError):
                compute(inp)

    def test_last_instalment_is_not_pushed_to_the_year_end(self):
        # Liability 1,09,203 (tax 1,05,003 + cess 4,200). With 1,09,196 paid,
        # 7 remains: it rounds to 10 and is due with the March instalment,
        # not as a 31 March top-up.
        result = compute({"financial_year": "2026-27", "purpose": "advance_tax", "regime": "new",
                          "as_of_date": "2027-03-01",
                          "income": {"other_sources": {"other": 1_500_020}},
                          "taxes_paid": {"advance_tax": [{"date": "2026-06-10", "amount": 109_196}]}})
        plan = result["new"]["advance_tax"]
        self.assertEqual(plan["annual_tax_liability"], 109_203)
        self.assertEqual(plan["annual_remaining"], 10)
        self.assertEqual(plan["next_payment"],
                         {"due_date": "2027-03-15", "amount": 10, "kind": "instalment"})

    def test_planning_refuses_future_challans_and_self_assessment(self):
        for field, payment in (("advance_tax", {"date": "2027-03-15", "amount": 50_000}),
                               ("self_assessment", {"date": "2026-12-01", "amount": 50_000})):
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.estimate(taxes_paid={field: [payment]})


class TestReviewRegressions(unittest.TestCase):
    def test_lost_rebate_also_increases_surcharge(self):
        # Slab tax 60,000 + VDA tax 18,000,000; 25% surcharge and 4% cess:
        # 18,060,000 * 1.25 * 1.04 = 23,478,000. FY 2025-26 rebates the slab
        # tax, leaving 18,000,000 * 1.25 * 1.04 = 23,400,000.
        for fy, filing, rebate, expected in (("2025-26", "2026-07-20", 60_000, 23_400_000),
                                             ("2026-27", "2027-07-20", 0, 23_478_000)):
            r = compute({"financial_year": fy, "filing_date": filing, "regime": "new",
                         "income": {"salary": {"gross": 1_275_000},
                                    "capital_gains": {"vda": 60_000_000}}})
            self.assertEqual(new_liab(r), expected)
            self.assertEqual(r["new"]["tax"]["rebate_87a"], rebate)
            self.assertEqual(r["new"]["tax"]["rebate_limit_alternative"]["total_tax_liability"],
                             23_478_000 + 23_400_000 - expected)

    def test_year_end_top_up_rounds_remaining_balance_once(self):
        r = compute({"financial_year": "2026-27", "purpose": "advance_tax", "regime": "old",
                     "as_of_date": "2027-03-31", "expected_tax_credits": {"tds": 759_336},
                     "income": {"other_sources": {"other": 3_648_831}},
                     "taxes_paid": {"advance_tax": [{"date": "2027-03-16", "amount": 52_206}]}})
        # TI 36,48,830 gives tax 9,43,430; less 7,59,336 and 52,206 = 1,31,888.
        plan = r["old"]["advance_tax"]
        self.assertEqual(plan["annual_remaining"], 131_890)
        self.assertEqual(plan["next_payment"]["amount"], 131_890)

    def test_partial_special_rate_relief_and_old_rebate(self):
        # Slab income 11L (tax 50,000) plus a 1,00,010 gain: total income is 10
        # over the limit and marginal relief removes the whole slab tax. FY
        # 2025-26 tests the 11L alone, so the same 50,000 is a full rebate.
        for fy, filing, rebate, relief in (("2025-26", "2026-07-20", 50_000, 0),
                                           ("2026-27", "2027-07-20", 0, 50_000)):
            r = compute({"financial_year": fy, "filing_date": filing,
                         "income": {"other_sources": {"other": 1_100_000},
                                    "capital_gains": {"stcg_111a": 100_010}}})
            self.assertEqual(new_liab(r), 20_800)
            self.assertEqual(r["new"]["tax"]["rebate_87a"], rebate)
            self.assertEqual(r["new"]["tax"]["marginal_relief_87a"], relief)
            r = compute({"financial_year": fy, "filing_date": filing,
                         "income": {"other_sources": {"other": 300_000},
                                    "capital_gains": {"stcg_111a": 150_000}}})
            self.assertEqual(old_liab(r), 20_800)
            self.assertEqual(r["old"]["tax"]["rebate_87a"], 12_500)
            warning = " ".join(r["old"]["warnings"])
            self.assertIn("s.156 rebate applied against s.196/s.197" if fy == "2026-27"
                          else "CBDT Circular 13/2025", warning)

    def test_special_income_above_slab_rebate_threshold(self):
        # Slab income 12.1L: slab tax 61,500.
        # TY 2026-27 tests total income. 14.1L leaves no relief: (61,500 +
        # 9,375) * 1.04 = 73,710. 12.6L: tax 71,500 less the 60,000 excess
        # gives relief 11,500, so 60,000 * 1.04 = 62,400.
        # FY 2025-26 tests the 12.1L alone: relief 61,500 - 10,000 = 51,500,
        # so (10,000 + 9,375) * 1.04 = 20,150 and (10,000 + 10,000) * 1.04 = 20,800.
        for fy, filing, cases in (
                ("2025-26", "2026-07-20", (({"ltcg_112a": 200_000}, 20_150, 51_500),
                                           ({"stcg_111a": 50_000}, 20_800, 51_500))),
                ("2026-27", "2027-07-20", (({"ltcg_112a": 200_000}, 73_710, 0),
                                           ({"stcg_111a": 50_000}, 62_400, 11_500)))):
            for gains, expected, relief in cases:
                r = compute({"financial_year": fy, "filing_date": filing, "income": {
                    "salary": {"gross": 1_285_000}, "capital_gains": gains}})
                self.assertEqual(new_liab(r), expected)
                self.assertEqual(r["new"]["tax"]["rebate_87a"], 0)
                self.assertEqual(r["new"]["tax"]["marginal_relief_87a"], relief)

    def test_presumptive_label_requires_positive_income(self):
        from validate_income import check
        for fy, year in (("2025-26", 2025), ("2026-27", 2026)):
            for purpose in ("return", "advance_tax"):
                for label in ("44AD", "44ADA"):
                    for business in (None, 0):
                        income = {"salary": {"gross": 3_000_000}, "presumptive_section": label}
                        if business is not None:
                            income["business_presumptive_income"] = business
                        inp = {"financial_year": fy, "purpose": purpose, "income": income}
                        inp.update({"filing_date": f"{year + 1}-07-20"} if purpose == "return"
                                   else {"as_of_date": f"{year}-12-10"})
                        self.assertTrue(any("positive business_presumptive_income" in e for e in check(inp)[0]))
                        with self.assertRaisesRegex(ValueError, "positive business_presumptive_income"):
                            compute(inp)

    def test_legacy_presumptive_only_retains_march_interest(self):
        for fy in (None, "2025-26"):
            inp = {"filing_date": "2026-07-28", "income": {"business_presumptive_income": 1_500_000},
                   "taxes_paid": {"advance_tax": [{"date": "2026-03-10", "amount": 120_000}]}}
            if fy:
                inp["financial_year"] = fy
            r = compute(inp)
            self.assertEqual(r["new"]["interest_and_fees"]["234C"], 0)
            self.assertEqual(r["old"]["interest_and_fees"]["234C"], 1_530)
            self.assertTrue(any("Legacy" in w for w in r["new"]["warnings"]))

    def test_plan_unpaid_excess_and_single_regime_rendering(self):
        from tax_engine import render_table
        inp = {"financial_year": "2026-27", "purpose": "advance_tax", "regime": "new",
               "as_of_date": "2026-12-10", "income": {"other_sources": {"other": 2_000_000}},
               "expected_tax_credits": {"tds": 200_000},
               "taxes_paid": {"advance_tax": [{"date": "2026-10-01", "amount": 3_000}]}}
        r = compute(inp)
        self.assertEqual(r["new"]["advance_tax"]["annual_remaining"], 5_000)
        self.assertIsNone(r["new"]["advance_tax"]["next_payment"])
        self.assertIn("self-assessment", render_table(r))
        self.assertNotIn("Choose ONE", render_table(r))
        inp["expected_tax_credits"]["tds"] = 0
        inp["taxes_paid"]["advance_tax"][0]["amount"] = 250_000
        r = compute(inp)
        self.assertEqual(r["new"]["advance_tax"]["excess_advance_tax"], 42_000)
        self.assertIn("fully covered", render_table(r))

    def test_super_senior_new_year_old_regime(self):
        r = compute({"financial_year": "2026-27", "filing_date": "2027-07-20",
                     "age_category": "super_senior", "income": {"other_sources": {"fd_interest": 1_000_000}}})
        self.assertEqual(old_liab(r), 93_600)
        self.assertEqual(r["old"]["tax"]["slab_tax"], 90_000)  # (10L - 50k deposit deduction - 5L exemption) * 20%
        self.assertTrue(any("s.403(3)" in s for s in r["old"]["interest_and_fees"]["assumptions"]))

    def test_business_august_due_date_both_years(self):
        for fy, year in (("2025-26", 2026), ("2026-27", 2027)):
            inp = {"financial_year": fy, "income": {"business_presumptive_income": 2_000_000,
                                                     "presumptive_section": "44AD"}}
            for day, late in (("08-15", False), ("09-05", True)):
                r = compute(dict(inp, filing_date=f"{year}-{day}"))["new"]["interest_and_fees"]
                self.assertEqual(r["234F"], 5_000 if late else 0)
                self.assertEqual(r["234A"], 2_080 if late else 0)

    def test_missing_filing_date_agrees_with_validator(self):
        from validate_income import check
        for fy, year in (("2025-26", 2025), ("2026-27", 2026)):
            inp = {"financial_year": fy}
            for today, allowed in ((date(year, 10, 4), False), (date(year + 1, 3, 31), False),
                                   (date(year + 1, 4, 1), True), (date(year + 1, 12, 31), True),
                                   (date(year + 2, 1, 1), False)):
                errors, _ = check(inp, today=today)
                self.assertEqual(not errors, allowed)
                if allowed:
                    compute(inp, today=today)
                else:
                    self.assertIn(f"filing_date not provided; defaulted to today ({today})", errors[0])
                    with self.assertRaisesRegex(ValueError, "defaulted to today"):
                        compute(inp, today=today)

    def test_belated_cutoff_both_years(self):
        for fy, year in (("2025-26", 2026), ("2026-27", 2027)):
            compute({"financial_year": fy, "filing_date": f"{year}-12-31"})
            with self.assertRaisesRegex(ValueError, "window has closed"):
                compute({"financial_year": fy, "filing_date": f"{year + 1}-01-01"})

    def test_explicit_presumptive_gate(self):
        inp = {"financial_year": "2026-27", "purpose": "advance_tax", "as_of_date": "2026-12-10",
               "income": {"business_presumptive_income": 2_000_000}}
        self.assertEqual(len(compute(inp)["new"]["advance_tax"]["schedule"]), 4)
        for section in ("44AD", "44ADA"):
            inp["income"]["presumptive_section"] = section
            self.assertEqual(len(compute(inp)["new"]["advance_tax"]["schedule"]), 1)
        inp["income"]["presumptive_section"] = "44AE"
        with self.assertRaisesRegex(ValueError, "44AE is unsupported"):
            compute(inp)

    def test_new_year_warning_labels_are_explicit(self):
        import re
        inp = {"financial_year": "2026-27", "filing_date": "2027-09-01",
               "income": {"salary": {"gross": 2_000_000, "professional_tax": 6_000, "basic_plus_da": 100_000},
                          "house_property": [{"type": "self_occupied", "interest_paid": 300_000},
                                             {"type": "let_out", "rent_received": 1_000, "municipal_taxes": 2_000}],
                          "capital_gains": {"ltcg_other": 100_000}, "other_sources": {"family_pension": 90_000}},
               "deductions": {"80c": 200_000, "80ccd_2": 90_000, "80tta_ttb": 10_000, "80g": 5_000},
               "relief_89": 89}
        r = compute(inp)
        warnings = " ".join(w for rk in ("old", "new") for w in r[rk]["warnings"])
        self.assertIn("s.197(3)", warnings)
        self.assertIn("s.22(2)", warnings)
        self.assertIn("s.157 of 89", warnings)
        self.assertIn("deposit interest, donations", warnings)
        from tax_engine import render_table
        from validate_income import check
        def strings(value):
            if isinstance(value, str):
                yield value
            elif isinstance(value, dict):
                for child in value.values():
                    yield from strings(child)
            elif isinstance(value, (list, tuple)):
                for child in value:
                    yield from strings(child)
        forbidden = re.compile(r"\b(?:87A|80C(?:CD(?:\(\d\))?)?|80D|80G|80TTA|80TTB|111A|112A|115BAC|115BBH|234[A-F]|288[AB])\b|s\.(?:112|24|57|139)\b|16\(iii\)|\d+_[A-Za-z]")
        cases = [inp,
                 {"financial_year": "2026-27", "filing_date": "2027-07-20",
                  "income": {"other_sources": {"other": 300_000}, "capital_gains": {"stcg_111a": 150_000}}},
                 {"financial_year": "2026-27", "filing_date": "2027-07-20", "age_category": "super_senior",
                  "income": {"other_sources": {"fd_interest": 1_000_000}}},
                 {"financial_year": "2026-27", "purpose": "advance_tax", "as_of_date": "2026-12-10",
                  "income": {"capital_gains": {"vda": 100_000, "ltcg_112a": 200_000},
                             "other_sources": {"winnings": 100_000}}}]
        for case in cases:
            result = compute(case)
            for value in list(strings(result)) + [render_table(result)] + list(strings(check(case))):
                self.assertIsNone(forbidden.search(value), value)
        for injected in ("Instalment interest (s.234C)", "80_TTB"):
            self.assertIsNotNone(forbidden.search(injected))
        self.assertIn("s.21(3)", warnings)

    def test_gain_warning_and_legacy_fixture(self):
        import json
        from pathlib import Path
        for fy, filing, section, expected in (("2025-26", "2026-07-20", "s.87A", 0),
                                              ("2026-27", "2027-07-20", "s.156", 62_400)):
            r = compute({"financial_year": fy, "filing_date": filing, "income": {
                "salary": {"gross": 1_275_000}, "capital_gains": {"ltcg_112a": 100_000}}})
            self.assertEqual(new_liab(r), expected)
            self.assertTrue(any(section in w and "special-rate income" in w for w in r["new"]["warnings"]))
        inp = json.loads((Path(__file__).parent.parent / "assets/example-income.json").read_text())
        inp.pop("financial_year")
        r = compute(inp)
        self.assertEqual(r["new"]["interest_and_fees"]["final_payable_or_refund"], 720)
        self.assertTrue(any("financial_year omitted" in w for w in r["new"]["warnings"]))

    def test_fuzz_oracle_detects_coherent_wrong_plan(self):
        import copy
        from fuzz_engine import advance_plan_errors
        inp = {"financial_year": "2026-27", "purpose": "advance_tax", "as_of_date": "2026-12-10",
               "income": {"other_sources": {"other": 2_000_000}}, "expected_tax_credits": {"tds": 8_000},
               "taxes_paid": {"advance_tax": [{"date": "2026-10-01", "amount": 100_000}]}}
        plan = compute(inp)["new"]["advance_tax"]
        self.assertEqual(advance_plan_errors(inp, 208_000, plan), [])
        for key in ("expected_tds_tcs", "net_advance_tax_liability", "advance_tax_paid",
                    "annual_remaining", "schedule", "next_payment", "senior_exempt"):
            wrong = copy.deepcopy(plan)
            wrong[key] = None
            self.assertIn(key, advance_plan_errors(inp, 208_000, wrong))


if __name__ == "__main__":
    unittest.main()
