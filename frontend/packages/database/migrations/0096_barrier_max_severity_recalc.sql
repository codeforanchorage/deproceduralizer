-- Keep barrier_analyses.max_severity and num_categories_found in step with the findings.
--
-- The pipeline writes both when it stores an analysis, but nothing updated them when a
-- finding's severity changed afterwards (statute reviews, carried-over reviews, a
-- reviewer's edit) or when a finding was added or removed. The Burden Index reads
-- max_severity for its "Max Sev" label and severity filter, so it showed ratings that no
-- finding still had. The burden trigger already runs on every change to barrier_issues;
-- it now sets these two columns as well.

BEGIN;

CREATE OR REPLACE FUNCTION public.recalculate_barrier_burden() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
DECLARE
  target_analysis_id BIGINT;
  new_composite REAL;
  new_cluster_count INTEGER;
  new_max_severity INTEGER;
  new_category_count INTEGER;
BEGIN
  -- Determine which analysis_id to recalculate
  IF TG_OP = 'DELETE' THEN
    target_analysis_id := OLD.analysis_id;
  ELSE
    target_analysis_id := NEW.analysis_id;
  END IF;

  -- Recalculate from all issues for this analysis
  SELECT
    COALESCE(SUM(severity * confidence), 0),
    COUNT(DISTINCT category) FILTER (
      WHERE category IN (
        'ADMINISTRATIVE_BURDENS',
        'MANDATED_STEPS_NOT_OUTCOMES',
        'REGULATORY_COMPLEXITY',
        'ONE_SIZE_FITS_ALL',
        'CASCADE_OF_RIGIDITY',
        'UNFUNDED_MANDATE'
      )
    ),
    COALESCE(MAX(severity), 0),
    COUNT(*)
  INTO new_composite, new_cluster_count, new_max_severity, new_category_count
  FROM barrier_issues
  WHERE analysis_id = target_analysis_id;

  UPDATE barrier_analyses
  SET
    composite_burden = new_composite,
    structural_cluster_count = new_cluster_count,
    adjusted_burden = new_composite * (1 + 0.1 * new_cluster_count),
    max_severity = new_max_severity,
    num_categories_found = new_category_count
  WHERE id = target_analysis_id;

  RETURN COALESCE(NEW, OLD);
END;
$$;

-- Backfill analyses whose stored values no longer match their findings.
WITH actual AS (
  SELECT analysis_id, MAX(severity) AS max_severity, COUNT(*) AS category_count
  FROM barrier_issues
  GROUP BY analysis_id
)
UPDATE barrier_analyses ja
SET max_severity = a.max_severity,
    num_categories_found = a.category_count
FROM actual a
WHERE ja.id = a.analysis_id
  AND (ja.max_severity IS DISTINCT FROM a.max_severity
       OR ja.num_categories_found IS DISTINCT FROM a.category_count);

COMMIT;
