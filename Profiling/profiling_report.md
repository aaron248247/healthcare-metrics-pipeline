# CMS Nursing Home data profile
Generated 2026-11-25 14:34 from `C:\Users\aaron\DataEngAca\Healthcare_Metrics_Project\Data`

## Files

| # | Dataset | File | Rows | Cols | Note |
|---|---|---|---:|---:|---|
| 1 | Provider_Information | NH_ProviderInfo_Oct2024.csv | 14814 | 103 | utf-8 |
| 2 | State_US_Averages | NH_StateUSAverages_Oct2024.csv | 54 | 48 | utf-8 |
| 3 | Nursing_Home_Data_Collection_Intervals | NH_DataCollectionIntervals_Oct2024.csv | 45 | 6 | utf-8 |
| 4 | Inspection_Dates | NH_SurveyDates_Oct2024.csv | 159723 | 5 | utf-8 |
| 5 | Fire_Safety_Deficiencies | NH_FireSafetyCitations_Oct2024.csv | 200003 | 24 | utf-8 |
| 6 | Health_Deficiencies | NH_HealthCitations_Oct2024.csv | 402424 | 23 | utf-8 |
| 7 | Citation_Code_Look_up | NH_CitationDescriptions_Oct2024.csv | 641 | 5 | utf-8 |
| 8 | State_Level_Health_Inspection_Cut_Points | NH_HlthInspecCutpointsState_Oct2024.csv | 53 | 6 | utf-8 |
| 9 | Survey_Summary | NH_SurveySummary_Oct2024.csv | 44243 | 41 | utf-8 |
| 10 | MDS_Quality_Measures | NH_QualityMsr_MDS_Oct2024.csv | 266652 | 23 | utf-8 |
| 11 | Medicare_Claims_Quality_Measures | NH_QualityMsr_Claims_Oct2024.csv | 59256 | 17 | utf-8 |
| 12 | Ownership | NH_Ownership_Oct2024.csv | 145354 | 13 | utf-8 |
| 13 | Penalties | NH_Penalties_Oct2024.csv | 28505 | 13 | utf-8 |
| 14 | COVID_19_Vaccination_Rates_Provider_Data | NH_CovidVaxProvider_20241027.csv | 14814 | 5 | utf-8 |
| 15 | COVID_19_Vaccination_Rates_State_and_National_Averages | NH_CovidVaxAverages_20241027.csv | 54 | 4 | utf-8 |
| 16 | Skilled_Nursing_Facility_Quality_Reporting_Program_National_Data | Skilled_Nursing_Facility_Quality_Reporting_Program_National_Data_Oct2024.csv | 24 | 7 | utf-8 |
| 17 | Skilled_Nursing_Facility_Quality_Reporting_Program_Provider_Data | Skilled_Nursing_Facility_Quality_Reporting_Program_Provider_Data_Oct2024.csv | 711072 | 16 | utf-8 |
| 18 | Skilled_Nursing_Facility_Quality_Reporting_Program_Swing_Beds_Provider_Data | Swing_Bed_SNF_data_Oct2024.csv | 38064 | 16 | utf-8 |
| 19 | FY_2024_SNF_VBP_Facility_Level_Dataset | FY_2024_SNF_VBP_Facility_Performance.csv | 10858 | 20 | utf-8 |
| 20 | FY_2024_SNF_VBP_Aggregate_Performance | FY_2024_SNF_VBP_Aggregate_Performance.csv | 1 | 9 | utf-8 |

## Findings

26 high, 11 medium, 7 low, 18 info.

### HIGH

