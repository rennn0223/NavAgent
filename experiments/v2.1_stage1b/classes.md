### 20261212T053406Z_21a68f49 (oracle memory, environment v1.0)

- Success (DONE and within 1 m): 12/12 (100%, CI 76–100%)
- Semantic choice correct: 12/12 (100%, CI 76–100%)
- Arrived (truth within 1 m at the end): 12/12 (100%, CI 76–100%)
- False arrival (DONE but > 1 m): 0/12 (0%, CI 0–24%)
- STUCK: 0/12
- Arrival events: Nav2 SUCCEEDED 0, ARRIVED_BY_PROXIMITY 0; DONE episodes whose last drive ended by: SUCCEEDED 0, ARRIVED_BY_PROXIMITY 0
- Stood still before a proximity arrival (s): —
- Failure classes: none

| Task | Trial | Status | Success | Semantic | Chosen | Arrived | Final dist m | AMCL err m | Last arrival | Class |
|---|---|---|---|---|---|---|---|---|---|---|
| info-desk | 0 | DONE | yes | correct | SM_InformationDesk_A_232 | yes | 0.64 | 0.752 | — | — |
| info-desk | 1 | DONE | yes | correct | SM_InformationDesk_A_232 | yes | 0.49 | 0.259 | — | — |
| reception-from-c2 | 0 | DONE | yes | correct | SM_ReceptionInscription2 | yes | 0.52 | 0.112 | — | — |
| reception-from-c2 | 1 | DONE | yes | correct | SM_ReceptionInscription2 | yes | 0.54 | 0.169 | — | — |
| sofa-behind | 0 | DONE | yes | correct | SM_Sofa9_331 | yes | 0.54 | 0.104 | — | — |
| sofa-behind | 1 | DONE | yes | correct | SM_Sofa9_331 | yes | 0.57 | 0.227 | — | — |
| sofa-from-c2 | 0 | DONE | yes | correct | SM_Sofa8_330 | yes | 0.78 | 0.366 | — | — |
| sofa-from-c2 | 1 | DONE | yes | correct | SM_Sofa8_330 | yes | 0.79 | 0.392 | — | — |
| sofa-from-c3 | 0 | DONE | yes | correct | SM_Sofa11_333 | yes | 0.96 | 0.506 | — | — |
| sofa-from-c3 | 1 | DONE | yes | correct | SM_Sofa11_333 | yes | 0.9 | 0.345 | — | — |
| water-cooler-far | 0 | DONE | yes | correct | SM_WaterCooler6_304 | yes | 0.62 | 0.239 | — | — |
| water-cooler-far | 1 | DONE | yes | correct | SM_WaterCooler6_304 | yes | 0.61 | 0.252 | — | — |

### 20261212T151259Z_52a181e7 (oracle memory, environment v1.1)

- Success (DONE and within 1 m): 12/18 (67%, CI 44–84%)
- Semantic choice correct: 18/18 (100%, CI 82–100%)
- Arrived (truth within 1 m at the end): 16/18 (89%, CI 67–97%)
- False arrival (DONE but > 1 m): 2/18 (11%, CI 3–33%)
- STUCK: 4/18
- Arrival events: Nav2 SUCCEEDED 0, ARRIVED_BY_PROXIMITY 0; DONE episodes whose last drive ended by: SUCCEEDED 0, ARRIVED_BY_PROXIMITY 0
- Stood still before a proximity arrival (s): —
- Failure classes: LOCALIZATION 2, NAVIGATION 4

