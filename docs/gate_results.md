# Validity gate results

- Generated: 2026-12-03T10:32:32+00:00  |  commit `c3b125d`
- Features: `storage\raw_snapshots\features\features_20261203T092631Z.parquet` — 2666 rows, seasons 2013–2025
- Holdout 2026: locked (excluded)
- Thresholds (fixed in advance): adversarial AUC <= 0.6; >= 200 market-eligible matches; ensemble must beat each baseline with the paired-bootstrap 95% CI entirely below 0 on Brier AND log-loss.

## Checks

| check | result | detail |
|---|---|---|
| gated_columns_absent | **PASS** | no gated columns present |
| holdout_locked | **PASS** | 0 rows from locked season 2026 |
| odds_pre_match | **PASS** | 0 of 2363 odds rows not traceable to a pre-kickoff snapshot; 0 verified, 2363 unverified-timestamp |
| lineups_announced | **PASS** | 0 of 1160 unverifiable/post-kickoff lineups reach the features |
| adversarial_validation | **FAIL** | AUC 0.654 (train<2025: 2433 rows vs 2025: 213 rows; PASS needs <= 0.6); most separable single features (univariate AUC): travel_km_diff (0.56), home_venue_win_rate (0.55), away_travel_km (0.55) |
| ensemble_vs_elo | **PASS** | n=1798 (need >= 200); dBrier -0.0133 [-0.0184, -0.0080]; dLogLoss -0.0293 [-0.0416, -0.0163] (negative = ensemble better; PASS needs both CIs < 0) |
| ensemble_vs_bookmaker | **FAIL** | n=1798 (need >= 200); dBrier +0.0106 [+0.0066, +0.0145]; dLogLoss +0.0268 [+0.0168, +0.0368] (negative = ensemble better; PASS needs both CIs < 0) |
| ensemble_vs_elo[bet365] (info) | **PASS** | n=1422 (need >= 200); dBrier -0.0156 [-0.0210, -0.0102]; dLogLoss -0.0351 [-0.0478, -0.0217] (negative = ensemble better; PASS needs both CIs < 0) |
| ensemble_vs_bookmaker[bet365] (info) | **FAIL** | n=1422 (need >= 200); dBrier +0.0086 [+0.0043, +0.0127]; dLogLoss +0.0212 [+0.0113, +0.0310] (negative = ensemble better; PASS needs both CIs < 0) |
| ensemble_vs_elo[pinnacle] (info) | **FAIL** | n=376 (need >= 200); dBrier -0.0046 [-0.0179, +0.0100]; dLogLoss -0.0074 [-0.0409, +0.0288] (negative = ensemble better; PASS needs both CIs < 0) |
| ensemble_vs_bookmaker[pinnacle] (info) | **FAIL** | n=376 (need >= 200); dBrier +0.0180 [+0.0066, +0.0294]; dLogLoss +0.0479 [+0.0192, +0.0804] (negative = ensemble better; PASS needs both CIs < 0) |

Unverified (reported separately, not counted as verified):
- 2363 odds rows rely on assumed snapshot timestamps (closing = kickoff-1min, or kickoff-2h) - unverified

## Bookmaker-odds coverage by season (settled matches)

| season | n_settled | n_with_odds | coverage |
|---|---|---|---|
| 2012 | 0 | 0 |  |
| 2013 | 206 | 184 | 0.8932 |
| 2014 | 206 | 184 | 0.8932 |
| 2015 | 204 | 181 | 0.8873 |
| 2016 | 207 | 182 | 0.8792 |
| 2017 | 204 | 181 | 0.8873 |
| 2018 | 206 | 183 | 0.8883 |
| 2019 | 207 | 181 | 0.8744 |
| 2020 | 160 | 143 | 0.8938 |
| 2021 | 204 | 181 | 0.8873 |
| 2022 | 206 | 184 | 0.8932 |
| 2023 | 214 | 188 | 0.8785 |
| 2024 | 209 | 185 | 0.8852 |
| 2025 | 213 | 190 | 0.8920 |

## Per model, per season (lower is better)

`*_all`: every settled match the model forecast. `*_elig`: only matches with a real bookmaker quote — the only fair basis for comparing against the bookmaker.