- **Citation_Code_Look_up**: 'Deficiency Tag Number' is typed Numeric but 629 value(s) have leading zeros; store as VARCHAR.
- **FY_2024_SNF_VBP_Aggregate_Performance**: 'Total Amount of Value-Based Incentive Payments ($)': 1 value(s) fail 'castable to number' (dictionary type Dollars). e.g. To be added after the end of FY 2024
- **FY_2024_SNF_VBP_Facility_Level_Dataset**: 1 dictionary column(s) not in CSV: Performance Sore
- **FY_2024_SNF_VBP_Facility_Level_Dataset**: 'ZIP Code' is typed Numeric but 1,007 value(s) have leading zeros; store as VARCHAR.
- **FY_2024_SNF_VBP_Facility_Level_Dataset**: FY_2024_SNF_VBP_Facility_Level_Dataset(CMS Certification Number (CCN)) -> Provider_Information(CMS Certification Number (CCN)): 170 row(s) (1.57%) / 170 key(s) have no match. e.g. 010007 | 010158 | 075013 | 155145 | 155853
- **Fire_Safety_Deficiencies**: 'ZIP Code' is typed Numeric but 10,076 value(s) have leading zeros; store as VARCHAR.
- **Fire_Safety_Deficiencies**: 'Deficiency Tag Number' is typed Numeric but 200,003 value(s) have leading zeros; store as VARCHAR.
- **Fire_Safety_Deficiencies**: Fire_Safety_Deficiencies(Deficiency Prefix, Deficiency Tag Number) -> Citation_Code_Look_up(Deficiency Prefix, Deficiency Tag Number): 8,516 row(s) (4.26%) / 6 key(s) have no match. e.g. ('K', '131') | ('K', '132') | ('K', '161') | ('K', '211') | ('K', '133')
- **Health_Deficiencies**: 'ZIP Code' is typed Numeric but 28,556 value(s) have leading zeros; store as VARCHAR.
- **Health_Deficiencies**: 'Deficiency Tag Number' is typed Numeric but 402,424 value(s) have leading zeros; store as VARCHAR.
- **MDS_Quality_Measures**: 'ZIP Code' is typed Numeric but 20,790 value(s) have leading zeros; store as VARCHAR.
- **Medicare_Claims_Quality_Measures**: 1 dictionary column(s) not in CSV: Footnote for the Measure Score
- **Medicare_Claims_Quality_Measures**: 'ZIP Code' is typed Numeric but 4,620 value(s) have leading zeros; store as VARCHAR.
- **Ownership**: 'ZIP Code' is typed Numeric but 10,434 value(s) have leading zeros; store as VARCHAR.
- **Penalties**: 'ZIP Code' is typed Numeric but 2,100 value(s) have leading zeros; store as VARCHAR.
- **Penalties**: Penalties(CMS Certification Number (CCN), Penalty Date) -> Inspection_Dates(CMS Certification Number (CCN), Survey Date): 11,967 row(s) (41.98%) / 11,920 key(s) have no match. e.g. ('015123', '2022-01-24') | ('015151', '2022-01-17') | ('015175', '2023-09-05') | ('015175', '2023-09-11') | ('015175', '2023-10-02')
- **Provider_Information**: 'ZIP Code' is typed Numeric but 1,155 value(s) have leading zeros; store as VARCHAR.
- **Provider_Information**: 'Telephone Number' is typed Numeric but 1 value(s) have leading zeros; store as VARCHAR.
- **Provider_Information**: 'Provider SSA County Code' is typed Numeric but 2,453 value(s) have leading zeros; store as VARCHAR.
- **Skilled_Nursing_Facility_Quality_Reporting_Program_Provider_Data**: 1 dictionary column(s) not in CSV: Address Line 2
- **Skilled_Nursing_Facility_Quality_Reporting_Program_Provider_Data**: 'ZIP Code' is typed Numeric but 55,440 value(s) have leading zeros; store as VARCHAR.
- **Skilled_Nursing_Facility_Quality_Reporting_Program_Swing_Beds_Provider_Data**: 1 dictionary column(s) not in CSV: LOCATION1
- **Skilled_Nursing_Facility_Quality_Reporting_Program_Swing_Beds_Provider_Data**: 'ZIP Code' is typed Numeric but 912 value(s) have leading zeros; store as VARCHAR.
- **Skilled_Nursing_Facility_Quality_Reporting_Program_Swing_Beds_Provider_Data**: Skilled_Nursing_Facility_Quality_Reporting_Program_Swing_Beds_Provider_Data(CMS Certification Number (CCN)) -> Provider_Information(CMS Certification Number (CCN)): 38,064 row(s) (100.0%) / 793 key(s) have no match. e.g. 010007 | 010120 | 010158 | 030062 | 050464
- **Survey_Summary**: 3 dictionary column(s) not in CSV: Count of Freedom from Abuse, Neglect, and Exploitation Deficiencies; Count of Gas, Vacuum, and Electrical Systems; Count of Medical Gases and Anesthetizing Areas Deficiencies
- **Survey_Summary**: 'ZIP Code' is typed Numeric but 3,459 value(s) have leading zeros; store as VARCHAR.

