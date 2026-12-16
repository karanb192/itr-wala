"""Supported income years and their statutory dates, independent of the clock."""

import re
import math
from datetime import date


YEARS = {
    "2025-26": {
        "fy": "2025-26", "ay": "2026-27", "tax_year": None,
        "act": "Income-tax Act, 1961", "start_year": 2025,
        "sections": {"rebate": "87A", "regime": "115BAC", "return": "139",
                     "advance_tax": "211", "late_interest": "234A",
                     "advance_interest": "234B", "deferment_interest": "234C",
                     "late_fee": "234F", "round_income": "288A", "round_tax": "288B"},
        # Last day the department's AY 2026-27 return utility counts a payment
        # towards each instalment. 15 June 2025 and 15 March 2026 were Sundays.
        "instalment_cutoffs": (date(2025, 6, 16), date(2025, 9, 20),
                               date(2025, 12, 15), date(2026, 3, 16)),
        # Rule 12AB(iii): TDS plus TCS at which a return is mandatory whatever
        # the income. The higher figure is for residents aged 60 or more.
        "tds_filing_trigger": {"regular": 25_000, "senior": 50_000, "super_senior": 50_000},
        # The department's AY 2026-27 return utilities leave special-rate
        # income out of the new-regime rebate limit; the section says "total
        # income". This year leads with the utilities' test and reports the
        # tax on the other reading beside it (docs/rebate-correction.md).
        "rebate_limit_test": "slab_income",
        "rebate_limit_sources": {
            "slab_income": "the department's AY 2026-27 return utilities",
            "total_income": "the wording of s.87A"},
        "rebate_limit_caution": ("No court has decided between the two and the department can "
                                 "reprocess a return, so keep the higher figure in view before "
                                 "filing or paying."),
    },
    "2026-27": {
        "fy": "2026-27", "ay": None, "tax_year": "2026-27",
        "act": "Income-tax Act, 2025", "start_year": 2026,
        # No return utility exists for this tax year, so estimates keep the
        # wording of the section, which gives the higher tax.
        "rebate_limit_test": "total_income",
        "rebate_limit_sources": {
            "total_income": "the wording of s.156(2)",
            "slab_income": "the department's return utilities for the year before"},
        "rebate_limit_caution": ("This estimate keeps the higher figure; no return utility "
                                 "exists yet for this tax year."),
        "sections": {"rebate": "156", "regime": "202", "return": "263",
                     "advance_tax": "408", "late_interest": "423",
                     "advance_interest": "424", "deferment_interest": "425",
                     "late_fee": "428(a)", "round_income": "516", "round_tax": "516"},
    },
}

REFERENCES = {
    "2025-26": {
        "professional_tax": "16(iii)", "home_loan_cap": "24(b)",
        "home_loan": "24(b)", "rental_deduction": "23(1), proviso", "self_occupied_limit": "23(4)",
        "hp_loss_cap": "71(3A)", "loss_setoff": "71", "family_pension": "57(iia)",
        "employer_nps": "80CCD(2)", "savings": "80C", "property_cap": "112(1)(a), second proviso",
        "stcg": "111A", "equity_ltcg": "112A", "other_ltcg": "112",
        "vda": "115BBH", "winnings": "115BB/115BBJ", "salary_relief": "89",
        "senior_exemption": "207(2)", "advance_credits": "209", "belated": "139(4)",
        "regime_election": "115BAC(6)", "on_time_return": "139(1)",
        "self_assessment": "140A(1), Explanation", "minor_child": "10(32)",
    },
    "2026-27": {
        "professional_tax": "19(1), Table 1", "home_loan_cap": "22(2)",
        "home_loan": "22(1)(b)", "rental_deduction": "21(3)", "self_occupied_limit": "21(7)",
        "hp_loss_cap": "109(1)(b)", "loss_setoff": "109", "family_pension": "93(1)(d)",
        "employer_nps": "124(1)/(2)", "savings": "123", "property_cap": "197(3)",
        "stcg": "196", "equity_ltcg": "198", "other_ltcg": "197",
        "vda": "194(1), Table 4", "winnings": "194(1), Tables 1/5", "salary_relief": "157",
        "senior_exemption": "403(3)", "advance_credits": "405", "belated": "263(4)",
        "regime_election": "202(4)", "on_time_return": "263(1)",
        "self_assessment": "266(3)", "minor_child": "11 (Schedule III, Sl. No. 17)",
    },
}


CAPITAL_GAIN_FIELDS = ("stcg_111a", "ltcg_112a", "ltcg_other", "stcg_slab", "vda")
OTHER_SOURCE_FIELDS = ("savings_interest", "fd_interest", "dividends", "family_pension",
                       "winnings", "other")


def section(inp, name):
    rules = year_rules(inp)
    return "s." + (rules["sections"].get(name) or REFERENCES[rules["fy"]][name])


