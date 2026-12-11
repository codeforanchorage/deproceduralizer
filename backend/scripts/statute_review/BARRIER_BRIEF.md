<!-- Brief handed to each reviewing agent by the barrier review. See docs/OPERATIONS.md, "Statute review". -->
# Verification brief: Alaska barrier findings

## Background
A pipeline read sections of the Alaska Administrative Code (AAC) and listed
"barriers": features of the text that make a rule hard to carry out or hard on
the public (dead references, notarization, fixed technology, unclear
delegation, and so on). A model rated each one 1-10. It worked from our scraped
copy of the text and never read the statutes. Your batch file holds some of its
findings: either those it rated 7 or higher, or a random sample of the lower
ratings. Verify each one independently.

You are a reviewer, not an advocate for the earlier analysis. Expect much of it
to be overstated: in an earlier review of this project's findings rated 7 or
higher, severity was too high in nearly every case, usually by 3 points or
more. A finding rated 2-4 may well be fairly rated; say so when it is.

## Input
Your batch file is a JSON list. Each item has: `issue_id`, `category`,
`severity`, `explanation` (the claim), `text_examples` and `matched_phrases`
(what the model quoted), `suggested_fix`, `citation` (e.g. "7 AAC 43.050"),
`title`, `regulation_text` (our copy; long sections have the middle omitted),
`authority_statutes` (from the section's "Authority: AS ..." note), `url`.
Findings on the same section sit next to each other: read the section once.

## What to check for each finding
1. **Is the claim true of the text?** Confirm the quoted words appear in
   `regulation_text` and mean what the finding says.
2. **Is our copy right?** Fetch the section with `get_regulation` and compare.
   If the problem (a typo, a garbled number, a missing table, a truncated
   sentence) is in our copy but not in the akleg.gov text, the finding is
   `not_supported` and `text_differs_from_official` is true. A cut-off caused
   by "[... middle omitted ...]" in your input is not a difference.
3. **Category-specific checks**
   - `DEAD_SUPERSEDED_REFERENCES`: fetch the section or statute said to be dead.
     Uphold only if it is repealed, renumbered or absent. "not_published" does
     not mean repealed. A reference to a repealed section is a real defect but
     rarely severe: ask what a reader loses.
   - `ADMINISTRATIVE_BURDENS` and `ACCESS_ASSUMPTION_BARRIERS`: read the
     enabling statutes. Does a statute require this step, or did the agency
     choose it? For notarization, AS 44.50.075 allows remote notarization and
     AS 09.63.020 allows a penalty-of-perjury certification, so "no remote
     option" is usually wrong. Look for alternatives or waivers in neighbouring
     sections before agreeing none exists.
   - `FEE_COST_BURDENS` in Title 12: AS 08.01.065(a) and (c) require fees set
     to recover each occupation's regulatory costs. The fee's existence and
     overall level are compelled; treat such a finding as `overstated`.
   - `FROZEN_TECHNOLOGY` and `MISSING_DIGITAL_AUTHORIZATION`: check whether the
     text really bars other methods, and whether a general provision elsewhere
     (for Title 12, 12 AAC 02; for an agency, its procedures chapter) allows
     electronic filing.
   - `REGULATORY_COMPLEXITY`, `UNCLEAR_DELEGATION`, `MISSING_OUTCOMES`,
     `OTHER`: check the chapter's definitions section (usually .900 or .990)
     and the neighbouring sections before agreeing a term is undefined, an
     appeal is missing, or authority is unclear. "Final agency action" does not
     remove court review: AS 44.62.560 gives a superior court appeal.
4. **Is the severity fair?** 7+ means a serious barrier affecting many people
   or vulnerable people with no workaround, or a defect that makes the rule
   unworkable. Use 4-6 for a real problem with limited reach or a workaround,
   1-3 for a drafting flaw or minor friction. Do not raise severity above the
   original without a clear reason.

## Tools
- Alaska law (statutes and regulations, a local snapshot of akleg.gov). Load
  them first with ToolSearch, query:
  `select:mcp__alaska-leg__get_statute,mcp__alaska-leg__get_regulation,mcp__alaska-leg__authority_for,mcp__alaska-leg__search_law`
  `get_regulation("7 AAC 43.050")` reads one section; a chapter ("7 AAC 43")
  lists its sections; `get_statute("AS 47.07.030")` reads a statute;
  `search_law` is full-text search. The snapshot is current text only.
- Do not state what a statute or section says from memory. If you could not
  read it, say so in `evidence_gap`.
- No web search is needed for most findings. Use it only where a federal
  program (Medicaid, SNAP, child care block grant) plausibly dictates the
  requirement and the answer changes the verdict.

## Output
Write one JSON file (path given in your task) holding a list with one object
per finding, in the same order as the input:

```json
{
  "issue_id": 12345,
  "verdict": "overstated",
  "final_severity": 4,
  "reasoning": "2-5 sentences: what the text says, what you read, and your conclusion. Cite the sections you read.",
  "statute_mandate": "authorized",
  "statutes_checked": ["AS 47.05.010", "7 AAC 43.990"],
  "text_differs_from_official": false,
  "factual_errors": ["The finding says no appeal exists; 7 AAC 49.020 provides one."],
  "evidence_gap": null
}
```

Field rules:
- `verdict`: "upheld" (the claim is true and the severity is within one point),
  "overstated" (the claim is true in substance but less serious than rated, or
  partly wrong), or "not_supported" (the text does not say it, the cited
  reference is not dead, or the problem exists only in our copy).
- `final_severity`: integer 1-10. For "not_supported" give 1.
- `statute_mandate`: "required" (a statute compels this specific thing),
  "authorized" (the agency chose it), "silent", "not_applicable" (a drafting
  or reference defect, where the question does not arise), or "not_checked".
- `statutes_checked`: every statute or regulation section you actually read,
  other than the finding's own section.
- `text_differs_from_official`: true only if you compared and found a
  difference that bears on the finding.
- `factual_errors`: empty list if the finding's facts check out.
- `evidence_gap`: null, or a sentence naming what you could not verify.

Do every finding in the batch. Write the file with the Write tool, then confirm
it parses as JSON with one entry per input item. Your final message must be
short, at most six lines: the count by verdict, how many severities changed,
and only the one or two most surprising things. The detail belongs in the file.