### MEDIUM

- **FY_2024_SNF_VBP_Facility_Level_Dataset**: 1 CSV column(s) not in dictionary: Performance Score
- **FY_2024_SNF_VBP_Facility_Level_Dataset**: 'Footnote -- SNF VBP Program Ranking' is entirely blank.
- **FY_2024_SNF_VBP_Facility_Level_Dataset**: 'Footnote -- Performance Period: FY 2022 Risk-Standardized Readmission Rate' is entirely blank.
- **FY_2024_SNF_VBP_Facility_Level_Dataset**: 'Footnote -- Achievement Score' is entirely blank.
- **FY_2024_SNF_VBP_Facility_Level_Dataset**: 'Footnote -- Performance Score' is entirely blank.
- **FY_2024_SNF_VBP_Facility_Level_Dataset**: 'Footnote -- Incentive Payment Multiplier' is entirely blank.
- **Medicare_Claims_Quality_Measures**: 1 CSV column(s) not in dictionary: Footnote for Score
- **Nursing_Home_Data_Collection_Intervals**: 'Measure Date Range' is entirely blank.
- **Ownership**: Proposed grain (CMS Certification Number (CCN) + Owner Name + Role played by Owner or Manager in Facility) is not unique: 0 duplicate group(s), 543 blank-key row(s). e.g. 
- **Penalties**: Proposed grain (CMS Certification Number (CCN) + Penalty Date + Penalty Type) is not unique: 223 duplicate group(s), 0 blank-key row(s). e.g. ('095022', '2023-08-25', 'Fine', 2) | ('105350', '2024-02-22', 'Fine', 2) | ('145897', '2022-12-06', 'Fine', 2)
- **Survey_Summary**: 3 CSV column(s) not in dictionary: Count of Freedom from Abuse and Neglect and Exploitation Deficiencies; Count of Gas and Vacuum and Electrical Systems Deficiencies; Count of Medical Gases and Anaesthetizing Areas Deficiencies

### LOW

- **COVID_19_Vaccination_Rates_Provider_Data**: Placeholder values such as 'Not Available' in 2 column(s); convert to NULL plus a reason flag: Percent of residents who are up-to-date on their vaccines (1,041); Percent of staff who are up-to-date on their vaccines (962)
- **FY_2024_SNF_VBP_Facility_Level_Dataset**: Repeated provider attributes differ from Provider_Information: Provider Name (1,147/10,688); Provider Address (140/10,688); City/Town (7/10,688); State (1/10,688); ZIP Code (26/10,688). Take them from DIM_PROVIDER only.
- **Ownership**: Placeholder values such as 'Not Available' in 1 column(s); convert to NULL plus a reason flag: Ownership Percentage (95,909)
- **Provider_Information**: Placeholder values such as 'Not Available' in 1 column(s); convert to NULL plus a reason flag: With a Resident and Family Council (833)
- **Skilled_Nursing_Facility_Quality_Reporting_Program_National_Data**: Placeholder values such as 'Not Available' in 2 column(s); convert to NULL plus a reason flag: Footnote (24); Measure Date Range (24)
- **Skilled_Nursing_Facility_Quality_Reporting_Program_Provider_Data**: Placeholder values such as 'Not Available' in 3 column(s); convert to NULL plus a reason flag: Score (95,258); Footnote (594,729); Measure Date Range (711,072)
- **Skilled_Nursing_Facility_Quality_Reporting_Program_Swing_Beds_Provider_Data**: Placeholder values such as 'Not Available' in 4 column(s); convert to NULL plus a reason flag: Address Line 2 (34,272); Score (34,355); Footnote (3,709); MeasureDateRange (38,064)

