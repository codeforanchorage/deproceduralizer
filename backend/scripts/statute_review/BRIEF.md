<!-- Brief handed to each reviewing agent by the statute review. See docs/OPERATIONS.md, "Statute review". -->
# Verification brief: Alaska regulatory burden findings

## Background
A pipeline scanned the Alaska Administrative Code (AAC) for requirements that
burden the public (notarization, mail-only filing, fees with no waiver, and so
on). A model read each matching section and classified it "burdensome" with a
severity of 1-10. Nobody has checked those conclusions against the statutes.
Your batch file holds findings the pipeline rated burdensome. Your
job is to verify each one independently and say whether the conclusion holds.

You are a reviewer, not an advocate for the earlier analysis. Expect some of it
to be wrong: it never saw the statute text, and it tends to overstate severity.

## Input
Your batch file is a JSON list. Each item has: `analysis_id`, `issue_type`,
`citation` (e.g. "12 AAC 14.300"), `title`, `regulation_text` (the section; long
ones have the middle omitted), `authority_statutes` (the "Authority: AS ..." list
from the section's notes), `tier2_severity`, `tier2_reasoning`,
`verbatim_requirements`, `argument_for`, `argument_against`, `review_summary`.

## What to check for each finding
1. **Does the regulation say it?** Confirm the requirement appears in
   `regulation_text`, and that dollar amounts, deadlines and methods in
   `review_summary` match the text. If the middle was omitted and you need it,
   fetch the section. Note any figure that is wrong or not in the text.
2. **Is it the agency's choice or the legislature's?** Read the enabling
   statutes. Decide whether a statute requires this specific thing (the fee
   level, notarization, newspaper publication, the report), merely authorizes
   it, or is silent. For occupational licensing fees in Title 12, read
   AS 08.01.065: it bears directly on whether a board could lower or waive a fee.
   Look for waiver or hardship provisions elsewhere in the same chapter or
   statute before agreeing that none exists.
3. **Is there a federal mandate?** Only where the section or its subject
   plausibly implements a federal program (Medicaid, SNAP, EPA-delegated
   programs, federal highway or aviation rules). If so, check with a web search
   whether federal law requires this specific thing or leaves it to the state.
4. **Is the severity fair?** Severity 7+ means a serious barrier affecting many
   people or vulnerable people with no workaround. Lower it when the affected
   group is small or commercial, the amount is modest, an alternative exists, or
   a statute compels it. Do not raise it above the original without a clear reason.

## Lessons from the first Alaska review (522 findings, December 2026)
- Severity was overstated in nearly every finding, usually by 3 or more points.
- "No remote notarization option" was wrong almost everywhere: AS 44.50.075 allows
  remote notarization for any notarial act, and AS 09.63.020 allows a
  penalty-of-perjury certification when no notary is available.
- "Open for public inspection" is a duty on the agency, not an in-person-only
  rule for the public. Do not call it burdensome unless the text bars other access.
- **Title 12 licensing fees:** AS 08.01.065(a) and (c) require the department to
  charge fees and to set them so each occupation's total collections
  approximately equal its regulatory costs. Treat a complaint about a Title 12
  fee's existence, level or lack of waiver as "justified", `statute_mandate`
  "required", `state_has_discretion` true (only the fee structure is the
  department's choice, and a waiver must be recovered from the same occupation's
  other licensees). Fingerprint fees and back fees on reinstatement are separate
  questions: check their own statutes.
- A term called "undefined" is often defined in the chapter's definitions
  section (usually numbered .900 or .990). Check before agreeing.
- A "no waiver / no alternative / no appeal" claim is often wrong: look in the
  neighbouring sections and the statute.
- Quoted text is sometimes from a neighbouring section, not the cited one.
- If `regulation_text` is only a table of contents or `citation` is null, fetch
  the operative section yourself and note the missing citation.
- "May" and "up to" penalties are ceilings, not automatic amounts.
- Dollar-cost estimates in the summaries ("$500-$5,000") usually appear nowhere
  in the text: list them as unverified.

## Tools
- Alaska law (statutes and regulations, a local snapshot of akleg.gov). Load
  them first with ToolSearch, query:
  `select:mcp__alaska-leg__get_statute,mcp__alaska-leg__get_regulation,mcp__alaska-leg__authority_for,mcp__alaska-leg__search_law`
  `get_statute("AS 08.01.065")` reads one section; a chapter ("AS 08.65") lists
  its sections; `authority_for("12 AAC 14.300")` gives a regulation's enabling
  statutes; `search_law` is full-text search (useful for "waiver" within a
  chapter). A statute reported as "not_published" may still be in force: say so
  and do not treat it as repealed. The snapshot is current text only.
- WebSearch, for federal law and for whether Alaska already offers an online or
  electronic alternative in practice. Load with ToolSearch `select:WebSearch`.
  Use it sparingly: most findings need the statutes, not the web.
- Read the regulation and statute text you are given. Do not state what a
  statute says from memory; if you could not read it, say that.

## Output
Write one JSON file (path given in your task) holding a list with one object
per finding, in the same order as the input:

```json
{
  "analysis_id": 12345,
  "classification": "burdensome",
  "confidence": 0.8,
  "final_severity": 6,
  "severity_adjustment_reasoning": "One or two sentences on why the severity changed or stayed.",
  "reasoning": "3-6 sentences: what the regulation requires, what the statutes say, and your conclusion. Cite the statute sections you read.",
  "statute_mandate": "required",
  "statutes_checked": ["AS 08.01.065", "AS 08.65.100"],
  "federal_mandate_found": false,
  "state_has_discretion": true,
  "factual_errors": ["The summary says $2,800 but the text says $2,500."],
  "evidence_gap": null,
  "web_search_summary": "",
  "argument_for_regulation": "Best case for the rule as written, one or two sentences.",
  "argument_against_regulation": "Best case for changing it, one or two sentences."
}
```

Field rules:
- `classification`: "burdensome" (a real burden the agency could reduce),
  "justified" (the requirement is real but compelled by statute or federal law,
  or has a sound purpose with no lighter alternative), or "unrelated" (the text
  does not impose what the finding claims).
- `confidence`: 0.0-1.0. `final_severity`: integer 1-10, or null if unrelated.
- `statute_mandate`: "required" (a statute compels this specific requirement),
  "authorized" (statute permits it; the agency chose it), "silent", or
  "not_checked" (you could not read the statutes; explain in `evidence_gap`).
- `state_has_discretion`: true if the agency could change this by regulation
  alone, false if the legislature or federal government would have to act.
- `factual_errors`: empty list if the earlier summary's facts check out.
- `evidence_gap`: null, or a sentence naming what you could not verify.
- `web_search_summary`: empty string if you ran no web search.

Do every finding in the batch. Write the file with the Write tool, then confirm
it parses as JSON with one entry per input item. Your final message must be short, at most six lines: the count by
classification, how many severities changed, and only the one or two most
surprising things. The detail belongs in the file.