def year_rules(inp):
    fy = inp.get("financial_year", "2025-26")
    if not isinstance(fy, str) or fy not in YEARS:
        raise ValueError("financial_year must be '2025-26' or '2026-27'; "
                         "other years are not supported")
    return YEARS[fy]


def fy_dates(rules):
    y = rules["start_year"]
    return date(y, 4, 1), date(y + 1, 3, 31)


def return_due_date(rules, business=False):
    return date(rules["start_year"] + 1, 8 if business else 7, 31)


def advance_schedule(rules, presumptive=False, as_charged=False):
    """Statutory instalment dates for planning. as_charged gives the last day a
    payment counts when interest on a filed return is worked out."""
    y = rules["start_year"]
    june, september, december, march = (
        rules.get("instalment_cutoffs") if as_charged and rules.get("instalment_cutoffs")
        else (date(y, 6, 15), date(y, 9, 15), date(y, 12, 15), date(y + 1, 3, 15)))
    if presumptive:
        return [(march, 1.00, 1, None)]
    return [(june, 0.15, 3, 0.12), (september, 0.45, 3, 0.36),
            (december, 0.75, 3, None), (march, 1.00, 1, None)]


def effective_filing_date(inp, today=None):
    return date.fromisoformat(inp["filing_date"]) if inp.get("filing_date") else (today or date.today())


def single_presumptive_instalment(inp):
    income = inp.get("income", {})
    business = income.get("business_presumptive_income", 0)
    if not isinstance(business, (int, float)) or isinstance(business, bool) or not math.isfinite(business) or business <= 0:
        return False
    if "presumptive_section" in income:
        return income["presumptive_section"] in ("44AD", "44ADA")
    # Legacy FY 2025-26 files defined this field as eligible 44AD/44ADA income.
    # Named fields only: a record added beside them must not be summed as income.
    gains, other = income.get("capital_gains", {}), income.get("other_sources", {})
    other_income = (income.get("salary", {}).get("gross", 0)
                    + sum(gains.get(k, 0) for k in CAPITAL_GAIN_FIELDS)
                    + sum(other.get(k, 0) for k in OTHER_SOURCE_FIELDS)
                    + sum(p.get("rent_received", 0) for p in income.get("house_property", [])))
    return inp.get("financial_year", "2025-26") == "2025-26" and other_income == 0