### INFO

- **COVID_19_Vaccination_Rates_Provider_Data**: NH_CovidVaxProvider_YYYYMMDD.csv matched NH_CovidVaxProvider_20241027.csv.
- **COVID_19_Vaccination_Rates_State_and_National_Averages**: NH_CovidVaxAverages_YYYYMMDD.csv matched NH_CovidVaxAverages_20241027.csv.
- **Citation_Code_Look_up**: NH_CitationDescriptions_MonYYYY.csv matched NH_CitationDescriptions_Oct2024.csv.
- **Fire_Safety_Deficiencies**: NH_FireSafetyCitations_MonYYYY.csv matched NH_FireSafetyCitations_Oct2024.csv.
- **Health_Deficiencies**: NH_HealthCitations_MonYYYY.csv matched NH_HealthCitations_Oct2024.csv.
- **Inspection_Dates**: NH_SurveyDates_MonYYYY.csv matched NH_SurveyDates_Oct2024.csv.
- **MDS_Quality_Measures**: NH_QualityMsr_MDS_MonYYYY.csv matched NH_QualityMsr_MDS_Oct2024.csv.
- **Medicare_Claims_Quality_Measures**: NH_QualityMsr_Claims_MonYYYY.csv matched NH_QualityMsr_Claims_Oct2024.csv.
- **Nursing_Home_Data_Collection_Intervals**: NH_DataCollectionIntervals_MonYYYY.csv matched NH_DataCollectionIntervals_Oct2024.csv.
- **Ownership**: NH_Ownership_MonYYYY.csv matched NH_Ownership_Oct2024.csv.
- **Penalties**: NH_Penalties_MonYYYY.csv matched NH_Penalties_Oct2024.csv.
- **Provider_Information**: NH_ProviderInfo_MonYYYY.csv matched NH_ProviderInfo_Oct2024.csv.
- **Skilled_Nursing_Facility_Quality_Reporting_Program_National_Data**: Skilled_Nursing_Facility_Quality_Reporting_Program_National_Data_MonYYYY.csv matched Skilled_Nursing_Facility_Quality_Reporting_Program_National_Data_Oct2024.csv.
- **Skilled_Nursing_Facility_Quality_Reporting_Program_Provider_Data**: Skilled_Nursing_Facility_Quality_Reporting_Program_Provider_Data_MonYYYY.csv matched Skilled_Nursing_Facility_Quality_Reporting_Program_Provider_Data_Oct2024.csv.
- **Skilled_Nursing_Facility_Quality_Reporting_Program_Swing_Beds_Provider_Data**: Swing_Bed_SNF_data_MonYYYY.csv matched Swing_Bed_SNF_data_Oct2024.csv.
- **State_Level_Health_Inspection_Cut_Points**: NH_HlthInspecCutpointsState_MonYYYY.csv matched NH_HlthInspecCutpointsState_Oct2024.csv.
- **State_US_Averages**: NH_StateUSAverages_MonYYYY.csv matched NH_StateUSAverages_Oct2024.csv.
- **Survey_Summary**: NH_SurveySummary_MonYYYY.csv matched NH_SurveySummary_Oct2024.csv.