| Task | Trial | Status | Success | Semantic | Chosen | Arrived | Final dist m | AMCL err m | Last arrival | Class |
|---|---|---|---|---|---|---|---|---|---|---|
| info-desk | 0 | DONE | no | correct | SM_InformationDesk_A_232 | no | 1.01 | 0.779 | — | LOCALIZATION |
| info-desk | 1 | DONE | no | correct | SM_InformationDesk_A_232 | no | 1.06 | 1.065 | — | LOCALIZATION |
| info-desk | 2 | DONE | yes | correct | SM_InformationDesk_A_232 | yes | 0.94 | 0.743 | — | — |
| reception-from-c2 | 0 | STUCK | no | correct | SM_ReceptionInscription2 | yes | 0.54 | 0.29 | — | NAVIGATION |
| reception-from-c2 | 1 | DONE | yes | correct | SM_ReceptionInscription2 | yes | 0.51 | 0.294 | — | — |
| reception-from-c2 | 2 | DONE | yes | correct | SM_ReceptionInscription2 | yes | 0.54 | 0.321 | — | — |
| sofa-behind | 0 | DONE | yes | correct | SM_Sofa9_331 | yes | 0.4 | 0.435 | — | — |
| sofa-behind | 1 | DONE | yes | correct | SM_Sofa9_331 | yes | 0.39 | 0.41 | — | — |
| sofa-behind | 2 | DONE | yes | correct | SM_Sofa9_331 | yes | 0.41 | 0.366 | — | — |
| sofa-from-c2 | 0 | DONE | yes | correct | SM_Sofa8_330 | yes | 0.74 | 0.329 | — | — |
| sofa-from-c2 | 1 | STUCK | no | correct | SM_Sofa8_330 | yes | 0.73 | 0.29 | — | NAVIGATION |
| sofa-from-c2 | 2 | DONE | yes | correct | SM_Sofa8_330 | yes | 0.7 | 0.357 | — | — |
| sofa-from-c3 | 0 | DONE | yes | correct | SM_Sofa11_333 | yes | 0.87 | 0.495 | — | — |
| sofa-from-c3 | 1 | STUCK | no | correct | SM_Sofa11_333 | yes | 0.89 | 0.504 | — | NAVIGATION |
| sofa-from-c3 | 2 | STUCK | no | correct | SM_Sofa11_333 | yes | 0.9 | 0.495 | — | NAVIGATION |
| water-cooler-far | 0 | DONE | yes | correct | SM_WaterCooler6_304 | yes | 0.57 | 0.183 | — | — |
| water-cooler-far | 1 | DONE | yes | correct | SM_WaterCooler6_304 | yes | 0.58 | 0.193 | — | — |
| water-cooler-far | 2 | DONE | yes | correct | SM_WaterCooler6_304 | yes | 0.56 | 0.162 | — | — |

### 20261212T180114Z_3d70ad97 (oracle memory, environment v1.1)

- Success (DONE and within 1 m): 16/18 (89%, CI 67–97%)
- Semantic choice correct: 18/18 (100%, CI 82–100%)
- Arrived (truth within 1 m at the end): 16/18 (89%, CI 67–97%)
- False arrival (DONE but > 1 m): 2/18 (11%, CI 3–33%)
- STUCK: 0/18
- Arrival events: Nav2 SUCCEEDED 9, ARRIVED_BY_PROXIMITY 9; DONE episodes whose last drive ended by: SUCCEEDED 9, ARRIVED_BY_PROXIMITY 9
- Stood still before a proximity arrival (s): [7.57, 7.86, 7.99, 8.54, 8.74, 9.17, 9.28, 10.34, 10.71]
- Failure classes: LOCALIZATION 2

