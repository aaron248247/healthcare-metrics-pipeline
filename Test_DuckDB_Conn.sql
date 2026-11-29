ATTACH IF NOT EXISTS
'C:/Users/aaron/DataEngAca/Healthcare_Metrics_Project/Database/Exploration.duckdb'
AS Exploration (READ_ONLY);

USE Exploration;

SELECT current_database(), current_schema();

SELECT COUNT(*)
FROM Exploration.METADATA.TABLES;