CREATE TABLE ProviderInformation AS
SELECT *
FROM read_csv(
    'C:\Users\aaron\DataEngAca\Healthcare_Metrics_Project\Data\Nursing_Home_Raw_CSV\NH_ProviderInfo_Oct2024.csv'
);

CREATE TABLE StateUSAverages AS
SELECT *
FROM read_csv(
    'C:\Users\aaron\DataEngAca\Healthcare_Metrics_Project\Data\Nursing_Home_Raw_CSV\NH_StateUSAverages_Oct2024.csv'
);

CREATE TABLE NursingHomeDataCollectionIntervals AS
SELECT *
FROM read_csv(
    'C:\Users\aaron\DataEngAca\Healthcare_Metrics_Project\Data\Nursing_Home_Raw_CSV\NH_DataCollectionIntervals_Oct2024.csv'
);






SHOW TABLES;

DESCRIBE ProviderInformation;

SELECT COUNT(*) AS total_rows
FROM ProviderInformation;





SELECT
    table_name,
    column_name,
    data_type
FROM information_schema.columns
WHERE table_schema = 'METADATA'
ORDER BY table_name, ordinal_position;


SELECT
    table_name,
    constraint_type,
    constraint_name
FROM information_schema.table_constraints
WHERE table_schema = 'METADATA'
ORDER BY table_name;


SELECT current_database(), current_schema();

PRAGMA database_list;


SELECT
    table_catalog,
    table_schema,
    table_name
FROM information_schema.tables
WHERE table_type = 'BASE TABLE'
ORDER BY table_catalog, table_schema, table_name;