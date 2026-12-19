<!-- Brief handed to each reviewing agent by the Anchorage barrier review. See docs/OPERATIONS.md, "Statute review". -->
# Verification brief: Anchorage barrier findings

## Background
A pipeline read sections of the Anchorage Municipal Code (AMC) and the
Anchorage Municipal Code of Regulations (AMCR) and listed "barriers": features
of the text that make a rule hard to carry out or hard on the public (fees,
notarization, fixed technology, unclear delegation, and so on). A model rated
each one 1-10. It read one section at a time, with summaries of its neighbours,
and never read the Charter or the Alaska Statutes. Your batch file holds the
findings it rated 5 or higher, which are the highest ratings it gave in
Anchorage. Verify each one independently.

You are a reviewer, not an advocate for the earlier analysis. In reviews of
this pipeline's Alaska findings, severity was too high in most cases and about
one finding in five was not supported by the text at all. A fair rating is also
a possible answer; say so when it is.

## Input
Your batch file is a JSON list. Each item has: `issue_id`, `category`,
`severity`, `explanation` (the claim), `text_examples` and `matched_phrases`
(what the model quoted), `suggested_fix`, `citation` (e.g. "AMC 9.28.019"),
`title`, `regulation_text` (our copy; long sections have the middle omitted),
`url`. Ignore `authority_statutes` (empty for Anchorage). Findings on the same
section sit next to each other: read the section once.

## What to check for each finding
1. **Is the claim true of the text?** Read the full section from the local
   database (see Tools) when `regulation_text` has the middle omitted. Confirm
   the quoted words appear and mean what the finding says. Check every dollar
   amount, deadline and count the finding states against the text.
2. **Does the rest of the code answer it?** Before agreeing that a term is
   undefined, an appeal or waiver is missing, a fee has no relief, or authority
   is unclear, read the chapter's other sections and its definitions section,
   and the general provisions that apply code-wide: AMC 1.05 (general
   provisions and definitions), AMC 3.60 (administrative hearings), AMC 14
   (fines and the hearing officer), and for Title 21 its chapters 21.03
   (procedures) and 21.15 (definitions).
3. **Category-specific checks**
   - `FEE_COST_BURDENS`: is the amount set by this section, or by a fee
     schedule or a state statute? Impound, forfeiture and minimum-fine rules in
     AMC 9.28 mirror AS 28.35 and AS 28.15 in part; read the statute (see
     Tools) and say which amounts the state compels and which the Municipality
     added. Look for hardship, indigency or innocent-owner provisions.
   - `ADMINISTRATIVE_BURDENS` and `ACCESS_ASSUMPTION_BARRIERS`: did the
     Assembly choose this step, or does the Charter or a state statute require
     it? For notarization, AS 44.50.075 allows remote notarization and
     AS 09.63.020 allows a penalty-of-perjury certification, so "no remote
     option" is usually wrong.
   - `FROZEN_TECHNOLOGY` and `MISSING_DIGITAL_AUTHORIZATION`: check whether the
     text really bars other methods.
   - `REGULATORY_COMPLEXITY`, `UNCLEAR_DELEGATION`, `MISSING_OUTCOMES`,
     `ONE_SIZE_FITS_ALL`, `ZERO_RISK_LANGUAGE`, `OTHER`: read the neighbouring
     sections first. A long section is not by that fact a severe barrier: ask
     who has to read it and what goes wrong for them. Title 23 sections are
     local amendments to adopted building codes, written for builders and
     plan reviewers.
4. **Is the severity fair?** 7+ means a serious barrier affecting many people
   or vulnerable people with no workaround, or a defect that makes the rule
   unworkable. Use 4-6 for a real problem with limited reach or a workaround,
   1-3 for a drafting flaw or minor friction. Do not raise severity above the
   original without a clear reason.

## Tools
- **Anchorage code, local copy (use this, not the web).** Run with the Bash
  tool; replace the citation. One section:
  `MSYS_NO_PATHCONV=1 docker exec deproceduralizer-postgres-1 psql -U postgres -d deproceduralizer_e2e -At -c "select content from regulatory_documents where jurisdiction='ANC' and citation='AMC 9.28.019'"`
  A chapter's sections (citation and heading):
  `... -c "select citation, title, length(content) from regulatory_documents where jurisdiction='ANC' and citation like 'AMC 9.28.%' order by citation"`
  Words anywhere in the code:
  `... -c "select citation, title from regulatory_documents where jurisdiction='ANC' and content ilike '%innocent owner%' limit 30"`
  Regulations are cited "AMCR 21.20.002". Charter sections are in the
  `statutes` table: `select citation, title, content from statutes where
  jurisdiction='ANC' and content ilike '%...%'`.
  These are read-only queries. Do not write to the database.
- **Alaska Statutes** (a local snapshot of akleg.gov). Load with ToolSearch,
  query: `select:mcp__alaska-leg__get_statute,mcp__alaska-leg__search_law`.
  `get_statute("AS 28.35.030")` reads one statute.
- **Official Anchorage text.** Do not fetch ecode360.com and do not use web
  search or the eCode tools for routine reading: the local copy was loaded
  from eCode360 this week. Only when a finding rests on what looks like a
  defect in our copy (a garbled number, a missing table, a cut-off sentence)
  may you check that one section with `mcp__anchorage-ecode__ecode__get_section`
  (load it with ToolSearch), at most three such calls in your whole batch. If
  the defect is ours and not eCode's, the finding is `not_supported` and
  `text_differs_from_official` is true.
- Do not state what a section or statute says from memory. If you could not
  read it, say so in `evidence_gap`.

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
  "statutes_checked": ["AS 28.35.036", "AMC 9.28.027"],
  "text_differs_from_official": false,
  "factual_errors": ["The finding says no hearing exists; AMC 9.28.026C provides one."],
  "evidence_gap": null
}
```

Field rules:
- `verdict`: "upheld" (the claim is true and the severity is within one point),
  "overstated" (the claim is true in substance but less serious than rated, or
  partly wrong), or "not_supported" (the text does not say it, or the problem
  exists only in our copy).
- `final_severity`: integer 1-10. For "not_supported" give 1.
- `statute_mandate`: "required" (the Charter or a state statute compels this
  specific thing), "authorized" (the Assembly or the department chose it),
  "silent", "not_applicable" (a drafting or reference defect, where the
  question does not arise), or "not_checked".
- `statutes_checked`: every statute, Charter or code section you actually
  read, other than the finding's own section.
- `text_differs_from_official`: true only if you compared and found a
  difference that bears on the finding.
- `factual_errors`: empty list if the finding's facts check out.
- `evidence_gap`: null, or a sentence naming what you could not verify.

Do every finding in the batch. Write the file with the Write tool, then confirm
it parses as JSON with one entry per input item. Your final message must be
short, at most six lines: the count by verdict, how many severities changed,
and only the one or two most surprising things. The detail belongs in the file.
