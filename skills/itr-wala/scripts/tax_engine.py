#!/usr/bin/env python3
"""Deterministic Indian income-tax engine for FY 2025-26 and FY 2026-27.

Resident individuals only. Computes tax under both the new (default) and old
regimes: slab tax, special-rate capital gains, VDA and lottery/online-game
winnings, 87A rebate with marginal relief, surcharge with marginal relief and
the 15% cap on capital-gains/dividend income, health & education cess, s.89
relief, interest under 234A/234B/234C and the 234F late-filing fee.

Zero dependencies (Python 3.9+ stdlib). All amounts are rupees (int/float).

Usage:
    python3 tax_engine.py input.json            # computation table, both regimes
    python3 tax_engine.py input.json --json     # machine-readable JSON
    echo '{...}' | python3 tax_engine.py -

The LLM driving this skill must NEVER do tax arithmetic itself. It prepares
the input JSON and reads the output. Every rupee figure comes from here.
"""

import itertools
import json
import re
import sys
from datetime import date, timedelta

from tax_years import (advance_schedule, context_errors, effective_filing_date, fy_dates,
                       return_due_date, section, single_presumptive_instalment, year_rules)

if sys.version_info < (3, 9):
    sys.exit("itr-wala needs Python 3.9 or newer (found %d.%d)." % sys.version_info[:2])

# ---------------------------------------------------------------------------
# Shared numerical rates for the two explicitly supported income years.
# Verified against Finance Act 2026 and Income-tax Act 2025, as amended.
# ---------------------------------------------------------------------------

NEW_REGIME = {
    "slabs": [  # (upper_bound, rate) - upper_bound None = no limit
        (400_000, 0.00),
        (800_000, 0.05),
        (1_200_000, 0.10),
        (1_600_000, 0.15),
        (2_000_000, 0.20),
        (2_400_000, 0.25),
        (None, 0.30),
    ],
    "standard_deduction": 75_000,
    "rebate_87a_limit": 1_200_000,   # tested per the year's rebate_limit_test
    "rebate_87a_max": 60_000,
    "basic_exemption": 400_000,
    "surcharge_cap": 0.25,           # 37% tier does not apply in new regime
    "nps_80ccd2_pct": 0.14,          # of basic + DA
}

OLD_REGIME = {
    # Basic exemption varies with age: <60 → 2.5L, 60-79 → 3L, 80+ → 5L
    "slabs_by_age": {
        "regular": [(250_000, 0.0), (500_000, 0.05), (1_000_000, 0.20), (None, 0.30)],
        "senior": [(300_000, 0.0), (500_000, 0.05), (1_000_000, 0.20), (None, 0.30)],
        "super_senior": [(500_000, 0.0), (1_000_000, 0.20), (None, 0.30)],
    },
    "standard_deduction": 50_000,
    "rebate_87a_limit": 500_000,
    "rebate_87a_max": 12_500,
    "surcharge_cap": 0.37,
    "nps_80ccd2_pct": 0.10,          # private-sector employer, old regime
}

# Special-rate incomes, FY 2025-26 (post Finance (No.2) Act 2024 rates)
RATE_STCG_111A = 0.20        # STT-paid equity/equity-MF short-term gains
RATE_LTCG_112A = 0.125       # STT-paid equity/equity-MF long-term gains
LTCG_112A_EXEMPT = 125_000   # first 1.25L of 112A gains exempt
RATE_LTCG_OTHER = 0.125      # s.112 (property etc., transfers on/after 23-Jul-2024)
RATE_VDA = 0.30              # s.115BBH crypto/VDA - no basic-exemption set-off, no 87A
RATE_WINNINGS = 0.30         # s.115BB lottery/game shows + s.115BBJ online games -
                             # same denials as VDA (TDS arrives u/s 194B/194BA)

# Surcharge (First Schedule, Part III, Paragraph A): 10% > 50L and 15% > 1cr
# are tested on TOTAL income; 25% > 2cr and 37% > 5cr are tested on total
# income EXCLUDING dividends and s.111A/112/112A income, with a flat-15%
# residual clause when only the inclusive figure crosses 2cr. Logic lives in
# compute_surcharge.
SURCHARGE_CAP_SPECIAL = 0.15  # ceiling on 111A/112A/112/dividend income surcharge
CESS_RATE = 0.04

# s.57(iia): family-pension deduction, one-third of the pension capped at
CAP_57IIA_NEW = 25_000        # new regime (Finance (No.2) Act 2024)
CAP_57IIA_OLD = 15_000        # old regime

# Chapter VI-A caps (old regime)
CAP_80C = 150_000
CAP_80CCD_1B = 50_000
CAP_80D = 100_000
CAP_80TTA = 10_000
CAP_80TTB = 50_000
CAP_HP_LOSS_SETOFF = 200_000  # s.71(3A)

# s.10(32) / Schedule III, Sl. No. 17: per minor child, old regime only
MINOR_CHILD_EXEMPTION = 1_500

# 234F late fee
FEE_234F_HIGH = 5_000
FEE_234F_LOW = 1_000          # if total income <= 5L
FEE_234F_INCOME_CUTOFF = 500_000

ADVANCE_TAX_MIN = 10_000      # below this net liability, no 234B/234C


