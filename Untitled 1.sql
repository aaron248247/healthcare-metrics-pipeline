SELECT measure_source, COUNT(*) AS codes, COUNT(measure_description) AS described
FROM HC_METRICS.MARTS.DIM_MEASURE GROUP BY 1;