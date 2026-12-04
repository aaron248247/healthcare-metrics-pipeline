SELECT measure_source, COUNT(*) AS codes, COUNT(measure_description) AS described
FROM HC_METRICS.MARTS.DIM_MEASURE GROUP BY 1;


SELECT column_name
FROM HC_METRICS.INFORMATION_SCHEMA.COLUMNS
WHERE table_schema = 'MARTS' AND table_name = 'DIM_PROVIDER_HISTORY'
  AND (column_name ILIKE '%hours%' OR column_name ILIKE '%turnover%'
       OR column_name ILIKE '%bed%' OR column_name ILIKE '%resident%'
       OR column_name ILIKE '%rating%' OR column_name ILIKE '%complaint%'
       OR column_name ILIKE '%fine%' OR column_name ILIKE '%ownership%'
       OR column_name ILIKE '%administrator%' OR column_name ILIKE '%state%')
ORDER BY 1;