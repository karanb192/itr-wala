# Contributing

Thanks for wanting to make Indian tax filing less painful. Contributions of every size are welcome, from a typo in a portal note to next year's rate tables. A few rules keep this tool trustworthy; everything else is fair game.

## Ground rules

1. **The engine stays deterministic and dependency-free.** `tax_engine.py` and `validate_income.py` are stdlib-only Python 3.9+. No pip installs, ever. That is what lets anyone run them anywhere and read every line.
2. **Every rupee change ships with a test.** If your PR changes any computed figure, add a golden test to `test_tax_engine.py` with the expected value derived by hand from the statute, and cite the section plus a source link in the PR description. The test comes from the law, never from the engine's own output.
3. **The LLM never does arithmetic.** Everything in `SKILL.md` and `references/` must keep computation inside the scripts. If you find prose that invites the model to calculate anything itself, that is a bug worth an issue on its own.
4. **No real tax data, anywhere.** No real PAN, Aadhaar, names, or figures from an actual return in issues, PRs, or test fixtures. Start from `skills/itr-wala/assets/example-income.json` and change only what you need. The validator rejects PAN-shaped and Aadhaar-shaped strings by design; do not work around it.
5. **The installer defaults to its own repo.** `DEFAULT_REPO` in `install.sh` and `install.ps1` must name the repository the script lives in - every copy points it at itself. An installer defaulting to a repo its operator does not control means every install silently re-trusts code nobody reviewed, which defeats the point of a tool this auditable. Its *value* is the one line that legitimately differs between any two copies of this project; everything else (`ITR_WALA_REF`, `ITR_WALA_NO_FETCH`, `ITR_WALA_REPO`, the scope flags) must stay generic, so the mechanism merges cleanly in any direction. Resist adding knobs that only make sense downstream of somewhere - "install the *other* repo's version" is already `ITR_WALA_REPO=<url>`.

## Running the tests

From the repo root:

```bash
python3 skills/itr-wala/scripts/test_tax_engine.py        # golden tests, hand-derived expected values
python3 skills/itr-wala/scripts/test_validate_income.py   # input validator suite
python3 skills/itr-wala/scripts/test_extraction.py
python3 -m unittest discover -s tests -p 'test_star_invitation.py'
for fy in 2025-26 2026-27; do
  for purpose in return advance_tax; do
    python3 skills/itr-wala/scripts/fuzz_engine.py --cases 3000 --seed 42 --financial-year "$fy" --purpose "$purpose"
  done
done
```

All four unit suites and all four fuzzer combinations must pass. CI runs these on
Python 3.9 and 3.12, with 12,000 fuzz cases per version, on every push and PR.
The fuzzer pins the default filing clock to 20 July after the selected income year,
including cases with no filing date. Clock-boundary tests cover invalid contexts.
Its ninth invariant derives advance-tax targets and payments from input fields.
It also probes rejection of presumptive labels without income. Its eleventh invariant
checks that each payment after the year is reported once and splits exactly between charges,
tax still due and excess, and that
paying more on the same day never raises interest. Generated self-assessment payments are
never dated after the filing date, because the validator refuses those. The validator suite
runs a CLI case with a mocked 5 January 2027 clock; production has no clock override.
CI validates and computes both bundled example inputs after the suites.
Run `python3 tests/test_installer.py -v` to exercise installation and upgrades.
The installer matrix uses Windows PowerShell 5.1, PowerShell 7, Git Bash on Windows and macOS Bash.

### Manual check for savings deposits and the filing pack

Use a synthetic FY 2025-26 return for an ordinarily resident individual aged 40
in the new regime. Use ₹3 lakh of interest income, a 31 July 2026 due date,
filing on 28 December 2026, and no other filing conditions or tax credits
beyond those shown. Check the filing pack without submitting a return.

| Deposits in two savings accounts | TDS | Owns a foreign bank account | `filing_required` | Seventh proviso | Refund |
|---|---|---|---|---|---|
| ₹30,00,000 + ₹19,99,999 | ₹20,000 | No | false | No | ₹20,000 |
| ₹30,00,000 + ₹20,00,000 | ₹20,000 | No | true | Yes | ₹19,000 |
| ₹30,00,000 + ₹20,00,000 | ₹25,000 | No | true | Yes | ₹24,000 |
| ₹30,00,000 + ₹20,00,000 | ₹25,000 | Yes | true | No | ₹24,000 |

[Rule 12AB(iv)](https://wm.incometaxindia.gov.in/w/rule-12ab) counts deposits
across accounts. The engine receives only the flag for deposits. Check that
the pack records all three conditions in the last row. The foreign account
independently requires filing under [section 139(1)](https://www.incometaxindia.gov.in/w/section-139-59),
so the seventh-proviso answer changes while the [section 234F fee](https://wm.incometaxindia.gov.in/w/section-234f) stays the same.

## What help is most wanted

- **Wrong-rate or wrong-interest reports.** Top priority in season. Open an issue with a minimal `income.json` repro and what the figure should be, with the section of the Act.
- **Portal walkthrough fixes.** `references/portal-walkthrough.md` rots fastest because the e-filing portal changes without notice. Quote the file and line you are correcting.
- **Coverage gaps.** RSU/ESPP and Schedule FA, the s.112 property indexation option, revised returns. Check the README roadmap before starting something big, and open an issue first for anything that touches the engine.
- **Next year.** `tax_years.py` owns supported years, dates and legal references;
  `tax_engine.py` shares numerical rates only where the statutes agree. Update
  both, the reference docs and hand-derived tests together. Never silently reuse
  a previous year's labels or forms. FY 2025-26 and FY 2026-27 are supported;
  later years fail closed.

## Style

Match what is already there: plain Python, no type-annotation ceremony, comments only where the statute forces something non-obvious. Reference docs are written for an agent to read mid-filing, so keep them terse and factual.