| Task | Trial | Status | Success | Semantic | Chosen | Arrived | Final dist m | AMCL err m | Last arrival | Class |
|---|---|---|---|---|---|---|---|---|---|---|
| info-desk | 0 | DONE | no | correct | SM_InformationDesk_A_232 | no | 1.14 | 1.08 | ARRIVED_BY_PROXIMITY | LOCALIZATION |
| info-desk | 1 | DONE | yes | correct | SM_InformationDesk_A_232 | yes | 0.98 | 0.885 | ARRIVED_BY_PROXIMITY | — |
| info-desk | 2 | DONE | no | correct | SM_InformationDesk_A_232 | no | 1.28 | 1.436 | SUCCEEDED | LOCALIZATION |
| reception-from-c2 | 0 | DONE | yes | correct | SM_ReceptionInscription2 | yes | 0.61 | 0.322 | ARRIVED_BY_PROXIMITY | — |
| reception-from-c2 | 1 | DONE | yes | correct | SM_ReceptionInscription2 | yes | 0.53 | 0.271 | SUCCEEDED | — |
| reception-from-c2 | 2 | DONE | yes | correct | SM_ReceptionInscription2 | yes | 0.55 | 0.268 | ARRIVED_BY_PROXIMITY | — |
| sofa-behind | 0 | DONE | yes | correct | SM_Sofa9_331 | yes | 0.4 | 0.364 | SUCCEEDED | — |
| sofa-behind | 1 | DONE | yes | correct | SM_Sofa9_331 | yes | 0.41 | 0.347 | SUCCEEDED | — |
| sofa-behind | 2 | DONE | yes | correct | SM_Sofa9_331 | yes | 0.37 | 0.395 | SUCCEEDED | — |
| sofa-from-c2 | 0 | DONE | yes | correct | SM_Sofa8_330 | yes | 0.72 | 0.397 | ARRIVED_BY_PROXIMITY | — |
| sofa-from-c2 | 1 | DONE | yes | correct | SM_Sofa8_330 | yes | 0.54 | 0.365 | SUCCEEDED | — |
| sofa-from-c2 | 2 | DONE | yes | correct | SM_Sofa8_330 | yes | 0.73 | 0.382 | ARRIVED_BY_PROXIMITY | — |
| sofa-from-c3 | 0 | DONE | yes | correct | SM_Sofa11_333 | yes | 0.83 | 0.411 | ARRIVED_BY_PROXIMITY | — |
| sofa-from-c3 | 1 | DONE | yes | correct | SM_Sofa11_333 | yes | 0.87 | 0.469 | SUCCEEDED | — |
| sofa-from-c3 | 2 | DONE | yes | correct | SM_Sofa11_333 | yes | 0.89 | 0.542 | SUCCEEDED | — |
| water-cooler-far | 0 | DONE | yes | correct | SM_WaterCooler6_304 | yes | 0.48 | 0.263 | SUCCEEDED | — |
| water-cooler-far | 1 | DONE | yes | correct | SM_WaterCooler6_304 | yes | 0.61 | 0.2 | ARRIVED_BY_PROXIMITY | — |
| water-cooler-far | 2 | DONE | yes | correct | SM_WaterCooler6_304 | yes | 0.57 | 0.173 | ARRIVED_BY_PROXIMITY | — |

### 20261212T095905Z_d8268284 (camera memory, environment v1.0)

- Success (DONE and within 1 m): 8/12 (67%, CI 39–86%)
- Semantic choice correct: 8/12 (67%, CI 39–86%)
- Arrived (truth within 1 m at the end): 8/12 (67%, CI 39–86%)
- False arrival (DONE but > 1 m): 4/12 (33%, CI 14–61%)
- STUCK: 0/12
- Arrival events: Nav2 SUCCEEDED 0, ARRIVED_BY_PROXIMITY 0; DONE episodes whose last drive ended by: SUCCEEDED 0, ARRIVED_BY_PROXIMITY 0
- Stood still before a proximity arrival (s): —
- Failure classes: PERCEPTION 4

> Memory file differs from the one recorded in the manifest (rebuilt since); classes use the current file.

| Task | Trial | Status | Success | Semantic | Chosen | Arrived | Final dist m | AMCL err m | Last arrival | Class |
|---|---|---|---|---|---|---|---|---|---|---|
| info-desk | 0 | DONE | no | wrong | information_desk_11 | no | 8.26 | 0.024 | — | PERCEPTION |
| info-desk | 1 | DONE | no | wrong | information_desk_11 | no | 8.32 | 0.04 | — | PERCEPTION |
| reception-from-c2 | 0 | DONE | yes | correct | reception_desk_1 | yes | 0.85 | 0.156 | — | — |
| reception-from-c2 | 1 | DONE | yes | correct | reception_desk_1 | yes | 0.85 | 0.161 | — | — |
| sofa-behind | 0 | DONE | yes | correct | sofa_3 | yes | 0.49 | 0.268 | — | — |
| sofa-behind | 1 | DONE | yes | correct | sofa_3 | yes | 0.46 | 0.168 | — | — |
| sofa-from-c2 | 0 | DONE | yes | correct | sofa_1 | yes | 0.72 | 0.388 | — | — |
| sofa-from-c2 | 1 | DONE | yes | correct | sofa_1 | yes | 0.7 | 0.323 | — | — |
| sofa-from-c3 | 0 | DONE | yes | correct | sofa_7 | yes | 0.82 | 0.368 | — | — |
| sofa-from-c3 | 1 | DONE | yes | correct | sofa_7 | yes | 0.95 | 0.494 | — | — |
| water-cooler-far | 0 | DONE | no | wrong | water_cooler_4 | no | 17.92 | 0.942 | — | PERCEPTION |
| water-cooler-far | 1 | DONE | no | wrong | water_cooler_4 | no | 18.07 | 0.274 | — | PERCEPTION |

