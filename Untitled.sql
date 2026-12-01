USE ROLE HC_TRANSFORMER;
SELECT measure_code FROM HC_METRICS.MARTS.DIM_MEASURE
WHERE measure_source = 'snf_qrp' AND measure_description IS NULL
ORDER BY 1;