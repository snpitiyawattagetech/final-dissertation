-- =============================================================================
-- Views: read-only query layer used by the analysis notebooks and the dashboard.
-- Re-runnable: each view is dropped and recreated.
-- =============================================================================

-- Current, valid dengue count per district-week (the modelling target).
DROP VIEW IF EXISTS v_dengue_current;
CREATE VIEW v_dengue_current AS
SELECT r.district_code,
       d.district_name,
       r.week_start,
       w.epi_year,
       w.epi_week,
       r.reported_cases,
       r.report_version,
       r.source_id
FROM dengue_reports r
JOIN districts d ON d.district_code = r.district_code
JOIN epi_weeks w ON w.week_start    = r.week_start
WHERE r.is_current = 1;

-- Complete district x week panel (every combination, even when data are missing).
-- This is the base table for feature engineering and the completeness audit.
DROP VIEW IF EXISTS v_weekly_panel;
CREATE VIEW v_weekly_panel AS
SELECT d.district_code,
       d.district_name,
       d.climate_zone,
       w.week_start,
       w.epi_year,
       w.epi_week,
       w.week_of_year_sin,
       w.week_of_year_cos,
       w.monsoon_phase,
       dc.reported_cases,
       wr.rain_mm,
       wr.tmean_c,
       wr.rh_pct,
       wr.tmax_c,
       wr.tmin_c,
       wr.rainy_days,
       wr.valid_days,
       p.population,
       CASE WHEN dc.reported_cases IS NOT NULL AND p.population IS NOT NULL
            THEN dc.reported_cases * 100000.0 / p.population END AS incidence_per_100k
FROM districts d
CROSS JOIN epi_weeks w
LEFT JOIN v_dengue_current   dc ON dc.district_code = d.district_code AND dc.week_start = w.week_start
LEFT JOIN weather_records    wr ON wr.district_code = d.district_code AND wr.week_start = w.week_start
LEFT JOIN population_records p  ON p.district_code  = d.district_code AND p.year       = w.epi_year
WHERE d.in_study = 1;

-- Completeness per district (feeds the inclusion rule: >= 90% target weeks present).
DROP VIEW IF EXISTS v_completeness;
CREATE VIEW v_completeness AS
SELECT district_code,
       district_name,
       COUNT(*)                                          AS n_weeks,
       SUM(reported_cases IS NOT NULL)                   AS n_cases_present,
       ROUND(100.0 * SUM(reported_cases IS NOT NULL) / COUNT(*), 1) AS pct_cases_present,
       ROUND(100.0 * SUM(rain_mm  IS NOT NULL) / COUNT(*), 1)       AS pct_rain_present,
       ROUND(100.0 * SUM(tmean_c  IS NOT NULL) / COUNT(*), 1)       AS pct_temp_present,
       ROUND(100.0 * SUM(rh_pct   IS NOT NULL) / COUNT(*), 1)       AS pct_rh_present
FROM v_weekly_panel
GROUP BY district_code, district_name;

-- QA summary by table and issue type.
DROP VIEW IF EXISTS v_qa_summary;
CREATE VIEW v_qa_summary AS
SELECT table_name, issue_type, action, COUNT(*) AS n_issues
FROM qa_issues
GROUP BY table_name, issue_type, action
ORDER BY table_name, n_issues DESC;

-- Predictions joined with actuals and errors (actuals NULL until observed).
DROP VIEW IF EXISTS v_predictions_actuals;
CREATE VIEW v_predictions_actuals AS
SELECT e.experiment_id,
       e.model_name,
       e.phase,
       e.is_final,
       e.feature_set,
       m.run_id,
       m.fold_id,
       p.district_code,
       d.district_name,
       p.origin_week,
       p.target_week,
       p.y_pred,
       p.y_lower,
       p.y_upper,
       a.reported_cases                         AS y_true,
       p.y_pred - a.reported_cases              AS error,
       abs(p.y_pred - a.reported_cases)         AS abs_error
FROM predictions p
JOIN model_runs  m ON m.run_id        = p.run_id
JOIN experiments e ON e.experiment_id = m.experiment_id
JOIN districts   d ON d.district_code = p.district_code
LEFT JOIN v_dengue_current a ON a.district_code = p.district_code
                            AND a.week_start    = p.target_week
WHERE e.feature_set = 'full';     -- ablation runs are compared via v_ablation

-- Leaderboard: pooled metrics aggregated over folds, one row per experiment.
DROP VIEW IF EXISTS v_leaderboard;
CREATE VIEW v_leaderboard AS
SELECT e.phase,
       e.model_name,
       e.experiment_id,
       MAX(CASE WHEN r.metric = 'MAE'            THEN r.value END) AS mae,
       MAX(CASE WHEN r.metric = 'RMSE'           THEN r.value END) AS rmse,
       MAX(CASE WHEN r.metric = 'MASE'           THEN r.value END) AS mase,
       MAX(CASE WHEN r.metric = 'REL_MAE_SNAIVE' THEN r.value END) AS rel_mae_vs_snaive,
       MAX(CASE WHEN r.metric = 'MAE_FOLD_STD'   THEN r.value END) AS mae_fold_std,
       MAX(CASE WHEN r.metric = 'DM_PVALUE'      THEN r.value END) AS dm_pvalue_vs_snaive,
       MAX(r.n_obs)                                                AS n_obs