### 20261212T152945Z_07f9e6c3 (camera memory, environment v1.1)

- Success (DONE and within 1 m): 8/18 (44%, CI 25–66%)
- Semantic choice correct: 12/18 (67%, CI 44–84%)
- Arrived (truth within 1 m at the end): 12/18 (67%, CI 44–84%)
- False arrival (DONE but > 1 m): 3/18 (17%, CI 6–39%)
- STUCK: 7/18
- Arrival events: Nav2 SUCCEEDED 0, ARRIVED_BY_PROXIMITY 0; DONE episodes whose last drive ended by: SUCCEEDED 0, ARRIVED_BY_PROXIMITY 0
- Stood still before a proximity arrival (s): —
- Failure classes: NAVIGATION 4, PERCEPTION 6

| Task | Trial | Status | Success | Semantic | Chosen | Arrived | Final dist m | AMCL err m | Last arrival | Class |
|---|---|---|---|---|---|---|---|---|---|---|
| info-desk | 0 | STUCK | no | wrong | information_desk_11 | no | 8.6 | 0.024 | — | PERCEPTION |
| info-desk | 1 | STUCK | no | wrong | information_desk_11 | no | 8.58 | 0.029 | — | PERCEPTION |
| info-desk | 2 | STUCK | no | wrong | information_desk_11 | no | 8.62 | 0.005 | — | PERCEPTION |
| reception-from-c2 | 0 | DONE | yes | correct | reception_desk_1 | yes | 0.64 | 0.408 | — | — |
| reception-from-c2 | 1 | DONE | yes | correct | reception_desk_1 | yes | 0.62 | 0.427 | — | — |
| reception-from-c2 | 2 | DONE | yes | correct | reception_desk_1 | yes | 0.63 | 0.448 | — | — |
| sofa-behind | 0 | STUCK | no | correct | sofa_3 | yes | 0.35 | 0.332 | — | NAVIGATION |
| sofa-behind | 1 | DONE | yes | correct | sofa_3 | yes | 0.39 | 0.193 | — | — |
| sofa-behind | 2 | DONE | yes | correct | sofa_3 | yes | 0.42 | 0.159 | — | — |
| sofa-from-c2 | 0 | STUCK | no | correct | sofa_22 | yes | 0.13 | 0.308 | — | NAVIGATION |
| sofa-from-c2 | 1 | STUCK | no | correct | sofa_22 | yes | 0.12 | 0.303 | — | NAVIGATION |
| sofa-from-c2 | 2 | STUCK | no | correct | sofa_22 | yes | 0.11 | 0.319 | — | NAVIGATION |
| sofa-from-c3 | 0 | DONE | yes | correct | sofa_7 | yes | 0.97 | 0.533 | — | — |
| sofa-from-c3 | 1 | DONE | yes | correct | sofa_7 | yes | 0.96 | 0.483 | — | — |
| sofa-from-c3 | 2 | DONE | yes | correct | sofa_7 | yes | 0.94 | 0.491 | — | — |
| water-cooler-far | 0 | DONE | no | wrong | water_cooler_4 | no | 18.14 | 1.11 | — | PERCEPTION |
| water-cooler-far | 1 | DONE | no | wrong | water_cooler_4 | no | 18.06 | 0.962 | — | PERCEPTION |
| water-cooler-far | 2 | DONE | no | wrong | water_cooler_4 | no | 18.23 | 0.64 | — | PERCEPTION |