| season | model | n_all | brier_all | logloss_all | n_elig | brier_elig | logloss_elig |
|---|---|---|---|---|---|---|---|
| 2015 | bookmaker | 181 | 0.1923 | 0.5614 | 181 | 0.1923 | 0.5614 |
| 2015 | elo_baseline | 204 | 0.2169 | 0.6236 | 181 | 0.2193 | 0.6291 |
| 2015 | logistic_noodds | 204 | 0.2106 | 0.6139 | 181 | 0.2153 | 0.6227 |
| 2015 | poisson | 204 | 0.2592 | 0.7132 | 181 | 0.2665 | 0.7284 |
| 2015 | xgboost_noodds | 204 | 0.2114 | 0.6123 | 181 | 0.2160 | 0.6229 |
| 2016 | bookmaker | 182 | 0.1778 | 0.5256 | 182 | 0.1778 | 0.5256 |
| 2016 | elo_baseline | 207 | 0.2189 | 0.6254 | 182 | 0.2097 | 0.6052 |
| 2016 | ensemble | 207 | 0.1969 | 0.5731 | 182 | 0.1931 | 0.5668 |
| 2016 | logistic_noodds | 207 | 0.1918 | 0.5550 | 182 | 0.1882 | 0.5469 |
| 2016 | poisson | 207 | 0.2477 | 0.6913 | 182 | 0.2447 | 0.6843 |
| 2016 | xgboost_noodds | 207 | 0.1966 | 0.5754 | 182 | 0.1934 | 0.5688 |
| 2017 | bookmaker | 181 | 0.2173 | 0.6215 | 181 | 0.2173 | 0.6215 |
| 2017 | elo_baseline | 204 | 0.2302 | 0.6510 | 181 | 0.2332 | 0.6582 |
| 2017 | ensemble | 204 | 0.2335 | 0.6651 | 181 | 0.2397 | 0.6804 |
| 2017 | logistic_noodds | 204 | 0.2361 | 0.6652 | 181 | 0.2423 | 0.6799 |
| 2017 | poisson | 204 | 0.2470 | 0.6880 | 181 | 0.2533 | 0.7011 |
| 2017 | xgboost_noodds | 204 | 0.2315 | 0.6572 | 181 | 0.2364 | 0.6679 |
| 2018 | bookmaker | 183 | 0.1900 | 0.5615 | 183 | 0.1900 | 0.5615 |
| 2018 | elo_baseline | 206 | 0.2132 | 0.6151 | 183 | 0.2124 | 0.6138 |
| 2018 | ensemble | 206 | 0.2021 | 0.5938 | 183 | 0.2028 | 0.5965 |
| 2018 | logistic_noodds | 206 | 0.1983 | 0.5792 | 183 | 0.1968 | 0.5769 |
| 2018 | poisson | 206 | 0.2622 | 0.7199 | 183 | 0.2643 | 0.7241 |
| 2018 | xgboost_noodds | 206 | 0.2004 | 0.5869 | 183 | 0.1991 | 0.5848 |
| 2019 | bookmaker | 181 | 0.2112 | 0.6093 | 181 | 0.2112 | 0.6093 |
| 2019 | elo_baseline | 207 | 0.2338 | 0.6573 | 181 | 0.2345 | 0.6586 |
| 2019 | ensemble | 207 | 0.2175 | 0.6224 | 181 | 0.2147 | 0.6160 |
| 2019 | logistic_noodds | 207 | 0.2153 | 0.6172 | 181 | 0.2123 | 0.6102 |
| 2019 | poisson | 207 | 0.2555 | 0.7062 | 181 | 0.2534 | 0.7016 |
| 2019 | xgboost_noodds | 207 | 0.2266 | 0.6442 | 181 | 0.2251 | 0.6408 |
| 2020 | bookmaker | 143 | 0.1897 | 0.5621 | 143 | 0.1897 | 0.5621 |
| 2020 | elo_baseline | 160 | 0.2268 | 0.6436 | 143 | 0.2230 | 0.6353 |
| 2020 | ensemble | 160 | 0.2156 | 0.6196 | 143 | 0.2088 | 0.6048 |
| 2020 | logistic_noodds | 160 | 0.2149 | 0.6184 | 143 | 0.2072 | 0.6015 |
| 2020 | poisson | 160 | 0.2540 | 0.7028 | 143 | 0.2570 | 0.7091 |
| 2020 | xgboost_noodds | 160 | 0.2077 | 0.6029 | 143 | 0.2009 | 0.5882 |
| 2021 | bookmaker | 181 | 0.2097 | 0.6058 | 181 | 0.2097 | 0.6058 |
| 2021 | elo_baseline | 204 | 0.2354 | 0.6629 | 181 | 0.2311 | 0.6540 |
| 2021 | ensemble | 204 | 0.2172 | 0.6218 | 181 | 0.2101 | 0.6058 |
| 2021 | logistic_noodds | 204 | 0.2202 | 0.6293 | 181 | 0.2122 | 0.6115 |
| 2021 | poisson | 204 | 0.2689 | 0.7338 | 181 | 0.2611 | 0.7173 |
| 2021 | xgboost_noodds | 204 | 0.2201 | 0.6299 | 181 | 0.2109 | 0.6092 |
| 2022 | bookmaker | 184 | 0.1920 | 0.5641 | 184 | 0.1920 | 0.5641 |
| 2022 | elo_baseline | 206 | 0.2229 | 0.6375 | 184 | 0.2231 | 0.6380 |
| 2022 | ensemble | 206 | 0.1981 | 0.5808 | 184 | 0.2022 | 0.5894 |
| 2022 | logistic_noodds | 206 | 0.1969 | 0.5807 | 184 | 0.2017 | 0.5915 |
| 2022 | poisson | 206 | 0.2418 | 0.6770 | 184 | 0.2414 | 0.6761 |
| 2022 | xgboost_noodds | 206 | 0.1986 | 0.5819 | 184 | 0.2035 | 0.5922 |
| 2023 | bookmaker | 188 | 0.1922 | 0.5662 | 188 | 0.1922 | 0.5662 |
| 2023 | elo_baseline | 214 | 0.2189 | 0.6270 | 188 | 0.2093 | 0.6049 |
| 2023 | ensemble | 214 | 0.2077 | 0.6072 | 188 | 0.2014 | 0.5936 |
| 2023 | logistic_noodds | 214 | 0.2061 | 0.6030 | 188 | 0.1995 | 0.5878 |
| 2023 | poisson | 214 | 0.2499 | 0.6949 | 188 | 0.2411 | 0.6750 |
| 2023 | xgboost_noodds | 214 | 0.2059 | 0.5995 | 188 | 0.1995 | 0.5857 |
| 2024 | bookmaker | 185 | 0.2083 | 0.5948 | 185 | 0.2083 | 0.5948 |
| 2024 | elo_baseline | 209 | 0.2170 | 0.6215 | 185 | 0.2159 | 0.6194 |
| 2024 | ensemble | 209 | 0.2133 | 0.6072 | 185 | 0.2136 | 0.6081 |
| 2024 | logistic_noodds | 209 | 0.2138 | 0.6083 | 185 | 0.2142 | 0.6092 |
| 2024 | poisson | 209 | 0.2560 | 0.7095 | 185 | 0.2578 | 0.7130 |
| 2024 | xgboost_noodds | 209 | 0.2168 | 0.6163 | 185 | 0.2164 | 0.6154 |
| 2025 | bookmaker | 190 | 0.1695 | 0.5099 | 190 | 0.1695 | 0.5099 |
| 2025 | elo_baseline | 213 | 0.2071 | 0.6003 | 190 | 0.2058 | 0.5976 |
| 2025 | ensemble | 213 | 0.1845 | 0.5419 | 190 | 0.1791 | 0.5313 |
| 2025 | logistic_noodds | 213 | 0.1853 | 0.5440 | 190 | 0.1787 | 0.5303 |
| 2025 | poisson | 213 | 0.2608 | 0.7182 | 190 | 0.2572 | 0.7106 |
| 2025 | xgboost_noodds | 213 | 0.1864 | 0.5497 | 190 | 0.1805 | 0.5379 |
| all | bookmaker | 1979 | 0.1954 | 0.5710 | 1979 | 0.1954 | 0.5710 |
| all | elo_baseline | 2234 | 0.2218 | 0.6328 | 1979 | 0.2196 | 0.6282 |
| all | ensemble | 2030 | 0.2084 | 0.6026 | 1798 | 0.2063 | 0.5988 |
| all | logistic_noodds | 2234 | 0.2079 | 0.6007 | 1979 | 0.2060 | 0.5967 |
| all | poisson | 2234 | 0.2548 | 0.7050 | 1979 | 0.2543 | 0.7035 |
| all | xgboost_noodds | 2234 | 0.2092 | 0.6049 | 1979 | 0.2074 | 0.6011 |

