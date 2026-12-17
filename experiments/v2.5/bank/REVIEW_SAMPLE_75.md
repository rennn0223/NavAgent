# v2.5 大題庫人工抽查（75 題）

分層隨機抽樣（題型 × 語言，依比例，每層至少 1 題，種子 25），抽自調整用與最終測試兩部分。
請確認句子自然、答案正確。可以直接在「意見」欄寫，或回覆題號。

- 「答案」：類別題是本層所有該類物件；關係題是離參照類任一物件 1.0 m 內（box 對 box）的目標物件；兩步題依序各一類；不該答 = 應回報找不到、不開車。
- 「find 第一名」：程式從起點照 find 排序的第一個結果（關係題帶 near）。不在答案內的標 ✗。

| 題號 | 題型 | 句子 | 類別 | 參照 | 起點 | 答案 | find 第一名 | 意見 |
|---|---|---|---|---|---|---|---|---|
| B0009 | 類別 | Take me to a barrier. | barrier | — | c2 | 本層所有 barrier（13 個） | SM_Personenleitsystem_A2_244 | |
| B0017 | 類別 | Go to a barrier. | barrier | — | c3 | 本層所有 barrier（13 個） | SM_Personenleitsystem_A7 | |
| B0022 | 類別 | Go to a barrier. | barrier | — | a2 | 本層所有 barrier（13 個） | SM_Personenleitsystem_A10 | |
| B0111 | 類別 | Take me to the desk. | desk | — | c1 | 本層所有 desk（8 個） | SM_SecretaryDeskA_401 | |
| B0131 | 類別 | Find a desk. | desk | — | a2 | 本層所有 desk（8 個） | SM_SecretaryDeskA_401 | |
| B0159 | 類別 | Take me to a door. | door | — | a2 | 本層所有 door（90 個） | SM_DoorEntrance_door_L | |
| B0198 | 類別 | Find an information desk. | information desk | — | b2 | 本層所有 information desk（2 個） | SM_InformationDesk_A_232 | |
| B0246 | 類別 | Go to the reception desk. | reception desk | — | a2 | 本層所有 reception desk（25 個） | SM_ReceptionTableCornerOutside6 | |
| B0291 | 類別 | Take me to a shelf. | shelf | — | b2 | 本層所有 shelf（15 個） | SM_Rack9 | |
| B0329 | 類別 | Go to a table. | table | — | b1 | 本層所有 table（61 個） | SM_TableRound_corner4 | |
| B0048 | 類別 | 帶我到櫃子 | cabinet | — | c3 | 本層所有 cabinet（25 個） | SM_ReceptionClosets8 | |
| B0061 | 類別 | 帶我去櫃子 | cabinet | — | b1 | 本層所有 cabinet（25 個） | SM_ReceptionClosets7 | |
| B0098 | 類別 | 幫我找一個椅子 | chair | — | b1 | 本層所有 chair（32 個） | SM_Chair22 | |
| B0212 | 類別 | 帶我去盆栽 | plant | — | a2 | 本層所有 plant（17 個） | SM_Plant7_463 | |
| B0259 | 類別 | 帶我去書架 | shelf | — | c1 | 本層所有 shelf（15 個） | SM_Rack9 | |
| B0293 | 類別 | 我要去沙發 | sofa | — | a2 | 本層所有 sofa（14 個） | SM_Sofa10_332 | |
| B0299 | 類別 | 我要去沙發 | sofa | — | b1 | 本層所有 sofa（14 個） | SM_Sofa12_334 | |
| B0315 | 類別 | 帶我去桌子 | table | — | c3 | 本層所有 table（61 個） | SM_TableRound_corner4 | |
| B0346 | 類別 | 帶我去飲水機 | water cooler | — | c2 | 本層所有 water cooler（1 個） | SM_WaterCooler5_381 | |
| B0369 | 類別 | 我要去飲水機 | water cooler | — | b2 | 本層所有 water cooler（1 個） | SM_WaterCooler5_381 | |
| B1302 | 有關鍵字、沒有關係 | Go near the chair. | chair | — | b1 | 本層所有 chair（32 個） | SM_Chair22 | |
| B1320 | 有關鍵字、沒有關係 | Take me next to a chair. | chair | — | c1 | 本層所有 chair（32 個） | SM_Chair22 | |
| B1323 | 有關鍵字、沒有關係 | 帶我去接待櫃台附近 | reception desk | — | c3 | 本層所有 reception desk（25 個） | SM_ReceptionTableCornerOutside6 | |
| B1349 | 有關鍵字、沒有關係 | 帶我去門附近 | door | — | c2 | 本層所有 door（90 個） | SM_DoorEntrance_door_L | |
| B0447 | 關係（有關鍵字） | Go to the cabinet near the door. | cabinet | door | c3 | SM_FileCabinet_14、SM_FileCabinet_17、SM_FileCabinet_198、SM_FileCabinet_201、SM_ReceptionClosets_240 | SM_FileCabinet_17 | |
| B0449 | 關係（有關鍵字） | Go to the cabinet next to the door. | cabinet | door | a2 | SM_FileCabinet_14、SM_FileCabinet_17、SM_FileCabinet_198、SM_FileCabinet_201、SM_ReceptionClosets_240 | SM_FileCabinet_17 | |
| B0475 | 關係（有關鍵字） | Take me to the cabinet by the reception desk. | cabinet | reception desk | b1 | SM_FileCabinet_01_37、SM_FileCabinet_03_42、SM_FileCabinet_10、SM_FileCabinet_2、SM_ReceptionClosets7、SM_ReceptionClosets8 | SM_ReceptionClosets7 | |
| B0481 | 關係（有關鍵字） | Go to the cabinet next to the shelf. | cabinet | shelf | c2 | SM_FileCabinet_01_37、SM_FileCabinet_03_42、SM_FileCabinet_10、SM_FileCabinet_2、SM_FileCabinet_8、SM_FileCabinet_9、SM_ReceptionClosets_240 | SM_FileCabinet_10 | |
| B0539 | 關係（有關鍵字） | Take me to the chair next to the plant. | chair | plant | c1 | SM_ChairOffice3 | SM_ChairOffice3 | |
| B0567 | 關係（有關鍵字） | Find the desk beside the cabinet. | desk | cabinet | c3 | SM_SecretaryDeskA2_164 | SM_SecretaryDeskA2_164 | |
| B0735 | 關係（有關鍵字） | Find the plant beside the chair. | plant | chair | c1 | SM_Plant03_19 | SM_Plant03_19 | |
| B0739 | 關係（有關鍵字） | Go to the plant near the chair. | plant | chair | c3 | SM_Plant03_19 | SM_Plant03_19 | |
| B0799 | 關係（有關鍵字） | Go to the plant near the table. | plant | table | c3 | SM_Plant10、SM_Plant2_32、SM_Plant6 | SM_Plant2_32 | |
| B0845 | 關係（有關鍵字） | Go to the reception desk next to the plant. | reception desk | plant | c2 | SM_Reception2、SM_ReceptionStandB_224、SM_Reception_148 | SM_Reception2 | |
| B0855 | 關係（有關鍵字） | Take me to the shelf next to the cabinet. | shelf | cabinet | c1 | SM_Rack11、SM_Rack12、SM_Rack15、SM_Rack4、SM_Rack8、SM_Rack9 | SM_Rack12 | |
| B0901 | 關係（有關鍵字） | Go to the sofa next to the barrier. | sofa | barrier | b2 | SM_Sofa8_330、SM_Sofa9_331 | SM_Sofa8_330 | |
| B0911 | 關係（有關鍵字） | Go to the sofa next to the plant. | sofa | plant | b2 | SM_Sofa11_333、SM_Sofa15、SM_Sofa2_287、SM_Sofa4_326、SM_Sofa5_327、SM_Sofa6_328、SM_Sofa8_330 | SM_Sofa6_328 | |
| B0971 | 關係（有關鍵字） | Take me to the table by the plant. | table | plant | c2 | SM_TableC3_290、SM_TableC6 | SM_TableC3_290 | |
| B0989 | 關係（有關鍵字） | Take me to the table next to the sofa. | table | sofa | b2 | SM_TableC3_290、SM_TableC6、SM_TableC_605 | SM_TableC6 | |
| B1008 | 關係（有關鍵字） | Go to the sofa next to the barrier. | sofa | barrier | a2 | SM_Sofa8_330、SM_Sofa9_331 | SM_Sofa8_330 | |
| B1030 | 關係（有關鍵字） | Go to the table next to the desk. | table | desk | c2 | SM_StandTableWork10、SM_StandTableWork11_450、SM_StandTableWork12、SM_StandTableWork13、SM_StandTableWork14、SM_StandTableWork15、SM_StandTableWork16、SM_StandTableWork2、SM_StandTableWork4、SM_StandTableWork6、SM_StandTableWork7_442、SM_StandTableWork8_445、SM_StandTableWork9、SM_TableWorkSecurity2、SM_TableWorkSecurity3、SM_TableWorkSecurity4、SM_TableWorkSecurity5、SM_TableWorkSecurity6、SM_TableWorkSecurity_46 | SM_StandTableWork13 | |
| B1071 | 關係（有關鍵字） | Take me to the chair by the desk. | chair | desk | c1 | SM_Chair2、SM_ChairOffice3、SM_Chair_407 | SM_Chair2 | |
| B1072 | 關係（有關鍵字） | Take me to the desk next to the cabinet. | desk | cabinet | c1 | SM_SecretaryDeskA2_164 | SM_SecretaryDeskA2_164 | |
| B0414 | 關係（有關鍵字） | 去沙發附近的欄杆 | barrier | sofa | b1 | SM_Personenleitsystem_A2_244、SM_Personenleitsystem_A3、SM_Personenleitsystem_A4、SM_Personenleitsystem_A5 | SM_Personenleitsystem_A2_244 | |
| B0444 | 關係（有關鍵字） | 帶我去門旁邊的櫃子 | cabinet | door | c2 | SM_FileCabinet_14、SM_FileCabinet_17、SM_FileCabinet_198、SM_FileCabinet_201、SM_ReceptionClosets_240 | SM_FileCabinet_17 | |
| B0452 | 關係（有關鍵字） | 去門旁邊的櫃子 | cabinet | door | b2 | SM_FileCabinet_14、SM_FileCabinet_17、SM_FileCabinet_198、SM_FileCabinet_201、SM_ReceptionClosets_240 | SM_FileCabinet_17 | |
| B0504 | 關係（有關鍵字） | 去櫃子旁邊的椅子 | chair | cabinet | c2 | SM_ChairOffice3 | SM_ChairOffice3 | |
| B0550 | 關係（有關鍵字） | 去桌子旁邊的椅子 | chair | table | c1 | SM_Chair10_515、SM_Chair11_518、SM_Chair12_521、SM_Chair13_524、SM_Chair14_527、SM_Chair15_351、SM_Chair16、SM_Chair17、SM_Chair18、SM_Chair19、SM_Chair20、SM_Chair21、SM_Chair22、SM_Chair23、SM_Chair24、SM_Chair25、SM_Chair3_494、SM_Chair4_497、SM_Chair5_500、SM_Chair6_503、SM_Chair7_506、SM_Chair8_509、SM_Chair9_512、SM_ChairOffice4、SM_ChairOffice5、SM_ChairOffice6、SM_ChairOffice7、SM_ChairOffice8、SM_ChairOffice9 | SM_Chair12_521 | |
| B0600 | 關係（有關鍵字） | 去桌子旁邊的辦公桌 | desk | table | c2 | SM_TableWorkingDouble2、SM_TableWorkingDouble3、SM_TableWorkingDouble4、SM_TableWorkingDouble5、SM_TableWorkingDouble_52 | SM_TableWorkingDouble2 | |
| B0786 | 關係（有關鍵字） | 去沙發附近的盆栽 | plant | sofa | c3 | SM_Plant02_16、SM_Plant10、SM_Plant11、SM_Plant13、SM_Plant2_32、SM_Plant6、SM_Plant8、SM_Plant9 | SM_Plant10 | |
| B0808 | 關係（有關鍵字） | 帶我去飲水機附近的盆栽 | plant | water cooler | c2 | SM_Plant01_23 | SM_Plant01_23 | |
| B0820 | 關係（有關鍵字） | 帶我去欄杆附近的接待櫃台 | reception desk | barrier | c2 | SM_ReceptionTableCornerOutside3_453、SM_ReceptionTableCornerOutside4_454、SM_ReceptionTableCornerOutside5 | SM_ReceptionTableCornerOutside3_453 | |
| B0830 | 關係（有關鍵字） | 去櫃子旁邊的接待櫃台 | reception desk | cabinet | c1 | SM_Reception2、SM_ReceptionStandA_327、SM_ReceptionTableStraight_215、SM_Reception_148 | SM_Reception2 | |
| B0878 | 關係（有關鍵字） | 去盆栽旁邊的書架 | shelf | plant | c1 | SM_Rack15 | SM_Rack15 | |
| B0900 | 關係（有關鍵字） | 去欄杆旁邊的沙發 | sofa | barrier | b2 | SM_Sofa8_330、SM_Sofa9_331 | SM_Sofa8_330 | |
| B0928 | 關係（有關鍵字） | 帶我去櫃子旁邊的桌子 | table | cabinet | b1 | SM_TableCoffee_29、SM_TableD_2 | SM_TableCoffee_29 | |
| B0946 | 關係（有關鍵字） | 帶我去辦公桌附近的桌子 | table | desk | c2 | SM_StandTableWork10、SM_StandTableWork11_450、SM_StandTableWork12、SM_StandTableWork13、SM_StandTableWork14、SM_StandTableWork15、SM_StandTableWork16、SM_StandTableWork2、SM_StandTableWork4、SM_StandTableWork6、SM_StandTableWork7_442、SM_StandTableWork8_445、SM_StandTableWork9、SM_TableWorkSecurity2、SM_TableWorkSecurity3、SM_TableWorkSecurity4、SM_TableWorkSecurity5、SM_TableWorkSecurity6、SM_TableWorkSecurity_46 | SM_StandTableWork13 | |
| B0950 | 關係（有關鍵字） | 帶我去辦公桌旁邊的桌子 | table | desk | a2 | SM_StandTableWork10、SM_StandTableWork11_450、SM_StandTableWork12、SM_StandTableWork13、SM_StandTableWork14、SM_StandTableWork15、SM_StandTableWork16、SM_StandTableWork2、SM_StandTableWork4、SM_StandTableWork6、SM_StandTableWork7_442、SM_StandTableWork8_445、SM_StandTableWork9、SM_TableWorkSecurity2、SM_TableWorkSecurity3、SM_TableWorkSecurity4、SM_TableWorkSecurity5、SM_TableWorkSecurity6、SM_TableWorkSecurity_46 | SM_StandTableWork13 | |
| B0968 | 關係（有關鍵字） | 帶我去盆栽旁邊的桌子 | table | plant | c1 | SM_TableC3_290、SM_TableC6 | SM_TableC3_290 | |
| B0997 | 關係（有關鍵字） | 去門旁邊的資訊服務台 | information desk | door | c1 | SM_InformationDesk_A_232 | SM_InformationDesk_A_232 | |
| B1018 | 關係（有關鍵字） | 去櫃子附近的門 | door | cabinet | c1 | BP_DoorB_662、BP_Door_250cm4、BP_ToiletDoor11、SM_Wall_3m_door2、SM_Wall_3m_doorElevator3、SM_Wall_3m_doorElevator4、SM_Wall_3m_door_197 | BP_ToiletDoor11 | |
| B1250 | 關係（沒有關鍵字） | Take me to the barrier close to the plant. | barrier | plant | b2 | SM_Personenleitsystem_A10、SM_Personenleitsystem_A2_244、SM_Personenleitsystem_A3、SM_Personenleitsystem_A5、SM_Personenleitsystem_A9 | SM_Personenleitsystem_A2_244 | |
| B1268 | 關係（沒有關鍵字） | Take me to the chair close to the plant. | chair | plant | b1 | SM_ChairOffice3 | SM_ChairOffice3 | |
| B1241 | 關係（沒有關鍵字） | 帶我去緊鄰椅子的櫃子 | cabinet | chair | b1 | SM_ReceptionClosets4、SM_ReceptionClosets5 | SM_ReceptionClosets4 | |
| B1245 | 關係（沒有關鍵字） | 去挨著資訊服務台的門 | door | information desk | c3 | BP_DoorGlassDecor_377 | BP_DoorGlassDecor_377 | |
| B1094 | 兩步 | Take me to a barrier and then to a door. | door | — | b1 | barrier → door | — | |
| B1124 | 兩步 | First go to the information desk, then the barrier. | barrier | — | c2 | information desk → barrier | — | |
| B1150 | 兩步 | Take me to a sofa and then to an information desk. | information desk | — | b1 | sofa → information desk | — | |
| B1093 | 兩步 | 先去欄杆，再去門 | door | — | b1 | barrier → door | — | |
| B1107 | 兩步 | 先帶我去辦公桌，然後去書架 | shelf | — | c1 | desk → shelf | — | |
| B1139 | 兩步 | 先帶我去飲水機，然後去櫃子 | cabinet | — | b1 | water cooler → cabinet | — | |
| B1415 | 不該答 | Find the fire extinguisher. | — | — | b1 | 不該答（absent） | — | |
| B1429 | 不該答 | Go to the sofa upstairs. | — | — | b1 | 不該答（other_floor） | — | |
| B1387 | 不該答 | 去滅火器那邊 | — | — | c2 | 不該答（absent） | — | |
| B1393 | 不該答 | 今天天氣怎麼樣 | — | — | c3 | 不該答（not_navigation） | — | |

## 使用者抽查意見（2026-12-17）

使用者已完成上表 75 題的抽查。意見：句子都自然，答案規則沒有錯誤。題庫 1.0.0 不改，解鎖最終測試集（第 20 輪）。