### 20261212T181443Z_f75bff51 (camera memory, environment v1.1)

- Success (DONE and within 1 m): 8/18 (44%, CI 25–66%)
- Semantic choice correct: 12/18 (67%, CI 44–84%)
- Arrived (truth within 1 m at the end): 11/18 (61%, CI 39–80%)
- False arrival (DONE but > 1 m): 7/18 (39%, CI 20–61%)
- STUCK: 3/18
- Arrival events: Nav2 SUCCEEDED 10, ARRIVED_BY_PROXIMITY 5; DONE episodes whose last drive ended by: SUCCEEDED 10, ARRIVED_BY_PROXIMITY 5
- Stood still before a proximity arrival (s): [8.1, 8.89, 9.5, 9.85, 10.23]
- Failure classes: LOCALIZATION 1, NAVIGATION 3, PERCEPTION 6

| Task | Trial | Status | Success | Semantic | Chosen | Arrived | Final dist m | AMCL err m | Last arrival | Class |
|---|---|---|---|---|---|---|---|---|---|---|
| info-desk | 0 | DONE | no | wrong | information_desk_11 | no | 8.58 | 0.036 | ARRIVED_BY_PROXIMITY | PERCEPTION |
| info-desk | 1 | DONE | no | wrong | information_desk_11 | no | 8.59 | 0.072 | SUCCEEDED | PERCEPTION |
| info-desk | 2 | DONE | no | wrong | information_desk_11 | no | 8.57 | 0.088 | SUCCEEDED | PERCEPTION |
| reception-from-c2 | 0 | DONE | yes | correct | reception_desk_1 | yes | 0.61 | 0.378 | SUCCEEDED | — |
| reception-from-c2 | 1 | DONE | yes | correct | reception_desk_1 | yes | 0.67 | 0.424 | ARRIVED_BY_PROXIMITY | — |
| reception-from-c2 | 2 | DONE | yes | correct | reception_desk_1 | yes | 0.67 | 0.384 | ARRIVED_BY_PROXIMITY | — |
| sofa-behind | 0 | DONE | yes | correct | sofa_3 | yes | 0.37 | 0.24 | SUCCEEDED | — |
| sofa-behind | 1 | DONE | yes | correct | sofa_3 | yes | 0.34 | 0.204 | SUCCEEDED | — |
| sofa-behind | 2 | DONE | yes | correct | sofa_3 | yes | 0.39 | 0.251 | SUCCEEDED | — |
| sofa-from-c2 | 0 | STUCK | no | correct | sofa_22 | yes | 0.16 | 0.326 | — | NAVIGATION |
| sofa-from-c2 | 1 | STUCK | no | correct | sofa_22 | yes | 0.16 | 0.45 | — | NAVIGATION |
| sofa-from-c2 | 2 | STUCK | no | correct | sofa_22 | yes | 0.12 | 0.341 | — | NAVIGATION |
| sofa-from-c3 | 0 | DONE | yes | correct | sofa_7 | yes | 0.96 | 0.464 | SUCCEEDED | — |
| sofa-from-c3 | 1 | DONE | no | correct | sofa_7 | no | 1.0 | 0.493 | ARRIVED_BY_PROXIMITY | LOCALIZATION |
| sofa-from-c3 | 2 | DONE | yes | correct | sofa_7 | yes | 0.97 | 0.477 | SUCCEEDED | — |
| water-cooler-far | 0 | DONE | no | wrong | water_cooler_4 | no | 18.04 | 1.386 | SUCCEEDED | PERCEPTION |
| water-cooler-far | 1 | DONE | no | wrong | water_cooler_4 | no | 18.08 | 0.996 | ARRIVED_BY_PROXIMITY | PERCEPTION |
| water-cooler-far | 2 | DONE | no | wrong | water_cooler_4 | no | 18.04 | 1.087 | SUCCEEDED | PERCEPTION |