Ensemble warm-up (no prior out-of-sample history, no ensemble forecast): [2015]

## Ensemble weights fitted per test season (prior seasons only)

| season | logistic_noodds | xgboost_noodds | poisson | elo_baseline |
|---|---|---|---|---|
| 2016 | 0.5199 | 0.4801 | 0.0000 | 0.0000 |
| 2017 | 0.6246 | 0.3753 | 0.0000 | 0.0001 |
| 2018 | 0.6483 | 0.3515 | 0.0000 | 0.0002 |
| 2019 | 0.6173 | 0.3826 | 0.0000 | 0.0001 |
| 2020 | 0.7432 | 0.2567 | 0.0000 | 0.0001 |
| 2021 | 0.6280 | 0.3719 | 0.0000 | 0.0001 |
| 2022 | 0.5848 | 0.4152 | 0.0000 | 0.0000 |
| 2023 | 0.5497 | 0.4503 | 0.0000 | 0.0000 |
| 2024 | 0.5147 | 0.4853 | 0.0000 | 0.0000 |
| 2025 | 0.5647 | 0.4353 | 0.0000 | 0.0000 |

## Nested hyperparameters (tuned on seasons <= the listed season only)

- <= 2014: `{'elo_baseline': {'k_factor': 40.0, 'home_advantage': 60.0, 'season_regression': 0.65}, 'xgboost_noodds': {'max_depth': 2, 'learning_rate': 0.019192308314743854, 'n_estimators': 100, 'subsample': 0.6001429311870291, 'colsample_bytree': 0.7468205404767567}}`
- <= 2015: `{'elo_baseline': {'k_factor': 40.0, 'home_advantage': 30.0, 'season_regression': 0.8}, 'xgboost_noodds': {'max_depth': 2, 'learning_rate': 0.016353734147574295, 'n_estimators': 150, 'subsample': 0.6095422850769381, 'colsample_bytree': 0.8221606165730154}}`
- <= 2016: `{'elo_baseline': {'k_factor': 32.0, 'home_advantage': 50.0, 'season_regression': 0.8}, 'xgboost_noodds': {'max_depth': 2, 'learning_rate': 0.013142215658774681, 'n_estimators': 400, 'subsample': 0.6119291170930143, 'colsample_bytree': 0.8461241624394874}}`
- <= 2017: `{'elo_baseline': {'k_factor': 24.0, 'home_advantage': 50.0, 'season_regression': 0.8}, 'xgboost_noodds': {'max_depth': 2, 'learning_rate': 0.01519511197443681, 'n_estimators': 200, 'subsample': 0.637152156101714, 'colsample_bytree': 0.9546944594985549}}`
- <= 2018: `{'elo_baseline': {'k_factor': 32.0, 'home_advantage': 50.0, 'season_regression': 0.8}, 'xgboost_noodds': {'max_depth': 2, 'learning_rate': 0.015189393512108459, 'n_estimators': 200, 'subsample': 0.6136474126291858, 'colsample_bytree': 0.9352172645811692}}`
- <= 2019: `{'elo_baseline': {'k_factor': 24.0, 'home_advantage': 50.0, 'season_regression': 0.8}, 'xgboost_noodds': {'max_depth': 2, 'learning_rate': 0.012986612747754946, 'n_estimators': 250, 'subsample': 0.6308629436012515, 'colsample_bytree': 0.8386644678128881}}`
- <= 2020: `{'elo_baseline': {'k_factor': 24.0, 'home_advantage': 50.0, 'season_regression': 0.8}, 'xgboost_noodds': {'max_depth': 2, 'learning_rate': 0.013230236291548207, 'n_estimators': 250, 'subsample': 0.6371258496059231, 'colsample_bytree': 0.8569059342943995}}`
- <= 2021: `{'elo_baseline': {'k_factor': 24.0, 'home_advantage': 50.0, 'season_regression': 0.8}, 'xgboost_noodds': {'max_depth': 2, 'learning_rate': 0.01812974446440274, 'n_estimators': 300, 'subsample': 0.9239474719470482, 'colsample_bytree': 0.903928066364986}}`
- <= 2022: `{'elo_baseline': {'k_factor': 24.0, 'home_advantage': 50.0, 'season_regression': 0.8}, 'xgboost_noodds': {'max_depth': 2, 'learning_rate': 0.05324304559750621, 'n_estimators': 100, 'subsample': 0.7818138284584998, 'colsample_bytree': 0.7770834616279213}}`
- <= 2023: `{'elo_baseline': {'k_factor': 24.0, 'home_advantage': 50.0, 'season_regression': 0.8}, 'xgboost_noodds': {'max_depth': 2, 'learning_rate': 0.016362848291311988, 'n_estimators': 450, 'subsample': 0.8720032591696498, 'colsample_bytree': 0.8240713278128758}}`
- <= 2024: `{'elo_baseline': {'k_factor': 24.0, 'home_advantage': 50.0, 'season_regression': 0.8}, 'xgboost_noodds': {'max_depth': 2, 'learning_rate': 0.02398461297326619, 'n_estimators': 300, 'subsample': 0.7157363117995246, 'colsample_bytree': 0.5438188261429256}}`

