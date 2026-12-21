# Meta 花費口徑（2026.12.21.89）

整檔總覽、平台與投放類型、廣告明細、地區、抽獎互動成本及匯出彙總，透過共用
`metrics(..., reports=..., period=...)` 使用已核對的 Meta 整段 API 花費。
Google 原始精度保留；費用比率使用相同花費分子重新計算，不平均每天 CPA。

沿用 .88 的 `meta_spend_audits` 與精確廣告 ID／完整日期集合、幣別、時區檢查。
已核對資料可直接由快照重算，不因版本更新、切頁、篩選或匯出重查廣告 API。
不符合完整核對範圍時，保留逐日參考並顯示未核對警示；不假造整段數值。

`financial_summary` 的總計、平台計及 `finance_period` 依專案假設與整段成本重新
計算服務費、稅與完整成本。廣告後淨利率仍不重扣廣告費。每日財務 `finance_daily`
與每日廣告 `daily_ads`、`daily_platform`、地區每日列保持原始值，不攤入差額。
因此每日列的花費加總可能與整檔 API 有小額差異，匯出中明確標示兩種口徑。

CSV／Excel／JSON 的 platform_summary、combined_summary、activity_summary、
regional_summary 等與主畫面同口徑。保留 `meta_spend_audit`、
`meta_spend_audit_ads` 原始兩份回傳作為核對。下載快取加入計算版本，避免同一快照
仍下載到 .88 的舊彙總檔案。

.88 新增的取證流程維持：只有明確讀取時才取得每則廣告 `time_increment=all_days`，
與 `time_increment=1` 逐日回傳共同保存。日期窗口去重，沒有固定輪詢。
兩份回傳的差額不等於已證明 Meta 內部取整、更正或請求之間更新的原因。

人工測試 92,168／92,166 用於驗證口徑替換、分類／地區／財務／實際首頁及下載報表，
不是額外查詢線上帳號的證明。正式程式沒有寫入這兩個固定金額。