def context_errors(inp, today=None):
    errors = []
    income = inp.get("income")
    if isinstance(income, dict):
        salary = income.get("salary")
        if isinstance(salary, dict) and "employer_type" in salary:
            if salary["employer_type"] not in ("government", "other"):
                errors.append("income.salary.employer_type must be 'government' or 'other'")
        if "business_regime" in inp:
            business = income.get("business_presumptive_income", 0)
            if (not isinstance(business, (int, float)) or isinstance(business, bool)
                    or not math.isfinite(business) or business <= 0):
                errors.append("business_regime requires positive business_presumptive_income")
    elif "business_regime" in inp:
        errors.append("business_regime requires positive business_presumptive_income")
    if "business_regime" in inp and inp["business_regime"] not in ("old", "new"):
        errors.append("business_regime must be 'old' or 'new', confirmed from election history")
    try:
        rules = year_rules(inp)
    except ValueError as e:
        return [str(e)]
    purpose = inp.get("purpose", "return")
    if purpose not in ("return", "advance_tax"):
        return ["purpose must be 'return' or 'advance_tax'"]
    income = inp.get("income")
    if isinstance(income, dict) and "presumptive_section" in income:
        if income["presumptive_section"] not in ("44AD", "44ADA"):
            errors.append("income.presumptive_section: must be '44AD' or '44ADA' (stable identifiers for both years); 44AE is unsupported")
        else:
            business = income.get("business_presumptive_income", 0)
            if not isinstance(business, (int, float)) or isinstance(business, bool) or not math.isfinite(business) or business <= 0:
                errors.append("income.presumptive_section: requires positive business_presumptive_income; omit the section for salary-only or other non-business income")
    errors.extend(_minor_child_interest(inp))
    if purpose == "advance_tax":
        if "financial_year" not in inp:
            errors.append("financial_year is required for advance-tax planning")
        raw = inp.get("as_of_date")
        if not isinstance(raw, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
            errors.append("as_of_date is required as YYYY-MM-DD for advance-tax planning")
        else:
            try:
                as_of = date.fromisoformat(raw)
                start, end = fy_dates(rules)
                if not start <= as_of <= end:
                    errors.append("as_of_date must be within the selected financial_year")
            except ValueError:
                errors.append("as_of_date must be a real YYYY-MM-DD date")
        for field in ("due_date", "filing_date", "filing_required"):
            if field in inp:
                errors.append(field + " is a return field; omit it for advance-tax planning")
    else:
        for field in ("as_of_date", "expected_tax_credits"):
            if field in inp:
                errors.append(field + " is only allowed with purpose 'advance_tax'")
        if not isinstance(inp.get("filing_required", False), bool):
            errors.append("filing_required: must be true or false")
        for field in ("due_date", "filing_date"):
            raw = inp.get(field)
            prefix = field + ": "
            if raw is None:
                if field != "filing_date":
                    continue
                raw = (today or date.today()).isoformat()
                prefix = f"filing_date not provided; defaulted to today ({raw}): "
            if not isinstance(raw, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
                errors.append(field + ": must be YYYY-MM-DD")
                continue
            try:
                d = date.fromisoformat(raw)
                if d <= fy_dates(rules)[1]:
                    errors.append(prefix + "must be after the selected income year; "
                                  "use purpose 'advance_tax' for current-year estimates")
                elif field == "due_date" and d > date(rules["start_year"] + 2, 3, 31):
                    errors.append("due_date: does not belong to the selected income year")
                elif field == "filing_date" and d > date(rules["start_year"] + 1, 12, 31):
                    errors.append(prefix + "the normal belated-return window has closed; "
                                  "an updated return may be available, but this workflow does not support it")
            except ValueError:
                errors.append(field + ": must be a real YYYY-MM-DD date")
        errors.extend(_payments_outside_return(inp, rules, today))
        errors.extend(_salary_without_gross(inp))
    return errors


def _minor_child_interest(inp):
    """Each entry is one child's share of interest already in other_sources."""
    income = inp.get("income") if isinstance(inp.get("income"), dict) else {}
    children = income.get("minor_child_interest", [])
    name = "income.minor_child_interest"
    keys = ("savings_interest", "fd_interest")
    if not isinstance(children, list) or not all(
            isinstance(c, dict) and c and set(c) <= set(keys) for c in children):
        return [f"{name}: must be a list with one object per child, holding savings_interest and/or fd_interest"]
    amounts = [v for c in children for v in c.values()]
    if not all(isinstance(v, (int, float)) and not isinstance(v, bool)
               and math.isfinite(v) and v >= 0 for v in amounts):
        return [f"{name}: amounts must be finite, non-negative numbers"]
    total = income.get("other_sources") if isinstance(income.get("other_sources"), dict) else {}
    errors = []
    for key in keys:
        parent = total.get(key) or 0
        if (isinstance(parent, (int, float))
                and sum(c.get(key, 0) for c in children) > parent + 0.005):
            errors.append(f"{name}: the children's {key} exceeds other_sources.{key}. That field must hold "
                          "the full total, the children's interest included")
    return errors


def _salary_without_gross(inp):
    """Form 16 figures with no salary, or a zero one, would tax it as zero."""
    income = inp.get("income")
    salary = income.get("salary") if isinstance(income, dict) else None
    salary = salary if isinstance(salary, dict) else {}
    totals = inp.get("source_totals")
    totals = totals if isinstance(totals, dict) else {}
    gross = salary.get("gross")
    if gross is not None and not (isinstance(gross, (int, float)) and gross == 0):
        return []
    seen = [salary.get(k) for k in ("form16_17_1", "form16_17_2", "form16_17_3")]
    seen += [totals.get("form16_gross_salary"), totals.get("form16_total_tds")]
    if any(isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0 for v in seen):
        return ["income.salary.gross is missing or zero although Form 16 figures are present. "
                "Enter the Form 16 gross salary, 17(1)+17(2)+17(3); without it the salary "
                "is taxed as zero"]
    return []


def _iso_date(raw):
    if not isinstance(raw, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
        return None
    try:
        return date.fromisoformat(raw)
    except ValueError:
        return None


def _payments_outside_return(inp, rules, today=None):
    """A return claims tax paid from the start of its year to its filing day."""
    if inp.get("filing_date") is not None:
        filing = _iso_date(inp["filing_date"])
        label = f"filing_date {filing}"
    else:
        filing = today or date.today()
        label = f"today ({filing}), the default filing_date"
    taxes = inp.get("taxes_paid")
    if filing is None or not isinstance(taxes, dict):
        return []
    errors = []
    for field in ("advance_tax", "self_assessment"):
        rows = taxes.get(field)
        for i, row in enumerate(rows if isinstance(rows, list) else []):
            paid = _iso_date(row.get("date")) if isinstance(row, dict) else None
            if paid and paid < fy_dates(rules)[0]:
                errors.append(f"taxes_paid.{field}[{i}].date {paid}: before FY {rules['fy']} "
                              "began. A challan for another year cannot be claimed in this return")
            elif paid and paid > filing:
                errors.append(f"taxes_paid.{field}[{i}].date {paid}: after {label}. A return "
                              "can claim only tax paid on or before the day it is filed; "
                              "remove the payment or correct filing_date")
    return errors