## Ensemble vs baselines per source-book era (informational; same PASS rule)

Source book per the workbook: pinnacle before 2018-04-01, bet365 after (recorded per row in `odds_snapshots.provenance`).

| model | baseline | n | brier_diff | brier_lo | brier_hi | logloss_diff | logloss_lo | logloss_hi | era |
|---|---|---|---|---|---|---|---|---|---|
| ensemble | elo_baseline | 1422 | -0.0156 | -0.0210 | -0.0102 | -0.0351 | -0.0478 | -0.0217 | bet365 |
| ensemble | bookmaker | 1422 | 0.0086 | 0.0043 | 0.0127 | 0.0212 | 0.0113 | 0.0310 | bet365 |
| ensemble | elo_baseline | 376 | -0.0046 | -0.0179 | 0.0100 | -0.0074 | -0.0409 | 0.0288 | pinnacle |
| ensemble | bookmaker | 376 | 0.0180 | 0.0066 | 0.0294 | 0.0479 | 0.0192 | 0.0804 | pinnacle |

## Paired bootstrap vs baselines (market-eligible matches, negative = model better)

| model | baseline | n | brier_diff | brier_lo | brier_hi | logloss_diff | logloss_lo | logloss_hi |
|---|---|---|---|---|---|---|---|---|
| ensemble | elo_baseline | 1798 | -0.0133 | -0.0184 | -0.0080 | -0.0293 | -0.0416 | -0.0163 |
| ensemble | bookmaker | 1798 | 0.0106 | 0.0066 | 0.0145 | 0.0268 | 0.0168 | 0.0368 |
| logistic_noodds | bookmaker | 1979 | 0.0106 | 0.0067 | 0.0147 | 0.0257 | 0.0168 | 0.0350 |
| logistic_noodds | elo_baseline | 1979 | -0.0135 | -0.0186 | -0.0085 | -0.0315 | -0.0430 | -0.0196 |
| xgboost_noodds | bookmaker | 1979 | 0.0120 | 0.0079 | 0.0161 | 0.0301 | 0.0206 | 0.0397 |
| xgboost_noodds | elo_baseline | 1979 | -0.0122 | -0.0172 | -0.0071 | -0.0270 | -0.0381 | -0.0158 |
| poisson | bookmaker | 1979 | 0.0588 | 0.0493 | 0.0680 | 0.1325 | 0.1117 | 0.1530 |
| poisson | elo_baseline | 1979 | 0.0347 | 0.0268 | 0.0428 | 0.0753 | 0.0584 | 0.0930 |