FROM experiments e
JOIN evaluation_results r ON r.experiment_id = e.experiment_id
WHERE r.scope = 'pooled' AND r.fold_id = 0 AND e.feature_set = 'full'
GROUP BY e.phase, e.model_name, e.experiment_id;

-- Feature-set ablation (roadmap Stage 9): pooled MAE per model x feature set.
DROP VIEW IF EXISTS v_ablation;
CREATE VIEW v_ablation AS
SELECT e.phase, e.model_name, e.feature_set, e.experiment_id,
       MAX(CASE WHEN r.metric = 'MAE'  THEN r.value END) AS mae,
       MAX(CASE WHEN r.metric = 'RMSE' THEN r.value END) AS rmse,
       MAX(CASE WHEN r.metric = 'REL_MAE_SNAIVE' THEN r.value END) AS rel_mae_vs_snaive,
       MAX(CASE WHEN r.metric = 'DM_PVALUE' THEN r.value END) AS dm_pvalue_vs_snaive
FROM experiments e
JOIN evaluation_results r ON r.experiment_id = e.experiment_id
WHERE r.scope = 'pooled' AND r.fold_id = 0 AND e.model_name IN ('random_forest','lightgbm','sarimax')
GROUP BY e.phase, e.model_name, e.feature_set, e.experiment_id;

-- Latest forecast per district from the final (dashboard) experiment of each model.
DROP VIEW IF EXISTS v_latest_forecast;
CREATE VIEW v_latest_forecast AS
SELECT pa.*
FROM v_predictions_actuals pa
WHERE pa.is_final = 1
  AND pa.target_week = (SELECT MAX(p2.target_week)
                        FROM v_predictions_actuals p2
                        WHERE p2.is_final = 1
                          AND p2.experiment_id = pa.experiment_id
                          AND p2.district_code = pa.district_code);

-- Global feature importance averaged over folds (for the explanations page / H2).
DROP VIEW IF EXISTS v_global_importance;
CREATE VIEW v_global_importance AS
SELECT e.experiment_id,
       e.model_name,
       x.method,
       x.feature_name,
       AVG(x.value)          AS mean_importance,
       COUNT(DISTINCT m.fold_id) AS n_folds
FROM explanations x
JOIN model_runs  m ON m.run_id        = x.run_id
JOIN experiments e ON e.experiment_id = m.experiment_id
WHERE x.method IN ('permutation','shap_global','permutation_group')
GROUP BY e.experiment_id, e.model_name, x.method, x.feature_name;

-- -----------------------------------------------------------------------------
-- Roadmap-named views (Stage 2 minimum database): weekly_dengue, geography, population
-- -----------------------------------------------------------------------------
DROP VIEW IF EXISTS weekly_dengue;
CREATE VIEW weekly_dengue AS
SELECT w.epi_year            AS year,
       w.epi_week            AS epi_week,
       w.week_start          AS week_start_date,
       w.week_end            AS week_end_date,
       r.district_code       AS reporting_unit_code,
       d.district_name       AS reporting_unit,
       d.parent_district_name AS district,
       d.province,
       r.reported_cases      AS cases,
       NULL                  AS deaths,         -- not available weekly in the source dataset
       r.source_id,
       r.source_week_label,
       r.report_version
FROM dengue_reports r
JOIN districts d ON d.district_code = r.district_code
JOIN epi_weeks w ON w.week_start    = r.week_start
WHERE r.is_current = 1;

DROP VIEW IF EXISTS geography;
CREATE VIEW geography AS
SELECT a.alias_original      AS original_label,
       d.district_code       AS reporting_unit_code,
       d.district_name       AS standard_reporting_unit,
       d.unit_type,
       d.admin_level         AS administrative_level,
       d.parent_district_code AS district_code,
       d.parent_district_name AS district,
       d.province,
       d.climate_zone
FROM district_aliases a JOIN districts d ON d.district_code = a.district_code;

DROP VIEW IF EXISTS population;
CREATE VIEW population AS
SELECT p.district_code AS reporting_unit_code, d.district_name AS reporting_unit, d.province,
       p.year AS reference_year, p.population, p.estimate_type, p.source_id
FROM population_records p JOIN districts d ON d.district_code = p.district_code;

-- NDCU weekly reports vs the primary dataset (cross-check; newest report per unit-week).
DROP VIEW IF EXISTS v_ndcu_crosscheck;
CREATE VIEW v_ndcu_crosscheck AS
WITH ndcu AS (
    SELECT r.*, ROW_NUMBER() OVER (PARTITION BY r.district_code, r.week_start
                                   ORDER BY r.source_report_week DESC, r.report_version DESC) AS rn
    FROM dengue_reports r JOIN data_sources s ON s.source_id = r.source_id
    WHERE r.is_current = 0 AND s.source_id LIKE 'NDCU-%'
      -- only weeks covered by the primary CSV (later weeks: NDCU itself is the current value)
      AND r.week_start <= COALESCE((SELECT MAX(week_start) FROM dengue_reports
                                    WHERE is_current = 1 AND source_id NOT LIKE 'NDCU-%'), '9999-12-31')
)
SELECT n.district_code, d.district_name, n.week_start, n.source_week_label AS ndcu_week,
       n.reported_cases AS ndcu_cases, c.reported_cases AS primary_cases,
       n.reported_cases - c.reported_cases AS difference, n.source_id
FROM ndcu n
JOIN districts d ON d.district_code = n.district_code
LEFT JOIN dengue_reports c ON c.district_code = n.district_code AND c.week_start = n.week_start AND c.is_current = 1
WHERE n.rn = 1;