def _r10(x):
    """Round to nearest 10 (s.288A/288B), half-up.

    Quantize to the paisa first: float residue (0.1 has no exact binary form)
    can leave a true half-point like 259025.0 at 259024.999...97, which would
    floor the wrong way and break monotonicity by 10 rupees (fuzzer-found)."""
    return int((round(x, 2) + 5) // 10 * 10)


def _floor100(x):
    """Rule 119A: interest base rounded down to a multiple of 100."""
    return int(round(x, 2) // 100) * 100


def _pos(x):
    return max(0.0, float(x or 0))


def _rupees(x):
    """Nearest whole rupee, half up: how the return form carries each tax line."""
    return int(round(x, 8) + 0.5)


def _paise(x):
    """Challan amounts can carry paise; whole rupees print as integers."""
    x = round(x, 2)
    return int(x) if x == int(x) else x


def slab_tax(income, slabs):
    tax, lower = 0.0, 0
    for upper, rate in slabs:
        if upper is None or income <= upper:
            tax += _pos(income - lower) * rate
            break
        tax += (upper - lower) * rate
        lower = upper
    return tax


# ---------------------------------------------------------------------------
# Heads of income
# ---------------------------------------------------------------------------

def compute_salary(inp, regime_key, warnings):
    sal = inp.get("income", {}).get("salary") or {}
    gross = _pos(sal.get("gross"))
    if gross == 0:
        return 0.0, {}
    # Retirement/terminal exemptions - gratuity s.10(10), commuted pension
    # s.10(10A), leave encashment s.10(10AA), retrenchment s.10(10B), VRS
    # s.10(10C) - survive the new regime (s.115BAC withdraws only 10(5)/
    # 10(13A)/most 10(14)/10(17)/10(32)), so they are exempt in BOTH regimes.
    retire = min(_pos(sal.get("exempt_retirement")), gross)
    exempt = _pos(sal.get("exempt_allowances")) if regime_key == "old" else 0.0
    if regime_key == "new" and _pos(sal.get("exempt_allowances")):
        warnings.append("New regime: HRA/LTA and other exempt allowances ignored (not "
                        "available). Retirement exemptions (gratuity, leave encashment, "
                        "commuted pension) stay exempt - those belong in "
                        "salary.exempt_retirement, applied in both regimes.")
    regime = OLD_REGIME if regime_key == "old" else NEW_REGIME
    std = min(regime["standard_deduction"], _pos(gross - retire - exempt))
    if regime_key == "new" and _pos(sal.get("professional_tax")):
        warnings.append(f"New regime: professional tax ({section(inp, 'professional_tax')}) not deductible - ignored.")
    ptax = _pos(sal.get("professional_tax")) if regime_key == "old" else 0.0
    net = _pos(gross - retire - exempt - std - ptax)
    return net, {"gross": gross, "exempt_retirement": retire, "exempt_allowances": exempt,
                 "standard_deduction": std, "professional_tax": ptax, "net": net}


def compute_house_property(inp, regime_key, warnings):
    props = inp.get("income", {}).get("house_property") or []
    if isinstance(props, dict):
        props = [props]
    total, detail, warned_24b = 0.0, [], False
    self_occupied_remaining = 200_000
    for p in props:
        ptype = p.get("type", "self_occupied")
        interest = _pos(p.get("interest_paid"))
        if ptype == "self_occupied":
            if regime_key == "old":
                allowed = min(interest, self_occupied_remaining)
                self_occupied_remaining -= allowed
                income = -allowed
                if interest > 30_000 and not warned_24b:
                    warned_24b = True
                    warnings.append(f"{section(inp, 'home_loan_cap')}: the aggregate 2,00,000 cap across self-occupied properties assumes a loan "
                                    "taken on/after 1-Apr-1999 for purchase/construction "
                                    "completed within 5 years; for repair/renovation or "
                                    "pre-1999 loans the lawful cap is 30,000 - confirm the "
                                    "loan purpose before claiming.")
            else:
                income = 0.0
                if interest:
                    warnings.append(f"New regime: self-occupied home-loan interest ({section(inp, 'home_loan')}) not deductible - ignored.")
        else:  # let_out
            nav = _pos(p.get("rent_received")) - _pos(p.get("municipal_taxes"))
            # Excess municipal taxes must not manufacture a property loss.
            if nav < 0:
                warnings.append("Municipal taxes exceed rent on a let-out property - "
                                f"municipal taxes reduce annual value ({section(inp, 'rental_deduction')} only to zero, "
                                "so NAV is taken as 0. Confirm the figures; municipal "
                                "taxes above rent are usually a transcription error.")
                nav = 0.0
            income = nav - 0.30 * nav - interest
        detail.append({"type": ptype, "income": round(income)})
        total += income
    if total < 0:
        if regime_key == "old":
            if total < -CAP_HP_LOSS_SETOFF:
                warnings.append(f"House-property loss capped at 2,00,000 for set-off ({section(inp, 'hp_loss_cap')}); "
                                "balance carries forward (not tracked here).")
            total = max(total, -CAP_HP_LOSS_SETOFF)
        else:
            warnings.append("New regime: house-property loss cannot be set off against other heads - treated as 0; "
                            "carry-forward not tracked here.")
            total = 0.0
    return total, detail


def compute_capital_gains(inp):
    cg = inp.get("income", {}).get("capital_gains") or {}
    return {
        "stcg_111a": _pos(cg.get("stcg_111a")),
        "ltcg_112a": _pos(cg.get("ltcg_112a")),
        "ltcg_other": _pos(cg.get("ltcg_other")),
        "stcg_slab": _pos(cg.get("stcg_slab")),   # debt MFs, gold <holding period, etc.
        "vda": _pos(cg.get("vda")),
    }


def _minor_child_exemption(inp, regime_key, parts, warnings):
    """Up to 1,500 of each minor child's clubbed interest, old regime only.
    Deposit interest is exempted first, so savings interest keeps 80TTA."""
    children = inp.get("income", {}).get("minor_child_interest") or []
    from_fd = from_savings = 0.0
    for child in children:
        fd = min(_pos(child.get("fd_interest")), MINOR_CHILD_EXEMPTION)
        from_fd += fd
        from_savings += min(_pos(child.get("savings_interest")), MINOR_CHILD_EXEMPTION - fd)
    exemption = from_fd + from_savings
    if not exemption:
        return 0.0
    ref = section(inp, "minor_child")
    if regime_key == "new":
        warnings.append(f"Minor child's interest is taxed in full: the new regime does not allow the "
                        f"{ref} exemption.")
        return 0.0
    parts["fd_interest"] -= from_fd
    parts["savings_interest"] -= from_savings
    parts["minor_child_exemption"] = exemption
    warnings.append(f"Minor child's interest: Rs. {_fmt(exemption)} exempt under {ref}, at most "
                    f"Rs. {MINOR_CHILD_EXEMPTION:,} per child.")
    return exemption


def compute_other_sources(inp, regime_key, warnings):
    os_ = inp.get("income", {}).get("other_sources") or {}
    parts = {k: _pos(os_.get(k)) for k in ("savings_interest", "fd_interest", "dividends", "family_pension", "other")}
    # Winnings (lottery/game shows s.115BB, online games s.115BBJ) are
    # special-rate income, never slab income - kept out of "total".
    parts["winnings"] = _pos(os_.get("winnings"))
    _minor_child_exemption(inp, regime_key, parts, warnings)
    fp_ded = 0.0
    if parts["family_pension"]:
        cap = CAP_57IIA_NEW if regime_key == "new" else CAP_57IIA_OLD
        fp_ded = min(parts["family_pension"] / 3.0, cap)
        warnings.append(f"Family pension: {section(inp, 'family_pension')} deduction of {round(fp_ded):,} applied "
                        "(one-third of the pension, capped - available in both regimes).")
    parts["deduction_57iia"] = fp_ded
    parts["total"] = (parts["savings_interest"] + parts["fd_interest"] + parts["dividends"]
                      + parts["family_pension"] + parts["other"] - fp_ded)
    return parts


def allowed_deductions(inp, regime_key, heads, warnings):
    """Chapter VI-A. New regime: only employer NPS 80CCD(2) (+80JJAA, out of scope)."""
    d = inp.get("deductions") or {}
    out = {}
    ccd2 = _pos(d.get("80ccd_2"))
    salary = inp.get("income", {}).get("salary") or {}
    basic = _pos(salary.get("basic_plus_da"))
    if ccd2:
        pct = (NEW_REGIME if regime_key == "new" else OLD_REGIME)["nps_80ccd2_pct"]
        if salary.get("employer_type") == "government":
            pct = 0.14
        if "basic_plus_da" in salary and ccd2 > pct * basic:
            warnings.append(f"Employer NPS ({section(inp, 'employer_nps')}) capped at {int(pct*100)}% of basic+DA = {_r10(pct*basic):,}.")
            ccd2 = pct * basic
        elif "basic_plus_da" not in salary:
            ccd2 = min(ccd2, pct * _pos(salary.get("gross")))
            warnings.append("Employer NPS: basic_plus_da missing. The claimed deduction is "
                            "limited by gross salary as an upper bound, not a verified cap; "
                            "supply the eligible salary base from payslips before "
                            "using this result for filing or payment.")
        out["80ccd_2"] = ccd2
    if regime_key == "new":
        skipped = [k for k in ("80c", "80ccd_1b", "80d", "80tta_ttb", "80g", "other")
                   if _pos(d.get(k)) > 0]
        if skipped:
            names = {"80c": "eligible savings", "80ccd_1b": "personal NPS",
                     "80d": "medical insurance", "80tta_ttb": "deposit interest",
                     "80g": "donations", "other": "other claimed deductions"}
            warnings.append("New regime: " + ", ".join(names[s] for s in skipped)
                            + " not deductible - ignored (compare with old regime!).")
        return out

    age = inp.get("age_category", "regular")
    out["80c"] = min(_pos(d.get("80c")), CAP_80C)
    if _pos(d.get("80c")) > CAP_80C:
        warnings.append(f"Eligible savings deduction ({section(inp, 'savings')}) capped at 1,50,000.")
    out["80ccd_1b"] = min(_pos(d.get("80ccd_1b")), CAP_80CCD_1B)
    out["80d"] = min(_pos(d.get("80d")), CAP_80D)
    if _pos(d.get("80d")) > CAP_80D:
        warnings.append("Medical-insurance deduction capped at the absolute 1,00,000 ceiling. "
                        "The eligible amount can be lower: verify the two family groups, ages, "
                        "payment mode and proof before claiming it.")
    tta = _pos(d.get("80tta_ttb"))
    savings_int = heads["other_sources"]["savings_interest"]
    if age in ("senior", "super_senior"):
        eligible_base = savings_int + heads["other_sources"]["fd_interest"]
        out["80tta_ttb"] = min(tta if tta else eligible_base, CAP_80TTB, eligible_base)
    else:
        out["80tta_ttb"] = min(tta if tta else savings_int, CAP_80TTA, savings_int)
    out["80g"] = _pos(d.get("80g"))
    out["other"] = _pos(d.get("other"))
    return {k: v for k, v in out.items() if v}


# ---------------------------------------------------------------------------
# Core per-regime computation
# ---------------------------------------------------------------------------

def compute_regime(inp, regime_key, rebate_test=None):
    rebate_test = rebate_test or year_rules(inp)["rebate_limit_test"]
    chosen = _compute_regime(inp, regime_key, ("111a", "112a", "112"), rebate_test)
    if regime_key == "old" and chosen["heads"]["house_property"]["capital_gains_setoff"]:
        for order in itertools.permutations(("111a", "112a", "112")):
            candidate = _compute_regime(inp, regime_key, order, rebate_test)
            if candidate["tax"]["net_tax_liability"] < chosen["tax"]["net_tax_liability"]:
                chosen = candidate
    return chosen


def _compute_regime(inp, regime_key, loss_order, rebate_test):
    warnings = []
    age = inp.get("age_category", "regular")
    if regime_key == "new":
        slabs = NEW_REGIME["slabs"]
        basic_exemption = NEW_REGIME["basic_exemption"]
    else:
        slabs = OLD_REGIME["slabs_by_age"][age]
        basic_exemption = slabs[0][0]

    salary_net, salary_detail = compute_salary(inp, regime_key, warnings)
    hp_income, hp_detail = compute_house_property(inp, regime_key, warnings)
    cg = compute_capital_gains(inp)
    other = compute_other_sources(inp, regime_key, warnings)
    business = _pos(inp.get("income", {}).get("business_presumptive_income"))
    winnings = other["winnings"]

    if cg["ltcg_other"] > 0:
        warnings.append(f"{section(inp, 'other_ltcg')} LTCG taxed at 12.5% without indexation. For land/building "
                        "acquired on/before 22-Jul-2024, tax on that asset is capped at 20% "
                        f"of the INDEXED gain ({section(inp, 'property_cap')}) - this engine "
                        "cannot apply that cap; if 20% of the indexed gain is lower, this "
                        "figure overstates the tax - use the offline utility or a CA for "
                        "that asset.")

    special_total = (cg["stcg_111a"] + cg["ltcg_112a"] + cg["ltcg_other"] + cg["vda"]
                     + winnings)
    slab_raw = salary_net + hp_income + cg["stcg_slab"] + other["total"] + business

    # s.71: house-property loss beyond the other slab heads sets off against
    # capital gains at the INCOME stage - so against the FULL 112A gain; the
    # 1.25L exemption (a tax-stage threshold, s.112A(2)) applies afterwards to
    # the net gain. Never against VDA or winnings (s.115BBH(2), s.58(4)); any
    # remainder carries forward (Schedule CFL - not tracked here).
    hp_residual = _pos(-slab_raw)
    slab_income_gross = _pos(slab_raw)

    rem = {"111a": cg["stcg_111a"], "112a": cg["ltcg_112a"], "112": cg["ltcg_other"]}
    loss_allocation = {}
    setoff = 0.0
    if hp_residual > 0:
        # Preserve the equity-LTCG threshold until other gains are exhausted.
        for key in (*loss_order, "112a"):
            room = hp_residual - setoff
            if room <= 0:
                break
            available = rem[key]
            if key == "112a" and any(rem[k] for k in ("111a", "112")):
                available = _pos(available - LTCG_112A_EXEMPT)
            take = min(room, available)
            rem[key] -= take
            setoff += take
            if take:
                loss_allocation[key] = loss_allocation.get(key, 0) + take
        if setoff:
            warnings.append(f"House-property loss of {round(setoff):,} set off against "
                            f"capital gains ({section(inp, 'loss_setoff')}) - mirror this in the current-year loss-adjustment schedule.")
        if hp_residual - setoff > 0:
            warnings.append(f"House-property loss of {round(hp_residual - setoff):,} could "
                            "not be set off this year - carry-forward (Schedule CFL) is "
                            "not tracked here.")
    special_total_net = _pos(special_total - setoff)
    gti = slab_income_gross + special_total_net

    ded = allowed_deductions(inp, regime_key, {"other_sources": other}, warnings)
    ded_total = sum(ded.values())
    # Chapter VI-A cannot be set against special-rate CG/VDA income
    ded_total = min(ded_total, _pos(slab_income_gross))
    slab_income = _pos(slab_income_gross - ded_total)
    total_income = _r10(slab_income + special_total_net)
    slab_income = _pos(total_income - special_total_net)

    unused_be0 = _pos(basic_exemption - slab_income)
    # The return form rounds tax to the rupee line by line: slab tax, each
    # special-rate row, surcharge after marginal relief, then cess on those.
    tax_slab = _rupees(slab_tax(slab_income, slabs))

    def _with_absorption(order):
        """Absorb unused basic exemption into the special buckets in the given
        order (residents only; never VDA/winnings - s.115BBH, s.115BB), then
        compute special tax and the 87A rebate.

        New regime: the 12L threshold is tested as the year's rebate_limit_test
        says, and the rebate applies only against slab-rate tax. Old regime: threshold on total
        income; rebate covers all tax except 112A LTCG (s.112A(6)) and - safe
        posture - VDA/winnings. Thresholds are tested on s.288A-rounded
        figures (5,00,004 rounds to 5,00,000 and keeps the old-regime rebate).
        """
        t = {"111a": rem["111a"], "112a": _pos(rem["112a"] - LTCG_112A_EXEMPT),
             "112": rem["112"]}
        ube = unused_be0
        for key in order:
            if ube <= 0:
                break
            take = min(ube, t[key])
            t[key] -= take
            ube -= take
        specials = [
            {"kind": "stcg", "section": f"{section(inp, 'stcg')} STCG (equity)", "income": cg["stcg_111a"], "in_ti": rem["111a"],
             "taxable": t["111a"], "rate": RATE_STCG_111A,
             "tax": _rupees(t["111a"] * RATE_STCG_111A), "cap15": True},
            {"kind": "equity_ltcg", "section": f"{section(inp, 'equity_ltcg')} LTCG (equity)", "income": cg["ltcg_112a"], "in_ti": rem["112a"],
             "taxable": t["112a"], "rate": RATE_LTCG_112A,
             "tax": _rupees(t["112a"] * RATE_LTCG_112A), "cap15": True},
            {"kind": "other_ltcg", "section": f"{section(inp, 'other_ltcg')} LTCG (other)", "income": cg["ltcg_other"], "in_ti": rem["112"],
             "taxable": t["112"], "rate": RATE_LTCG_OTHER,
             "tax": _rupees(t["112"] * RATE_LTCG_OTHER), "cap15": True},
            {"kind": "vda", "section": f"{section(inp, 'vda')} VDA/crypto", "income": cg["vda"], "in_ti": cg["vda"],
             "taxable": cg["vda"], "rate": RATE_VDA,
             "tax": _rupees(cg["vda"] * RATE_VDA), "cap15": False},
            {"kind": "winnings", "section": f"{section(inp, 'winnings')} winnings", "income": winnings, "in_ti": winnings,
             "taxable": winnings, "rate": RATE_WINNINGS,
             "tax": _rupees(winnings * RATE_WINNINGS), "cap15": False},
        ]
        specials = [s for s in specials if s["income"] > 0]
        tax_special = sum(s["tax"] for s in specials)
        rebate, mr87a, notes = 0.0, 0.0, []
        if regime_key == "new":
            # "total_income" follows the words of the section. "slab_income"
            # is how the department's AY 2026-27 utilities test the limit:
            # special-rate income and its tax are left out of the test.
            on_total = rebate_test == "total_income"
            tested = total_income if on_total else slab_income
            if tested <= NEW_REGIME["rebate_87a_limit"]:
                rebate = min(tax_slab, NEW_REGIME["rebate_87a_max"])
            else:
                excess = tested - NEW_REGIME["rebate_87a_limit"]
                # Income entered with paise can leave a fraction here; the return's line is whole rupees.
                mr87a = _rupees(min(tax_slab, _pos(tax_slab + (tax_special if on_total else 0) - excess)))
        else:
            if total_income <= OLD_REGIME["rebate_87a_limit"]:
                # The FA 2025 special-rate denial amended only the new-regime
                # proviso, so 111A/112 tax stays rebate-eligible here (Bombay
                # HC, ITAT Ahd) - though CPC and Circular 13/2025 disagree.
                tax_112a = sum(s["tax"] for s in specials
                               if s["kind"] == "equity_ltcg")
                tax_no87a = sum(s["tax"] for s in specials
                                if s["kind"] in ("vda", "winnings"))
                rebate = min(_pos(tax_slab + tax_special - tax_112a - tax_no87a),
                             OLD_REGIME["rebate_87a_max"])
                if rebate and tax_no87a > 0:
                    notes.append(f"Old regime: {section(inp, 'rebate')} rebate NOT applied against VDA/winnings "
                                 "tax - the claim is arguable but unsupported, and the "
                                 "utility treats special-rate income as outside the rebate.")
                if rebate > tax_slab and (t["111a"] or t["112"]):
                    notes.append(f"Old regime: {section(inp, 'rebate')} rebate applied against "
                                 f"{section(inp, 'stcg')}/{section(inp, 'other_ltcg')} tax. "
                                 + ("Verify the notified current-year utility accepts the figure "
                                 "before filing; prior-year processing disputes do not "
                                 "establish current-year portal treatment." if year_rules(inp)["tax_year"] else
                                 "Statute and ITAT rulings support this, but CPC has disputed similar "
                                 "claims in processing (CBDT Circular 13/2025 takes the department's side); "
                                 "verify the portal accepts the figure before filing."))
        return {"specials": specials, "tax_special": tax_special, "rebate": rebate,
                "mr87a": mr87a, "notes": notes,
                "after": _pos(tax_slab + tax_special - rebate - mr87a)}

    # Basic-exemption absorption order: highest-rate-first is optimal in the
    # new regime, but in the old regime the 87A interaction (111A/112 tax is
    # rebate-eligible, 112A tax is not) means no fixed order is always best -
    # so try every order and keep the cheapest lawful outcome.
    chosen = _with_absorption(("111a", "112a", "112"))
    if regime_key == "old" and unused_be0 > 0:
        for order in itertools.permutations(("111a", "112a", "112")):
            cand = _with_absorption(order)
            if cand["after"] < chosen["after"] - 0.005:
                chosen = cand
    specials = chosen["specials"]
    tax_special = chosen["tax_special"]
    rebate = chosen["rebate"]
    marginal_relief_87a = chosen["mr87a"]
    warnings.extend(chosen["notes"])
    slab_only_relief = (min(tax_slab, 60_000) if slab_income <= 1_200_000
                        else _pos(tax_slab - (slab_income - 1_200_000)))
    if (regime_key == "new" and special_total_net > 0 and total_income > 1_200_000
            and rebate_test == "total_income"
            and rebate + marginal_relief_87a < slab_only_relief):
        warnings.append(f"{section(inp, 'rebate')}: special-rate income takes total income above "
                        "12,00,000, reducing or removing the slab-tax rebate or marginal relief. Include this "
                        "effect when planning gains; the gains' tax alone is not the full cost.")
    tax_after_rebate = chosen["after"]

    # --- Surcharge with 15% cap on special CG/dividend income and marginal relief ---
    surcharge, surcharge_relief, s_rate = compute_surcharge(
        regime_key, total_income, slab_income, tax_after_rebate, specials, other, slabs, warnings)

    surcharge_net = _rupees(surcharge - surcharge_relief)
    cess = _rupees(CESS_RATE * (tax_after_rebate + surcharge_net))
    pre_relief = tax_after_rebate + surcharge_net + cess
    # s.89(1) relief for salary arrears/advance - a transcribed figure from the
    # Form 10E computation, netted after cess (portal order). Also shrinks the
    # assessed tax that drives 234A/B/C (Explanation 1 to s.234B).
    relief_89 = min(_rupees(_pos(inp.get("relief_89"))), pre_relief)
    if relief_89:
        form = "the prescribed salary-arrears relief form" if year_rules(inp)["tax_year"] else "Form 10E"
        warnings.append(f"Relief under {section(inp, 'salary_relief')} of {round(relief_89):,} applied - {form} must be "
                        "e-filed BEFORE the return, or CPC disallows the relief and raises "
                        "a demand.")
    net_liability = _rupees(_pos(pre_relief - relief_89))
    # The return form works instalment interest on a base of its own: slab
    # tax before rounding plus the special-rate lines, surcharge in the
    # return's ratio, less the rebate, with cess, rounded once.
    ratio = surcharge_net / tax_after_rebate if tax_after_rebate else 0.0
    instalment_base = int(_pos(_rupees(_pos((slab_tax(slab_income, slabs) + tax_special) * (1 + ratio)
                                            - rebate - marginal_relief_87a) * (1 + CESS_RATE)) - relief_89))

    return {
        "regime": regime_key,
        "age_category": age,
        "basic_exemption": basic_exemption,
        "heads": {
            "salary": salary_detail,
            "house_property": {"income": round(hp_income), "properties": hp_detail,
                               "capital_gains_setoff": loss_allocation},
            "capital_gains": cg,
            "other_sources": other,
            "business_presumptive": business,
        },
        "gross_total_income": _r10(gti),
        "deductions": {k: round(v) for k, v in ded.items()},
        "deductions_total": round(ded_total),
        "total_income": total_income,
        "tax": {
            "slab_income": round(slab_income),
            "slab_tax": round(tax_slab),
            "special": [{**{k: v for k, v in s.items() if k not in ("in_ti", "cap15", "kind")},
                         "tax": round(s["tax"])} for s in specials],
            "special_tax": round(tax_special),
            "rebate_87a": round(rebate),
            "marginal_relief_87a": round(marginal_relief_87a),
            "tax_after_rebate": round(tax_after_rebate),
            "surcharge_rate": s_rate,
            "surcharge": surcharge_net + round(surcharge_relief),
            "surcharge_marginal_relief": round(surcharge_relief),
            "cess": cess,
            "relief_89": round(relief_89),
            # The return's own figure, in whole rupees. Interest, thresholds
            # and the balance start here; only the amount finally payable or
            # refundable is rounded to ten (s.288B).
            "net_tax_liability": net_liability,
            "total_tax_liability": _r10(net_liability),
            "instalment_interest_base": instalment_base,
        },
        "warnings": warnings,
    }


def compute_surcharge(regime_key, total_income, slab_income, tax_after_rebate,
                      specials, other, slabs, warnings):
    """First Schedule, Part III, Paragraph A (AY 2026-27).

    The 10% (>50L) and 15% (>1cr) tiers are tested on TOTAL income. The 25%
    (>2cr) and 37% (>5cr) tiers are tested on total income EXCLUDING dividends
    and s.111A/112/112A income (clauses (c)/(d)); when only the inclusive
    figure crosses 2cr, surcharge is a flat 15% on the whole tax (clause (e)).
    Tax on dividend/111A/112/112A income is never surcharged above 15%, and
    the new regime caps the top rate at 25% (s.115BAC(1A) proviso).
    """
    cap = (NEW_REGIME if regime_key == "new" else OLD_REGIME)["surcharge_cap"]
    dividends = other.get("dividends", 0.0)
    cg_in_ti = sum(s["in_ti"] for s in specials if s["cap15"])
    excl_income = _pos(total_income - dividends - cg_in_ti)

    T50, T1CR, T2CR, T5CR = 50_00_000, 1_00_00_000, 2_00_00_000, 5_00_00_000
    if total_income <= T50:
        return 0.0, 0.0, 0.0
    if excl_income > T5CR:
        rate, below_rate, threshold, measure = min(0.37, cap), 0.25, T5CR, "excl"
    elif excl_income > T2CR:
        rate, below_rate, threshold, measure = 0.25, 0.15, T2CR, "excl"
    elif total_income > T1CR:
        rate, below_rate, threshold, measure = 0.15, 0.10, T1CR, "total"
    else:
        rate, below_rate, threshold, measure = 0.10, 0.0, T50, "total"

    def _apply(slab_amt, cap15_amt, rest_amt, r):
        """Surcharged tax on a (slab, capped-special, other-special) split at
        main rate r, honouring the 15% ceiling on CG/dividend tax. Dividend
        sits in slab income; when r > 15% the top-slab-rate tax attributed to
        it moves into the capped bucket (approximation, warned below)."""
        d_at = (min(dividends * slabs[-1][1], slab_amt + rest_amt)
                if dividends and r > SURCHARGE_CAP_SPECIAL else 0.0)
        return ((slab_amt + rest_amt - d_at) * (1 + r)
                + (cap15_amt + d_at) * (1 + min(r, SURCHARGE_CAP_SPECIAL)))

    cg_tax = sum(s["tax"] for s in specials if s["cap15"])
    rest_tax = sum(s["tax"] for s in specials if not s["cap15"])
    slab_side_tax = _pos(tax_after_rebate - cg_tax - rest_tax)
    if dividends and rate > SURCHARGE_CAP_SPECIAL:
        warnings.append("Surcharge: dividend income attributed top-slab tax for the 15% surcharge cap "
                        "(approximation; verify for incomes above 2 crore).")
    surcharge = _apply(slab_side_tax, cg_tax, rest_tax, rate) - tax_after_rebate

    # Marginal relief: the extra (tax + surcharge) over the tax at the
    # threshold cannot exceed the income above the threshold. "Tax at the
    # threshold" is recomputed on THIS taxpayer's income mix: for the
    # total-income tiers every bucket shrinks proportionally; for the
    # exclusive-income tiers only the excluded-income side shrinks (slab
    # income net of dividends, VDA, winnings) while dividend/CG buckets -
    # which did not cause the tier - stay constant.
    if measure == "total":
        excess_income = total_income - threshold
        shrink = excess_income / total_income if total_income else 0.0
        slab_at_thr = slab_tax(slab_income * (1 - shrink), slabs)
        cap15_at_thr = sum(_pos(s["taxable"] - s["in_ti"] * shrink) * s["rate"]
                           for s in specials if s["cap15"])
        rest_at_thr = sum(_pos(s["taxable"] - s["in_ti"] * shrink) * s["rate"]
                          for s in specials if not s["cap15"])
    else:
        excess_income = excl_income - threshold
        shrink = excess_income / excl_income if excl_income else 0.0
        slab_excl = _pos(slab_income - dividends)
        slab_at_thr = slab_tax(slab_excl * (1 - shrink) + min(dividends, slab_income), slabs)
        cap15_at_thr = sum(s["taxable"] * s["rate"] for s in specials if s["cap15"])
        rest_at_thr = sum(_pos(s["taxable"] - s["in_ti"] * shrink) * s["rate"]
                          for s in specials if not s["cap15"])
    tax_at_thr = _apply(slab_at_thr, cap15_at_thr, rest_at_thr, below_rate)
    total_with_s = tax_after_rebate + surcharge
    if total_with_s > tax_at_thr + excess_income:
        relief = min(total_with_s - (tax_at_thr + excess_income), surcharge)
        if specials and slab_income > 0:
            warnings.append("Surcharge marginal relief computed on a proportional income mix "
                            "at the threshold - cross-check with the portal utility.")
        return surcharge, relief, rate
    return surcharge, 0.0, rate


# ---------------------------------------------------------------------------
# Interest (234A/B/C) and late fee (234F)
# ---------------------------------------------------------------------------

def _months_between(d1, d2):
    """Calendar months in the period starting the day AFTER d1 through d2,
    any part of a month counting as a full month (s.234A/B convention).
    E.g. due 30-Nov, filed 31-Dec -> the period 1-Dec..31-Dec is 1 month."""
    if d2 <= d1:
        return 0
    start = d1 + timedelta(days=1)
    months = (d2.year - start.year) * 12 + (d2.month - start.month)
    if d2.day >= start.day:
        months += 1
    return max(months, 1)


def _ay2026_27_mixed_interest(comp, inp, credits, payments, filing):
    """ITR-3 v1.2.5 component estimate for salary/ordinary interest plus 44AD/44ADA."""
    heads = comp["heads"]
    other = heads["other_sources"]
    if (inp.get("financial_year", "2025-26") != "2025-26"
            or inp.get("age_category", "regular") != "regular"
            or not (heads["salary"].get("net", 0) or other["fd_interest"] or other["savings_interest"])
            or heads["house_property"]["properties"] or any(heads["capital_gains"].values())
            or any(other[k] for k in ("dividends", "winnings", "family_pension", "other"))
            or comp["deductions_total"] or comp["tax"]["relief_89"]):
        return None

    tax = comp["tax"]
    slabs = (NEW_REGIME["slabs"] if comp["regime"] == "new"
             else OLD_REGIME["slabs_by_age"]["regular"])
    # The utility uses the actual return's rebate and surcharge ratio in every
    # quarter. Recomputing a salary-only return can create a spurious rebate.
    surcharge = tax["surcharge"] - tax["surcharge_marginal_relief"]
    ratio = surcharge / tax["tax_after_rebate"] if tax["tax_after_rebate"] else 0
    rebate = tax["rebate_87a"] + tax["marginal_relief_87a"]

    rupees = _rupees

    def balance(income):
        before_cess = _pos(slab_tax(income, slabs) * (1 + ratio) - rebate)
        return _pos(rupees(before_cess * (1 + CESS_RATE)) - credits)

    early = balance(_pos(comp["total_income"] - heads["business_presumptive"]))
    full = balance(comp["total_income"])
    if tax["net_tax_liability"] - credits < ADVANCE_TAX_MIN:
        return 0, False
    june, september, december, march = (
        cutoff for cutoff, *_ in advance_schedule(year_rules(inp), as_charged=True))
    checkpoints = ((june, early, 15, 12, 3), (september, early, 45, 36, 3),
                   (december, early, 75, None, 3), (march, full, 100, None, 1))
    interest = 0
    for cutoff, base, percent, safe_percent, months in checkpoints:
        if cutoff > filing:
            continue
        paid = sum(_pos(p.get("amount")) for p in payments if _parse_date(p["date"]) <= cutoff)
        if safe_percent is not None and paid >= rupees(base * safe_percent / 100):
            continue
        shortfall = _pos(rupees(base * percent / 100) - paid)
        interest += _floor100(shortfall) // 100 * months
    return interest, True


REBATE_LIMIT_TESTS = {
    "total_income": "total income, special-rate income included",
    "slab_income": "income without special-rate income",
}


def _report_other_rebate_reading(comp, inp, rules, purpose, today):
    """The new-regime rebate limit is read two ways (see the year profiles).
    Report the tax on the reading the year does not lead with."""
    lead = rules["rebate_limit_test"]
    other = "total_income" if lead == "slab_income" else "slab_income"
    alt = compute_regime(inp, "new", other)
    tax = alt["tax"]
    estimated = "Surcharge marginal relief computed"
    if (any(w.startswith(estimated) for w in alt["warnings"])
            and not any(w.startswith(estimated) for w in comp["warnings"])):
        comp["warnings"].append(
            "Surcharge: income is just above a surcharge threshold. With the rebate in this result the "
            "engine computes no marginal relief; on the other reading of the rebate limit it does, and "
            "that relief is an estimate on a mixed return. Cross-check the surcharge with the portal utility.")
    # Whole rupees: a few rupees can cross the advance-tax floor and change interest.
    difference = tax["net_tax_liability"] - comp["tax"]["net_tax_liability"]
    if not difference:
        return
    sources = rules["rebate_limit_sources"]
    second = comp["tax"]["rebate_limit_alternative"] = {
        "limit_tested_on": REBATE_LIMIT_TESTS[other], "source": sources[other],
        "rebate_87a": tax["rebate_87a"], "marginal_relief_87a": tax["marginal_relief_87a"],
        "net_tax_liability": tax["net_tax_liability"],
        "total_tax_liability": tax["total_tax_liability"],
        "difference": difference, "regime_total": tax["net_tax_liability"]}
    if purpose == "return":
        interest = compute_interest_and_fee(alt, inp, today)
        second["total_interest_and_fee"] = interest["total_interest_and_fee"]
        second["unverified"] = interest.get("unverified", [])
        second["final_payable_or_refund"] = interest["final_payable_or_refund"]
        second["regime_total"] += interest["total_interest_and_fee"]
    comp["warnings"].append(
        f"Rebate ({section(inp, 'rebate')}): the Rs. 12,00,000 limit is tested here on "
        f"{REBATE_LIMIT_TESTS[lead]}, following {sources[lead]}. Tested on "
        f"{REBATE_LIMIT_TESTS[other]}, following {sources[other]}, the annual tax is "
        f"Rs. {tax['net_tax_liability']:,} (Rs. {abs(difference):,} "
        f"{'more' if difference > 0 else 'less'}). {rules['rebate_limit_caution']}")


def _tds_tcs_deducted(inp):
    """TDS plus TCS of the year, the figure to use first. It decides whether a return
    is mandatory, and can differ from the credit claimed, so 26AS and AIS lead."""
    taxes, totals = inp.get("taxes_paid") or {}, inp.get("source_totals") or {}
    recorded = [_pos(totals[k]) for k in ("form26as_total_tds", "ais_total_tds") if totals.get(k) is not None]
    claimed = max(_pos(taxes.get("tds")), _pos(totals.get("form16_total_tds")))
    return [tds + _pos(taxes.get("tcs")) for tds in recorded or [claimed]]


def _late_filing_fee(comp, inp, rules, deducted):
    """Fee on a late return, and the reason for it."""
    name = section(inp, "late_fee")
    trigger = rules.get("tds_filing_trigger", {}).get(comp["age_category"])
    # The income test comes before Chapter VI-A / VIII deductions. Below it a
    # return can still be mandatory (s.139(1), fourth to seventh provisos).
    if comp["gross_total_income"] > comp["basic_exemption"]:
        why = "income is above the basic exemption"
    elif trigger is not None and deducted >= trigger:
        why = (f"TDS and TCS of Rs. {_fmt(deducted)} reach Rs. {_fmt(trigger)}, "
               "which makes the return mandatory")
    elif inp.get("filing_required"):
        why = "filing_required is set"
    else:
        return 0, (f"No late fee ({name}): income is within the basic exemption"
                   + (f" and TDS plus TCS is below Rs. {_fmt(trigger)}" if trigger is not None else "")
                   + ". If another condition made the return mandatory, set filing_required to true.")
    fee = FEE_234F_LOW if comp["total_income"] <= FEE_234F_INCOME_CUTOFF else FEE_234F_HIGH
    return fee, f"Late fee ({name}) charged because {why}."


def _late_fee_checks(comp, inp, rules):
    """What the late fee rests on that the input leaves open: which TDS total is
    right, and the age when it is omitted. Either counts only if the fee moves."""
    ages = [comp] + ([] if "age_category" in inp else
                     [compute_regime(dict(inp, age_category=a), comp["regime"])
                      for a in ("senior", "super_senior")])
    fees = [[_late_filing_fee(c, inp, rules, d)[0] for d in _tds_tcs_deducted(inp)] for c in ages]
    name, checks = section(inp, "late_fee"), []
    if any(len(set(by_total)) > 1 for by_total in fees):
        checks.append(f"26AS and AIS show different TDS totals, and the late fee ({name}) depends on which "
                      "is right. Reconcile them and leave out the wrong one.")
    if any(len(set(by_age)) > 1 for by_age in zip(*fees)):
        checks.append(f"Age omitted: the late fee ({name}) assumes under 60 throughout the year and would "
                      "differ at 60 or 80. Enter age_category.")
    return checks


def compute_interest_and_fee(comp, inp, today=None):
    """234A/B/C + 234F. Simplified but deterministic; documented assumptions."""
    taxes = inp.get("taxes_paid") or {}
    rules = year_rules(inp)
    tds = _pos(taxes.get("tds")) + _pos(taxes.get("tcs"))

    date_notes = []
    due = _parse_date(inp.get("due_date"))
    if due is None:
        state = "unparseable (use YYYY-MM-DD)" if inp.get("due_date") else "not provided"
        business = comp["heads"]["business_presumptive"] > 0
        due = return_due_date(rules, business)
        date_notes.append(f"due_date {state} - defaulted to {due}; confirm the "
                          "selected taxpayer's statutory due date and any extension.")
    filing = _parse_date(inp.get("filing_date"))
    if filing is None:
        state = "unparseable (use YYYY-MM-DD)" if inp.get("filing_date") else "not provided"
        filing = effective_filing_date(inp, today)
        date_notes.append(f"filing_date {state} - defaulted to today ({filing}).")
    fy_start, fy_end = fy_dates(rules)

    # Advance tax is only what was paid within the FY (s.211). Payments dated
    # outside the window (or undated) still count as tax paid, but for the
    # 234A/B/C tests they behave like self-assessment payments.
    for field in ("advance_tax", "self_assessment"):
        for i, a in enumerate(taxes.get(field) or []):
            if a.get("date") is not None and _parse_date(a["date"]) is None:
                raise ValueError(f"taxes_paid.{field}[{i}].date must be YYYY-MM-DD")
    advance_list, stray_advance = [], []
    for a in (taxes.get("advance_tax") or []):
        d = _parse_date(a.get("date"))
        (advance_list if d is not None and fy_start <= d <= fy_end
         else stray_advance).append(a)
    advance_total = sum(_pos(a.get("amount")) for a in advance_list)
    stray_total = sum(_pos(a.get("amount")) for a in stray_advance)
    if stray_total:
        date_notes.append(f"Advance-tax payments of {round(stray_total):,} dated outside "
                          f"FY {rules['fy']} (or undated) treated as self-assessment payments "
                          f"for interest purposes ({section(inp, 'advance_tax')}).")
    self_asmt_list = list(taxes.get("self_assessment") or []) + stray_advance
    self_asmt = sum(_pos(a.get("amount")) for a in self_asmt_list)
    # (date, amount) of every non-advance payment, undated ones at filing
    late_payments = sorted(
        ((_parse_date(a.get("date")) or filing, _pos(a.get("amount")))
         for a in self_asmt_list),
        key=lambda p: p[0])

    liability = comp["tax"]["net_tax_liability"]
    assessed_tax = _pos(liability - tds)  # for advance-tax purposes
    net_payable = liability - tds - advance_total - self_asmt

    out = {"234A": 0, "234B": 0, "234C": 0, "234F": 0,
           "assumptions": date_notes +
                          [f"TDS treated as reducing advance-tax liability ({section(inp, 'advance_credits')}).",
                           f"Instalment interest ({section(inp, 'deferment_interest')}) does not model income-timing exceptions for capital gains, "
                           "dividends or winnings; verify that interest separately."]}

    # Resident senior citizens with no business income owe no advance tax (s.207(2)).
    senior_exempt = (comp["age_category"] in ("senior", "super_senior")
                     and comp["heads"]["business_presumptive"] == 0)
    if senior_exempt:
        out["assumptions"].append("Senior citizen with no business income: "
                                  f"no advance-tax liability ({section(inp, 'senior_exemption')}); "
                                  f"{section(inp, 'advance_interest')}/{section(inp, 'deferment_interest')} waived.")

    if filing > due:
        out["234F"], out["late_fee_note"] = _late_filing_fee(comp, inp, rules, _tds_tcs_deducted(inp)[0])

    presumptive = single_presumptive_instalment(inp)
    component = (_ay2026_27_mixed_interest(comp, inp, tds, advance_list, filing)
                 if presumptive else None)
    if component is not None:
        out["234C"], liable = component
        if liable:
            out["234C_method"] = "ay2026_27_itr3_component"
            out["assumptions"].append("AY 2026-27 ITR-3 component estimate: quarterly interest "
                                      "on ordinary income, with presumptive profit included in March.")
            out["assumptions"].append(_cutoff_note(advance_schedule(rules, as_charged=True)))
    elif assessed_tax >= ADVANCE_TAX_MIN and not senior_exempt:
        checkpoints = advance_schedule(rules, presumptive, as_charged=True)
        if presumptive:
            out["assumptions"].append("Eligible presumptive income: single 100% advance-tax "
                                      f"installment by 15 Mar ({section(inp, 'deferment_interest')}).")
        if "instalment_cutoffs" in rules:
            out["assumptions"].append(_cutoff_note(checkpoints))
        paid_by = lambda d: sum(_pos(a.get("amount")) for a in advance_list
                                if (_parse_date(a.get("date")) or filing) <= d)
        total_234c = 0.0
        instalment_tax = _pos(comp["tax"]["instalment_interest_base"] - tds)
        for cp_date, pct, months, safe_pct in checkpoints:
            if cp_date > filing:
                continue  # installment not yet due on the computation date
            required = _rupees(pct * instalment_tax)
            paid = paid_by(cp_date)
            if safe_pct is not None and paid >= _rupees(safe_pct * instalment_tax):
                continue  # safe harbour: 12%/36% paid by Q1/Q2
            if paid < required:
                total_234c += _floor100(required - paid) * 0.01 * months
        out["234C"] = int(total_234c)
        if out["234C"] and comp["tax"]["instalment_interest_base"] > liability + 1:
            comp["warnings"].append(
                f"Instalment interest ({section(inp, 'deferment_interest')}): the return form adds surcharge "
                "before taking off the rebate when it builds its instalment base, so that base "
                f"(Rs. {_fmt(comp['tax']['instalment_interest_base'])}) is above the tax liability "
                f"(Rs. {_fmt(liability)}). The interest shown follows the form.")

    # 234A runs from the day after the due date and 234B from 1 April, each
    # at 1% a month on the tax still unpaid. A payment made after the year is
    # adjusted first towards the fee, then towards interest charged up to
    # that date, and only the balance reduces tax (s.140A(1) Explanation,
    # s.234A(2), s.234B(2)). Paying the bare tax therefore leaves tax equal
    # to the fee and interest outstanding, and it keeps bearing interest.
    charge_234b = (assessed_tax >= ADVANCE_TAX_MIN and not senior_exempt
                   and advance_total < 0.90 * assessed_tax)
    tax_due = _pos(liability - tds - advance_total)
    charges_due, fee_due = out["234C"], out["234F"]
    months_a = months_b = 0
    allocation = []
    for pdate, amt in late_payments + [(filing, 0.0)]:
        if pdate > due:
            charges_due += fee_due
            fee_due = 0
            m = _months_between(due, pdate)
            # Months count once from the anchor, so a mid-month payment does
            # not charge its month twice on the continuing balance.
            accrued = _floor100(tax_due) // 100 * max(0, m - months_a)
            months_a = max(months_a, m)
            out["234A"] += accrued
            charges_due += accrued
        if charge_234b:
            m = _months_between(fy_end, pdate)
            accrued = _floor100(tax_due) // 100 * max(0, m - months_b)
            months_b = max(months_b, m)
            out["234B"] += accrued
            charges_due += accrued
        # Nothing is chargeable before the year ends, so an earlier payment
        # is all tax.
        to_charges = min(amt, charges_due) if pdate > fy_end else 0.0
        to_tax = min(amt - to_charges, tax_due)
        charges_due -= to_charges
        tax_due -= to_tax
        if amt:
            allocation.append({"date": pdate.isoformat(), "amount": _paise(amt),
                               "to_fee_and_interest": _paise(to_charges),
                               "to_tax": _paise(to_tax),
                               "excess": _paise(amt - to_charges - to_tax),
                               "tax_still_unpaid": _paise(tax_due)})
    if allocation:
        out["payment_allocation"] = allocation
    heads = comp["heads"]
    timed = (any(heads["capital_gains"].values()) or heads["other_sources"]["dividends"]
             or heads["other_sources"]["winnings"])
    if out["234C"] and timed and out.get("234C_method") is None:
        out["unverified"] = ["234C_income_timing"]
        comp["warnings"].append(
            f"Instalment interest ({section(inp, 'deferment_interest')}) is charged as if capital gains, "
            "dividends and winnings arose before the first instalment. If they arose later it may be "
            "overstated, and so may any later interest that follows from applying payments to it first. "
            "Reconcile interest in the official utility with the dates the income arose before paying.")
    if any(a["to_fee_and_interest"] and a["tax_still_unpaid"] for a in allocation):
        out["assumptions"].append(
            f"Payments after the year were applied to the fee and interest first, then to tax "
            f"({section(inp, 'self_assessment')}); tax left unpaid by a payment kept bearing interest. "
            "See payment_allocation.")

    out["net_payable_before_interest"] = round(net_payable)
    out["total_interest_and_fee"] = out["234A"] + out["234B"] + out["234C"] + out["234F"]
    final = net_payable + out["total_interest_and_fee"]
    out["final_payable_or_refund"] = (-1 if final < 0 else 1) * _r10(abs(final))  # s.288B
    return out


def _cutoff_note(checkpoints):
    days = ", ".join(f"{d.day} {d:%b %Y}" for d, *_ in checkpoints)
    return (f"Instalment payments are counted through {days}, as the department's return "
            "utility does for this year.")


def _parse_date(s):
    # YYYY-MM-DD only: Python 3.11+ also reads 20261210, which the validator
    # refuses, so the two would disagree about when a payment was made.
    if not isinstance(s, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        return None
    try:
        return date.fromisoformat(s)
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# Entry
# ---------------------------------------------------------------------------

def compute(inp, today=None):
    today = today or date.today()
    errors = context_errors(inp, today)
    if errors:
        raise ValueError("; ".join(errors))
    rules = year_rules(inp)
    purpose = inp.get("purpose", "return")
    want = inp.get("regime", "both")
    if want not in ("new", "old", "both"):
        raise ValueError(f"regime must be 'new', 'old' or 'both', got {want!r}")
    age = inp.get("age_category", "regular")
    if age not in ("regular", "senior", "super_senior"):
        raise ValueError(f"age_category must be 'regular', 'senior' or "
                         f"'super_senior', got {age!r}")

    business = _pos(inp.get("income", {}).get("business_presumptive_income")) > 0
    due = _parse_date(inp.get("due_date")) or return_due_date(rules, business)
    filing = effective_filing_date(inp, today)
    belated = purpose == "return" and filing > due
    belated_lock = belated and not business
    business_regime = inp.get("business_regime") if business else None

    result: dict = {"fy": rules["fy"], "ay": rules["ay"],
                   "tax_year": rules["tax_year"], "act": rules["act"],
                   "purpose": purpose, "sections": rules["sections"].copy(),
                   "engine_version": "1.3.9"}
    regimes = ("new", "old") if want == "both" else (want,)
    for rk in regimes:
        comp = compute_regime(inp, rk)
        checks = []
        salary = inp.get("income", {}).get("salary") or {}
        if _pos((inp.get("deductions") or {}).get("80ccd_2")):
            if "basic_plus_da" not in salary:
                checks.append("Employer NPS requires the eligible basic_plus_da salary base.")
            if rk == "old" and "employer_type" not in salary:
                checks.append("Employer type omitted: old-regime NPS assumes other (10%). "
                              "Confirm whether Central/State Government (14%) applies.")
        if business and not business_regime:
            checks.append("Confirm business_regime from the valid election/withdrawal history "
                          "for this year. A late return alone does not cancel an existing old-regime option.")
        elif business_regime and business_regime != rk:
            comp["warnings"].append(f"{rk.title()}-regime figures are informational: "
                                    f"business_regime confirms {business_regime} is in force.")
        if belated:
            checks += _late_fee_checks(comp, inp, rules)
        if checks:
            comp["input_verification_required"] = checks
        heads = comp["heads"]
        mixed_presumptive = single_presumptive_instalment(inp) and any(
            value > 0 for value in
            [heads["salary"].get("net", 0), heads["other_sources"]["total"],
             heads["other_sources"]["winnings"]]
            + [p["income"] for p in heads["house_property"]["properties"]]
            + list(heads["capital_gains"].values()))
        if purpose == "advance_tax":
            comp["advance_tax"] = compute_advance_plan(comp, inp, rules)
        else:
            comp["interest_and_fees"] = compute_interest_and_fee(comp, inp, today)
        if rk == "new":
            _report_other_rebate_reading(comp, inp, rules, purpose, today)
        credits = (inp.get("expected_tax_credits", inp.get("taxes_paid") or {})
                   if purpose == "advance_tax" else inp.get("taxes_paid") or {})
        net_advance = comp["tax"]["net_tax_liability"] - _pos(credits.get("tds")) - _pos(credits.get("tcs"))
        if mixed_presumptive and (net_advance >= ADVANCE_TAX_MIN
                                  or comp.get("interest_and_fees", {}).get("234C_method")):
            evidence = ("AY 2026-27 official utility calculation components charge early-quarter "
                        "interest on other income."
                        if rules["fy"] == "2025-26" else
                        "Prior-year official utility calculation components split other income "
                        "into early quarters. TY 2026-27 utility treatment is unverified.")
            action = ("Confirm payment timing with a CA before relying on the March-only target."
                      if purpose == "advance_tax" else
                      "Reconcile instalment interest with the selected official return utility "
                      "or a CA before using the final payable/refund or regime savings.")
            message = (f"Mixed presumptive and other income: {section(inp, 'deferment_interest')} "
                       f"is provisional. {evidence} {action}")
            comp["warnings"].append(message)
            review = result.setdefault("verification_required", {
                "reason": "mixed_presumptive_income", "regimes": [], "message": message,
                "evidence": "https://github.com/karanb192/itr-wala/issues/19"})
            review["regimes"].append(rk)
        if business and not single_presumptive_instalment(inp):
            comp["warnings"].append("Presumptive section not supplied: using quarterly advance-tax "
                                    "instalments. Confirm eligibility and set presumptive_section "
                                    "to 44AD or 44ADA for the single March instalment. 44AE is unsupported.")
        elif business and not inp["income"].get("presumptive_section"):
            comp["warnings"].append("Legacy FY 2025-26 presumptive-only input: retaining the single March "
                                    "instalment. Confirm 44AD/44ADA eligibility and record presumptive_section.")
        if "financial_year" not in inp:
            comp["warnings"].append("financial_year omitted: using FY 2025-26 for "
                                    "backward compatibility. Confirm the income year.")
        if rules["tax_year"] and purpose == "return":
            comp["warnings"].append("Annual computation for TY 2026-27: verify the "
                                    "notified return form and utility before filing; "
                                    "the AY 2026-27 portal walkthrough is for FY 2025-26.")
        if belated_lock and rk == "old":
            comp["warnings"].append(f"Belated return ({section(inp, 'belated')}): the old regime CANNOT be "
                                    f"opted - {section(inp, 'regime_election')} requires the choice in a return "
                                    f"filed by the {section(inp, 'on_time_return')} due date. Old-regime figures "
                                    "are informational only.")
        result[rk] = comp
    if len(regimes) == 2:
        # Whole rupees on both sides: the cheaper regime here is never the
        # one with the higher amount payable after the final rounding.
        n, o = (result[rk]["tax"]["net_tax_liability"] +
                result[rk].get("interest_and_fees", {}).get("total_interest_and_fee", 0)
                for rk in ("new", "old"))
        # On a return the saving is the difference in what is settled: the
        # two amounts payable or refundable after the final rounding. When
        # that is nil the regimes are level and the default regime stands.
        finals = [result[rk].get("interest_and_fees", {}).get("final_payable_or_refund")
                  for rk in ("new", "old")]
        savings = abs(n - o) if None in finals else abs(finals[0] - finals[1])

        def cheaper(new_total, new_final):
            level = new_final is not None and new_final == finals[1]
            return "new" if new_total <= o or level else "old"

        level = finals[0] is not None and finals[0] == finals[1]
        better = business_regime or ("new" if belated_lock else cheaper(n, finals[0]))
        note = ("Recommendation is on submitted numbers only. Old regime needs "
                "proofs for every deduction claimed.")
        if business_regime:
            note += " Using the confirmed business regime in force; the other total is hypothetical."
        elif business:
            note += " Business regime eligibility is unverified; this is only a numerical comparison."
        if belated_lock and o < n and not level:
            note += (" Old regime would be cheaper but is unavailable in a belated "
                     f"return ({section(inp, 'regime_election')}) - recommendation forced to new.")
        other = result["new"]["tax"].get("rebate_limit_alternative")
        reading_decides = bool(other and not (business_regime or belated_lock)
                               and cheaper(other["regime_total"], other.get("final_payable_or_refund"))
                               != cheaper(n, finals[0]))
        if level and n != o:
            note += " Both regimes settle to the same amount after the final rounding."
        elif savings != abs(n - o):
            note += (" The saving is the difference between the two amounts payable or refundable, "
                     f"each rounded to ten rupees ({section(inp, 'round_tax')}).")
        if reading_decides:
            note += (" The two readings of the rebate limit point to different regimes: "
                     f"on the other reading the new-regime total is {other['regime_total']:,}"
                     + ("; its instalment interest needs verification." if other.get("unverified") else "."))
        result["comparison"] = {
            "new_total": n, "old_total": o,
            "recommended_regime": better,
            "savings": savings,
            "eligibility_locked": bool(business_regime or belated_lock),
            "conditional": bool(result.get("verification_required")) or reading_decides or any(
                result[rk].get("input_verification_required") for rk in regimes),
            "note": note,
        }
        if reading_decides:
            result["comparison"]["rebate_reading_decides"] = True
    return result


def compute_advance_plan(comp, inp, rules):
    as_of = date.fromisoformat(inp["as_of_date"])
    taxes = inp.get("taxes_paid") or {}
    expected = inp.get("expected_tax_credits", taxes)
    credits = _pos(expected.get("tds")) + _pos(expected.get("tcs"))
    net = _pos(comp["tax"]["net_tax_liability"] - credits)
    senior_exempt = (comp["age_category"] in ("senior", "super_senior")
                     and comp["heads"]["business_presumptive"] == 0)
    liable = net >= ADVANCE_TAX_MIN and not senior_exempt
    start, end = fy_dates(rules)
    payments = []
    for p in taxes.get("advance_tax", []):
        d = _parse_date(p.get("date"))
        if d is None or not start <= d <= as_of:
            raise ValueError("Advance-tax payments must be dated within the selected "
                             "financial_year and on or before as_of_date")
        payments.append((d, _pos(p.get("amount"))))
    if taxes.get("self_assessment"):
        raise ValueError("Self-assessment payments are not advance-tax payments; "
                         "omit them from advance-tax planning")
    paid = sum(a for _, a in payments)
    schedule = []
    if liable:
        for deadline, pct, _, _ in advance_schedule(
                rules, single_presumptive_instalment(inp)):
            # Amounts still to pay are rounded from the whole-rupee need, so the
            # last instalment and the annual balance cannot disagree by a rounding.
            need = net * pct
            paid_by = sum(a for d, a in payments if d <= deadline)
            schedule.append({"due_date": deadline.isoformat(),
                             "cumulative_percent": int(pct * 100),
                             "cumulative_required": _r10(need),
                             "paid_by_deadline": round(paid_by),
                             "shortfall_at_deadline": _r10(_pos(need - paid_by)),
                             "paid_to_date": round(paid),
                             "outstanding_now": _r10(_pos(need - paid)),
                             "deadline_passed": deadline < as_of})
    upcoming = next((s for s in schedule if not s["deadline_passed"] and s["outstanding_now"] > 0), None)
    next_payment = None
    if liable and _r10(_pos(net - paid)) > 0:
        next_payment = {"due_date": upcoming["due_date"] if upcoming else end.isoformat(),
                        "amount": upcoming["outstanding_now"] if upcoming else _r10(_pos(net - paid)),
                        "kind": "instalment" if upcoming else "year_end_top_up"}
    assumptions = ["Annual figures are user-approved estimates, not a filed return.",
                   "Expected TDS/TCS covers the full income year, not only credits seen today.",
                   "Payment targets exclude interest. Historical instalment interest is not "
                   "certified by this plan; capital-gain/dividend timing can affect it."]
    if "expected_tax_credits" not in inp:
        assumptions.append("No expected_tax_credits supplied: using only recorded TDS/TCS. "
                           "This can overstate advance tax if further withholding is expected.")
    return {"as_of_date": as_of.isoformat(), "annual_tax_liability": comp["tax"]["net_tax_liability"],
            "expected_tds_tcs": round(credits), "net_advance_tax_liability": round(net),
            "advance_tax_required": liable, "senior_exempt": senior_exempt,
            "advance_tax_paid": round(paid), "schedule": schedule,
            "next_payment": next_payment,
            "annual_remaining": _r10(_pos(net - paid)),
            "excess_advance_tax": _r10(_pos(paid - net)),
            "assumptions": assumptions}


def _fmt(n):
    """Indian digit grouping."""
    n = int(round(n))
    s, sign = str(abs(n)), "-" if n < 0 else ""
    if len(s) <= 3:
        return sign + s
    head, tail = s[:-3], s[-3:]
    parts = []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    if head:
        parts.insert(0, head)
    return sign + ",".join(parts + [tail])


def render_table(result):
    lines = []
    add = lines.append
    def amount(label, value):
        add(f"  {label:<46} {_fmt(value):>16}")
    year_label = f"TY {result['tax_year']}" if result["tax_year"] else f"AY {result['ay']}"
    add(f"Income-tax computation for FY {result['fy']} ({year_label})")
    add(result["act"])
    if result["purpose"] == "advance_tax":
        add("ADVANCE-TAX ESTIMATE - not a return or refund calculation")
    review = result.get("verification_required")
    if review:
        add("VERIFICATION REQUIRED (" + ", ".join(review["regimes"]).upper() + ")")
        add(review["message"])
        add(review["evidence"])
    add("=" * 64)
    for rk in ("new", "old"):
        if rk not in result:
            continue
        c = result[rk]
        t = c["tax"]
        add(f"\n[{rk.upper()} REGIME]")
        for check in c.get("input_verification_required", []):
            add("  INPUT VERIFICATION REQUIRED: " + check)
        if c.get("input_verification_required"):
            add("  Provisional figures: resolve these checks before filing or payment.")
        other = t.get("rebate_limit_alternative")
        if other:
            add(f"  REBATE LIMIT: Rs. {_fmt(other['net_tax_liability'])} when the limit is tested on "
                f"{other['limit_tested_on']} ({other['source']}). See the warnings.")
        amount("Gross total income", c['gross_total_income'])
        amount("Deductions", c['deductions_total'])
        amount("Total income", c['total_income'])
        amount("Tax on slab income", t['slab_tax'])
        for key, value in c["heads"]["house_property"]["capital_gains_setoff"].items():
            label = {"111a": "stcg", "112a": "equity_ltcg", "112": "other_ltcg"}[key]
            add(f"  House-property loss set off against {section({'financial_year': result['fy']}, label)} "
                f"capital gains: {_fmt(value)} (mirror this allocation in the return)")
        for s in t["special"]:
            amount(s['section'], s['tax'])
        if t["rebate_87a"]:
            amount(f"Rebate s.{result['sections']['rebate']}", -t['rebate_87a'])
        if t["marginal_relief_87a"]:
            amount("Rebate marginal relief", -t['marginal_relief_87a'])
        if t["surcharge"]:
            amount("Surcharge", t['surcharge'] - t['surcharge_marginal_relief'])
        amount("Cess (4%)", t['cess'])
        if t.get("relief_89"):
            amount("Salary-arrears relief", -t['relief_89'])
        amount("TOTAL TAX", t['net_tax_liability'])
        if "advance_tax" in c:
            plan = c["advance_tax"]
            amount("Expected annual TDS/TCS", plan['expected_tds_tcs'])
            amount("Annual advance-tax base", plan['net_advance_tax_liability'])
            amount("Advance tax already paid", plan['advance_tax_paid'])
            amount("Annual amount still unpaid", plan['annual_remaining'])
            if plan['excess_advance_tax']:
                amount("Advance tax above estimated annual balance", plan['excess_advance_tax'])
            for s in plan["schedule"]:
                amount(f"By {s['due_date']} ({s['cumulative_percent']}%)", s['cumulative_required'])
            if plan["next_payment"]:
                p = plan["next_payment"]
                amount(f"NEXT PAYMENT {p['due_date']} ({rk} regime)", p['amount'])
                add("  Payment type: " + ("Scheduled instalment (cumulative target)" if p['kind'] == "instalment"
                    else "Year-end top-up by 31 March (does not cure a missed 15 March instalment)"))
            elif plan["advance_tax_required"]:
                add("  Estimated annual advance tax is fully covered by recorded payments.")
            else:
                add("  No advance-tax instalment required on these estimates.")
                if plan['annual_remaining']:
                    add("  The unpaid annual balance remains for self-assessment; this is not an instalment demand.")
            for assumption in plan["assumptions"]:
                add("  - " + assumption)
            continue
        i = c["interest_and_fees"]
        labels = dict(zip(("234A", "234B", "234C", "234F"),
                          (result["sections"][s] for s in
                           ("late_interest", "advance_interest", "deferment_interest", "late_fee"))))
        for k in ("234A", "234B", "234C", "234F"):
            if i[k]:
                descriptions = {"234A": "Late-return interest", "234B": "Advance-tax shortfall interest",
                                "234C": "Instalment interest", "234F": "Late-filing fee"}
                amount(f"{descriptions[k]} s.{labels[k]}", i[k])
        amount("NET PAYABLE (-ve=refund)", i['final_payable_or_refund'])
        if i.get("late_fee_note"):
            add("  " + i["late_fee_note"])
    if "comparison" in result:
        cmp_ = result["comparison"]
        add("\n" + "=" * 64)
        if cmp_.get("rebate_reading_decides"):
            add("  PROVISIONAL COMPARISON: the two readings of the rebate limit point to different regimes.")
        elif cmp_.get("conditional"):
            add("  PROVISIONAL COMPARISON: resolve input verification before choosing a regime.")
        elif cmp_.get("eligibility_locked"):
            add(f"  APPLICABLE: {cmp_['recommended_regime'].upper()} regime (eligibility constraint)")
        else:
            add(f"  RECOMMENDED: {cmp_['recommended_regime'].upper()} regime "
                f"(saves Rs. {_fmt(cmp_['savings'])})")
        add(f"  New: {_fmt(cmp_['new_total'])}   Old: {_fmt(cmp_['old_total'])}")
        add("  " + cmp_["note"])
    if result["purpose"] == "advance_tax" and "comparison" in result:
        add("\nChoose ONE payment plan after confirming the regime you can legally use.")
        add("A cheaper comparison does not establish eligibility to switch regimes.")
    warn = set(result.get("new", {}).get("warnings", []) + result.get("old", {}).get("warnings", []))
    if review:
        warn.discard(review["message"])
    if warn:
        add("\nNotes:")
        for w in sorted(warn):
            add(f"  - {w}")
    return "\n".join(lines)


def main(argv):
    if len(argv) < 2 or argv[1] in ("-h", "--help"):
        print(__doc__)
        return 0
    try:
        raw = sys.stdin.read() if argv[1] == "-" else open(argv[1]).read()
    except OSError as e:
        print(f"ERROR: cannot read input file: {e}", file=sys.stderr)
        return 2
    try:
        inp = json.loads(raw)
    except json.JSONDecodeError as e:
        print(f"ERROR: input is not valid JSON: {e}", file=sys.stderr)
        return 2
    if not isinstance(inp, dict):
        print("ERROR: input must be a JSON object - see references/input-schema.md",
              file=sys.stderr)
        return 2
    try:
        result = compute(inp)
    except (TypeError, ValueError, KeyError, AttributeError) as e:
        print(f"ERROR: bad value in income.json ({e}) - run validate_income.py "
              "on this file first; it pinpoints the field.", file=sys.stderr)
        return 2
    if "--json" in argv:
        print(json.dumps(result, indent=2))
    else:
        print(render_table(result))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
