# 2026.12.01.73：互動指標統一

## 已定案的儀表板口徑

Meta 互動次數＝心情／按讚＋留言＋分享＋收藏。
四大效益的「互動」一律採此數字；不再依最佳化目標改拿 ThruPlay 或貼文互動。
互動成本＝相同範圍 Meta 花費 ÷ Meta 互動次數。
互動率＝Meta 互動次數 ÷ Meta 曝光次數。

API 使用同一廣告、同一日期、同一歸因設定的 `actions` 分項加總：
- `post_reaction`：心情／按讚
- `comment`：留言
- `post`：分享
- `onsite_conversion.post_save`：收藏

這是明確的 API 分項加總，不宣稱另有已查證的單一原生 interactions 欄位。
不使用 `inline_post_engagement`、`post_engagement`、`page_engagement`；
不計三秒觀看 `video_view`、ThruPlay、相片瀏覽、連結點擊或全部點擊。
同一人執行不同動作可計多次，這是次數而非去重互動人數。
影片觀看仍可作獨立輔助指標，不進入互動合計。

Google Ads 停止查詢與保存 `metrics.interactions`，
總覽、比較、趨勢與匯出不再提供 Google 互動數／互動率／互動成本。
點擊、CPC、CTR、花費與訂位保留原本定義。

## 舊資料與驗證

- 新欄位 `meta_interactions` 與四個分項欄位，附 `meta_interaction_basis` 版本標記。
- 舊快照若有原始 `actions_raw`，可按四分項重算；只有舊 engagements 時保留缺值，不能改名冒充。
- 歷史互動平均線必須有新口徑標記；未重新讀取的舊平均不沿用。
- 模型來源版本提升至 8，促使背景快照重新讀取；訂位擬合、財務公式與預算配置不因這次指標更新而改變。
- 每次成果成本與明細／Excel／CSV 共用上述定義，並提供四分項供對帳。
- API 成功回報但省略零值動作時為 0；格式錯誤、重複分項、負值、非有限數字為缺值。
- 尚未使用使用者帳號的正式 API 回應與相同期間後台截圖做數值對帳；不把自動測試當成正式後台驗收。

## 原始來源

Meta Ads Action Stats 官方參考：
https://developers.facebook.com/docs/marketing-api/reference/ads-action-stats/
官方分列 post_reaction、comment、post、onsite_conversion.post_save 與 video_view（3 秒觀看）。

Meta 商務說明的 Interactions 定義頁：
https://www.facebook.com/business/help/1996857684385071
此次公開抓取被導向登入，未取得該說明全文；不可聲稱已逐字核實。

使用者需求：將互動改採 Meta「互動次數」、排除三秒觀看，Google 不記錄互動。