## Proposed grains (candidate keys)

| Dataset | Grain | Rows | Status | Dup groups |
|---|---|---:|---|---:|
| Provider_Information | CMS Certification Number (CCN) | 14814 | UNIQUE | 0 |
| State_US_Averages | State or Nation | 54 | UNIQUE | 0 |
| Nursing_Home_Data_Collection_Intervals | Measure Code | 45 | UNIQUE | 0 |
| Inspection_Dates | CMS Certification Number (CCN) + Survey Date + Type of Survey | 159723 | UNIQUE | 0 |
| Fire_Safety_Deficiencies | CMS Certification Number (CCN) + Survey Date + Deficiency Prefix + Deficiency Tag Number + Standard Deficiency + Complaint Deficiency | 200003 | UNIQUE | 0 |
| Health_Deficiencies | CMS Certification Number (CCN) + Survey Date + Deficiency Prefix + Deficiency Tag Number + Standard Deficiency + Complaint Deficiency | 402424 | UNIQUE | 0 |
| Citation_Code_Look_up | Deficiency Prefix + Deficiency Tag Number | 641 | UNIQUE | 0 |
| State_Level_Health_Inspection_Cut_Points | State | 53 | UNIQUE | 0 |
| Survey_Summary | CMS Certification Number (CCN) + Inspection Cycle | 44243 | UNIQUE | 0 |
| MDS_Quality_Measures | CMS Certification Number (CCN) + Measure Code | 266652 | UNIQUE | 0 |
| Medicare_Claims_Quality_Measures | CMS Certification Number (CCN) + Measure Code | 59256 | UNIQUE | 0 |
| Ownership | CMS Certification Number (CCN) + Owner Name + Role played by Owner or Manager in Facility | 145354 | NOT UNIQUE | 0 |
| Penalties | CMS Certification Number (CCN) + Penalty Date + Penalty Type | 28505 | NOT UNIQUE | 223 |
| COVID_19_Vaccination_Rates_Provider_Data | CMS Certification Number (CCN) | 14814 | UNIQUE | 0 |
| COVID_19_Vaccination_Rates_State_and_National_Averages | State | 54 | UNIQUE | 0 |
| Skilled_Nursing_Facility_Quality_Reporting_Program_National_Data | Measure Code | 24 | UNIQUE | 0 |
| Skilled_Nursing_Facility_Quality_Reporting_Program_Provider_Data | CMS Certification Number (CCN) + Measure Code | 711072 | UNIQUE | 0 |
| Skilled_Nursing_Facility_Quality_Reporting_Program_Swing_Beds_Provider_Data | CMS Certification Number (CCN) + Measure Code | 38064 | UNIQUE | 0 |
| FY_2024_SNF_VBP_Facility_Level_Dataset | CMS Certification Number (CCN) | 10858 | UNIQUE | 0 |

## Relationships

| Relationship | Child rows | Orphan rows | Orphan % | Status |
|---|---:|---:|---:|---|
| Inspection_Dates(CMS Certification Number (CCN)) -> Provider_Information(CMS Certification Number (CCN)) | 159723 | 0 | 0.0 | OK |
| Fire_Safety_Deficiencies(CMS Certification Number (CCN)) -> Provider_Information(CMS Certification Number (CCN)) | 200003 | 0 | 0.0 | OK |
| Health_Deficiencies(CMS Certification Number (CCN)) -> Provider_Information(CMS Certification Number (CCN)) | 402424 | 0 | 0.0 | OK |
| Survey_Summary(CMS Certification Number (CCN)) -> Provider_Information(CMS Certification Number (CCN)) | 44243 | 0 | 0.0 | OK |
| MDS_Quality_Measures(CMS Certification Number (CCN)) -> Provider_Information(CMS Certification Number (CCN)) | 266652 | 0 | 0.0 | OK |
| Medicare_Claims_Quality_Measures(CMS Certification Number (CCN)) -> Provider_Information(CMS Certification Number (CCN)) | 59256 | 0 | 0.0 | OK |
| Ownership(CMS Certification Number (CCN)) -> Provider_Information(CMS Certification Number (CCN)) | 145354 | 0 | 0.0 | OK |
| Penalties(CMS Certification Number (CCN)) -> Provider_Information(CMS Certification Number (CCN)) | 28505 | 0 | 0.0 | OK |
| COVID_19_Vaccination_Rates_Provider_Data(CMS Certification Number (CCN)) -> Provider_Information(CMS Certification Number (CCN)) | 14814 | 0 | 0.0 | OK |
| Skilled_Nursing_Facility_Quality_Reporting_Program_Provider_Data(CMS Certification Number (CCN)) -> Provider_Information(CMS Certification Number (CCN)) | 711072 | 0 | 0.0 | OK |
| Skilled_Nursing_Facility_Quality_Reporting_Program_Swing_Beds_Provider_Data(CMS Certification Number (CCN)) -> Provider_Information(CMS Certification Number (CCN)) | 38064 | 38064 | 100.0 | ORPHANS |
| FY_2024_SNF_VBP_Facility_Level_Dataset(CMS Certification Number (CCN)) -> Provider_Information(CMS Certification Number (CCN)) | 10858 | 170 | 1.57 | ORPHANS |
| Health_Deficiencies(Deficiency Prefix, Deficiency Tag Number) -> Citation_Code_Look_up(Deficiency Prefix, Deficiency Tag Number) | 402424 | 0 | 0.0 | OK |
| Fire_Safety_Deficiencies(Deficiency Prefix, Deficiency Tag Number) -> Citation_Code_Look_up(Deficiency Prefix, Deficiency Tag Number) | 200003 | 8516 | 4.26 | ORPHANS |
| Health_Deficiencies(CMS Certification Number (CCN), Survey Date) -> Inspection_Dates(CMS Certification Number (CCN), Survey Date) | 402424 | 0 | 0.0 | OK |
| Fire_Safety_Deficiencies(CMS Certification Number (CCN), Survey Date) -> Inspection_Dates(CMS Certification Number (CCN), Survey Date) | 200003 | 0 | 0.0 | OK |
| Penalties(CMS Certification Number (CCN), Penalty Date) -> Inspection_Dates(CMS Certification Number (CCN), Survey Date) | 28505 | 11967 | 41.98 | ORPHANS |
| MDS_Quality_Measures(Measure Code) -> Nursing_Home_Data_Collection_Intervals(Measure Code) | 266652 | 0 | 0.0 | OK |
| Medicare_Claims_Quality_Measures(Measure Code) -> Nursing_Home_Data_Collection_Intervals(Measure Code) | 59256 | 0 | 0.0 | OK |
| Provider_Information(State) -> State_US_Averages(State or Nation) | 14814 | 0 | 0.0 | OK |
| Provider_Information(State) -> State_Level_Health_Inspection_Cut_Points(State) | 14814 | 0 | 0.0 | OK |
| Provider_Information(State) -> COVID_19_Vaccination_Rates_State_and_National_Averages(State) | 14814 | 0 | 0.0 | OK |

## Processing dates

- Provider_Information: 2024-10-01
- State_US_Averages: 2024-10-01
- Nursing_Home_Data_Collection_Intervals: 2024-10-01
- Inspection_Dates: 2024-10-01
- Fire_Safety_Deficiencies: 2024-10-01
- Health_Deficiencies: 2024-10-01
- Survey_Summary: 2024-10-01
- MDS_Quality_Measures: 2024-10-01
- Medicare_Claims_Quality_Measures: 2024-10-01
- Ownership: 2024-10-01
- Penalties: 2024-10-01

Details: column_profile.csv, header_reconciliation.csv, key_checks.csv, relationship_checks.csv, consistency_checks.csv.
