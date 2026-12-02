# 驗證紀錄

日期：2026/11/10（台灣）

- Python 3.12，本機執行 `python -m pytest -q`：**30 passed**。
- `compileall`：通過。
- `check.yml`、`monitor.yml`：YAML 解析通過；尚未在 GitHub runner 實際啟動。
- Streamlit AppTest：登入前阻擋 API、錯誤密碼處理、六個頁面與示例數據顯示通過。
- 廣告平台、LINE、GitHub 寫入測試均使用 mock，沒有呼叫真實廣告帳號或發送通知。
- 沒有使用 Manus 的登入、AI、Heartbeat 或資料庫服務。
- 已確認正確 GitHub 連線對原專案具備寫入權限。
- 沒有上傳或改動原 GitHub 主分支，沒有更動現有正式 Streamlit 網站。

## 尚未驗收

1. 私人資料儲存庫及其 Token。
2. Meta 可用 API version、帳號與 action_type、實際數據和後台一致。
3. Google Cloud 正式帳號存取、OAuth 離線授權、客戶與轉換動作 ID、搜尋及 PMax 數據對帳。
4. Streamlit 和 GitHub Actions 的 Secrets 都配置完成。
5. 真實 LINE 收件、重跑防重、排程依台灣時間執行，以及免費用量追蹤。
6. 原版瀏覽器工作階段中的專案預算／名稱歸類設定保存與移轉。

## 範圍限制

Google 第一版僅提供行銷活動層級規則；未移植 Manus AI 聊天與每週敘述摘要。這是整合測試版，不是已上線或全功能驗收完成的宣告。


## 2026.11.23.45 — Meta current-name verification recovery

- Retry incomplete expanded Meta name reads using bounded scalar-ID lookups; resolve current parent names separately with account/ID checks.
- Evaluate name availability only for fields required by each plan. Verified nonmatching conditions exclude unrelated ads; immutable-ID assignments remain usable. Ambiguous paid rows still block affected totals, with ad IDs and safe reasons shown.
- Preserve original Insights names and raw Decimal costs; no credential, invoice, budget, or spend-period changes.
- Validation: 167 automated tests passed, including partial-name attribution, all/any ambiguity, scalar fallback, and explicit-ID assignment. Release manifest: all 71 files present.
- Live user-token/API behavior was not verified in the local test environment.

## 2026.11.23.46 — Isolate current-name API queries

- Replace the root multi-ID GET with independent read-only GET operations carried in Graph API batches (at most 50), decoded in request order. One object error no longer invalidates other objects.
- If the batch transport rejects a request, retry direct object-ID GETs; do not fan out authentication/quota failures. Verify object/account IDs before using names, retaining unknown states for genuinely unavailable metadata.
- Distinguish Meta code 100 (query/object) from code 190 (token); never print original API messages or credentials.
- Validation: 172 automated tests passed, including real HTTP envelope shape, mixed success/failure batch responses, direct-ID transport fallback, and malformed response rejection. Monetary calculations, raw precision, budgets, invoices, and credentials unchanged.
- The user's live Meta responses still require confirmation after deployment; mocked tests do not prove account access.

## 2026.11.23.47 — Correct an existing budget transfer

- Add one-step correction of the current transfer total, with live cached preview of both budgets and remaining amounts before confirmation. Normal transfer checks remain unchanged.
- Append a correction linked to the original transaction, recording previous/new amounts, paired effects, reason and time. Never overwrite original records, add new funding, change raw expenses, or mutate Meta/Google settings.
- Allow actual spend to exceed corrected allocations; retain nonnegative budget validation, currencies, successful expense reads, stale-value checks, and conservation of combined budgets.
- Repeated corrections use the latest total. A corrected transfer is cancelled by correcting its total to zero, rather than reversing an obsolete amount. Net transfer summaries show the corrected total.
- Validation: 184 tests passed, including the Linkou 36,386→34,128 case (Linkou 25,872; festival 90,128 and deficit 2,038), repeated edits/cancellation, tampered history rejection, stale values and Streamlit preview/save/no-double-post behavior. All 71 release files verified.
- No production budget transaction was submitted during implementation/testing.

## 2026.11.23.48 — Explain paid deleted/archived ads beside affected projects

- Add a conditional project-header badge and expandable explanation for paid Meta ads already included in successful project expense results and reported ARCHIVED/DELETED. Unaffected projects have no badge or empty explanation.
- Details preserve ad IDs, reported status, raw cost, plan query period and status-check timestamp. Distinguish API status from Ads Manager wording and explicitly state that listed costs are already included, not an extra charge.
- Reuse the existing expense snapshot; no extra API calls, attribution changes, ledger changes, or credential changes. Per-plan windows remain separate; the badge counts distinct ads.
- Validation: 187 tests passed, including zero-spend/active/unverified/failed-result exclusion, exact raw precision, no mutation, duplicate rows/windows, conditional Streamlit rendering, Meta integer display and HTML escaping. All 71 release files verified.
- Live production rendering and Meta API responses require confirmation after deployment.

## 2026.11.23.49 — Readable Google attribution preview totals

- Replace the small preview expense caption with a bordered result summary: prominent total spend, exact query dates, distinct ad/asset-group count, impressions and clicks. Retain the unsaved-setting notice.
- Show campaign-level expense subtotals by immutable campaign ID/currency; keep daily raw details in a separate expander. Group already matched result rows, never sum individual rule matches. Preserve monetary Decimal precision until display and Google small decimal formatting.
- No changes to attribution rules, provider queries, stored project settings, expense calculations or financial records.
- Validation: 190 automated tests passed, including preview-then-save integration, exact raw amount aggregation, repeated-day unit counts, distinct same-name campaigns, escaped names, Google decimal rendering and zero-match results. All 71 release files verified.
- Live user-token results and production rendering are not established by mocked tests.

## 2026.11.24.50 — Exact Google cost inputs and daily attribution audit

- Preserve Google cost_micros as Decimal-derived raw strings in campaign and ad/asset-group daily rows. Keep numeric compatibility fields, but use raw values for financial totals and reconciliation. Reject malformed/negative micros instead of silently coercing them.
- Compare campaign-versus-detail costs exactly, including a one-micro discrepancy. Retain the existing explicit live-day warning policy; historical/missing-row mismatches block recognition and now identify the campaign ID, date, both values and difference.
- Preserve campaign-level query rows plus query start/end timestamps. Add a daily audit to Google previews and plan cards, separating condition-excluded cost from campaign/detail response differences without modifying stored budgets or inserting adjustments. Invalidate previous snapshots once on this release.
- Validation: full suite 193 passed; the subsequently added exact audit UI test passed separately (194 tests total). All 71 release files verified. Tests cover >2^53 integer micros, malformed input, one-micro historical discrepancies, missing detail, partial recognition, query provenance and exact audit values.
- The specific screenshot discrepancy (TWD 2.44) remains unproven: original UI/API read timestamps and matching backend daily export were not available. This release adds evidence needed to investigate; it does not assert a retroactive diagnosis or guarantee Google finality after project closure.

## 2026.11.24.51 — Budget workspace navigation and page flow

- Place the four native section buttons immediately after the page heading, ahead of financial summaries. Start project navigation at the top left of the overview workspace, alongside the summary/content column.
- Make the desktop navigation column sticky beneath the app header, with a viewport-bounded independently scrolling rail; remove the fixed 480px empty project-list area. Stack columns on narrower screens and keep a bounded project list without sticky overlays.
- All-project view opens the cross-project summary; a selected project places its name and details first with the global summary available in a collapsed section. Other editing/ledger/invoice sections retain a collapsible summary and their existing forms.
- Preserve cached reports, financial calculations, invoice entry points, project/year/status semantics and selected button states. No project, invoice or ledger data was submitted during implementation.
- Validation: full 194-test suite passed; updated layout/navigation/cache integration test passed after extending it to check rail-before-summary order and project/all-project switching with no additional account reads. All 71 release files verified. Browser viewport/sticky behavior still requires live deployment verification.

## 2026.11.24.52 — Consistent dollar symbols across monetary displays

- Apply a single dollar symbol through shared monetary text/HTML/metric/table formatters, removing redundant TWD prefixes. Keep currency codes in underlying records and explicit account/invoice metadata; no conversion or financial calculation changes.
- Cover project/combined/platform KPIs, preview subtotals, invoices, transfer records, monetary notes/errors, overview spend/CPA/CPC metrics and sortable tables, rule thresholds/candidates, and chart axes/tooltips. Monetary input controls use a dollar icon while preserving native numeric editing (currency literals in number_input format strings are unsupported).
- Preserve Meta integer and Google/combined two-decimal presentation, smaller/lighter HTML fractions, unknown placeholders, percentages/counts/IDs/dates, numeric sorting and raw exports. The diagnostic audit keeps its full raw precision with a dollar symbol.
- Validation: full existing suite 194 passed; two added formatting/data-integrity tests passed (196 total); dashboard chart tests passed after platform-specific currency format updates. All 71 release files verified. No production financial data, credentials or settings submitted.

## 2026.11.25.53 — Separate advertising budget from invoice fees and VAT

- Add an invoice calculator with the user's confirmed default: Meta 3% service fee plus 5% VAT on advertising + service; Google no service fee and 5% VAT on advertising. Show net advertising amount, service fee, VAT and estimated invoice total separately, all in dollar formatting.
- Seed the editable calculator from original platform budget, explicitly excluding transfers from automatic new-deposit recognition. Require an explicit apply action to copy gross total into invoice face value and net advertising into project recognition. Support whole-unit or two-decimal component rounding, an explicit tax-base option and manual registration.
- Preserve a validated immutable charge quote with invoice records. Recompute it on registration/load; require notes for actual-face/estimate differences. Validate all fields before saving any encrypted attachment. Historical invoices without fee metadata remain unchanged, and only net allocated advertising contributes to existing invoice totals.
- No automatic payment verification, budget/ledger mutation, OCR or external financial transaction. Invoice attachment requirement, encryption, duplicate checks, void history and existing manual/split registration remain in place.
- Validation: 199 tests passed, including both Meta tax bases, Google fee-free arithmetic, rounding precision, altered quote rejection, actual-invoice difference notes, calculator/apply/save interaction, switching platform defaults, net recognition and unchanged project budgets. All 71 release files verified. No production invoice was submitted during testing.

## 2026.11.26.54 — invoice orders and guided registration

- Added 精立數位 order reference to new invoice registration; invoice and order numbers remain separate. New registrations require the order number in the UI; legacy records remain valid without invented references.
- Existing valid invoices support order-number backfill/correction through append-only `invoice_order_links`. Original attachments, allocation, budget and funding status are unchanged. Prior order references are retained and shown in history.
- Reordered the invoice page: select project/platform, selected-project context, fee/tax calculator, order/invoice upload form, saved invoices. All-project table, rate/rounding settings and supporting explanations default to collapsed. Added scoped larger typography, numbered steps, ivory panels, warm separators and more spacing while preserving brand green and money precision.
- Local verification: release completeness check passes (71 files). Full pytest suite: 201 passed. Coverage includes new/legacy order references, invalid IDs, immutable correction history, void restrictions, UI backfill, collapsed secondary panels, net/fee/tax persistence, document encryption, and cached navigation.
- No production invoices, order links, budget transfers or platform settings were submitted. AppTest uses fixtures; it does not verify live Streamlit deployment. Local browser screenshot tooling could not launch because Chromium is absent and its download host returned HTTP 403; visual rendering is not claimed as verified.

## 2026.11.26.55 — advertising performance overview

- Rebuilt the overview as a guided performance home: date/account query bar, three large KPIs, switchable daily trend, side-by-side Meta/Google logo cards, grouped project table, and collapsed traffic, campaign detail/export, and methodology sections. Scoped warm ivory/champagne styling keeps the existing brand and Microsoft JhengHei; dollar amounts preserve per-platform precision and reduced fraction styling in the primary metrics/project table.
- Date presets cover yesterday, last 7 complete days, last 30 complete days, month to date, and custom ranges. Comparison explicitly reads the immediately preceding equal-length inclusive period. Updates occur only on the read button; platform/project/trend/detail changes reuse the stored report snapshot. Changed query inputs label the previous snapshot as stale until read.
- Overall totals are withheld when a requested account failed, while valid platform data remain available. Missing conversion data stay unknown; different currencies are separated; today's inclusion is labelled incomplete. Comparisons are disabled if the previous-period fetch failed and never divide by a zero baseline.
- Project grouping unions original rows once, scopes account/date/conditions, and supports direct navigation to the matching project budget. Google campaign-only reports do not substitute for ad/asset-group matching; those project aggregates show an explanation and budget navigation instead. Main totals are account-report totals, never sums of overlapping projects.
- Spending sums use raw Decimal precision before display rounding; Meta money has no decimal part, Google/combined retain two. Platform-attributed bookings are explicitly labelled as not deduplicated actual bookings/arrivals. Existing API attribution/credentials, budget ledger, invoice and anomaly settings are unchanged.
- Local checks: 208 pytest tests passed; release manifest/internal imports check passes (71 files). New tests cover equal-period boundaries, raw-cost precision, zero/unknown deltas, project union/date/account scoping, uncertain-name suppression, failed-account handling, cached filter changes, and project-to-budget navigation. Local Chromium is not installed, so desktop/mobile screenshot verification is not claimed. No production settings or financial records were submitted during testing.

## 2026.11.27.56 — activity objectives and observational marginal-cost model

- Added overview-only provider methods. Meta requests campaign objective/post engagements plus independent whole-period account/campaign reach queries with safe cursor pagination. Google joins campaign/day `metrics.interactions` separately from cost/conversions. Optional metric failures leave core expense/conversion reports available; authentication/quota failures are not retried as field failures. Scheduled anomaly and budget-provider paths retain their existing fetch methods.
- Activity comparisons classify Meta by API objective (awareness/engagement/traffic/sales-or-leads; unknown/other retained), Google by channel (Search/PMax/other). Tables include CPM, CPC, interaction rate, click CTR, platform bookings and explicitly custom bookings-per-click ratio. Google interactions are not equated with Meta post engagements. Rates use aggregate numerators/denominators; failed-platform type totals are withheld.
- Reach is never added across days, campaigns or platforms. Only exact report/account/campaign/period reach is displayed. Project-filtered views do not borrow whole-campaign reach; Google comparable reach is unimplemented and remains unknown. Optional reach data are not added to financial totals.
- Added 90-day query preset and a read-only observational model using the current report's daily history, scoped to one account/campaign/currency. Recent days are excluded by an explicit adjustable maturity setting (not a promise of finality); negative/missing measurements are rejected. Three observed daily-spend quantile bands retain paid zero-booking days. Band CPA is sum cost/sum bookings; marginal CPA is the change in mean daily spend divided by the change in mean daily attributed bookings.
- Candidate interpretation requires >=28 mature active days, three bands and user-configurable minimum days/bookings per band. Candidate upper spend requires an explicit acceptable CPA and an eligible preceding band before a plateau/high marginal-cost band. No qualifying pattern yields 'upper not found', not an extrapolated unlimited budget. Operational sample guards are not statistical/causal proof. Daily actual spend is not configured budget, project total budget, proven incrementality or ROI. Project-level ceiling still requires comparable staged-budget tests with fixed allocation/context.
- The 4:6 planner is an explicitly hypothetical effective-booking proxy: required new bookings = projected deduplicated old bookings *4/6; extra budget = new bookings * assumed new-customer CPA. It is not a 40/60 budget split or measured customer identity. Audience capacity, brand search demand, cross-platform customer deduplication, real revenue/margin and automated budget changes are not implemented. Model recomputes on each explicit overview read; no autonomous scheduled model refresh is claimed.
- Sources checked 2026-11-27: Meta Ads Insights/SDK objective and engagement fields; Google Ads API v26 metrics documentation (interactions vary by format; engagements are not generic post engagements).
- Validation: full pytest suite 221 passed; release completeness/internal-import check passes (73 files). Tests cover objective mapping, weighted rates, unknown metrics, exact-period reach, optional provider failure isolation, observed plateau versus continuing response, zero/missing/negative conversions, immature/small samples, same-campaign guards, 4:6 assumptions and local UI recalculation. No live invoice/settings/budget writes or advertising budget changes were performed. Fixture tests do not verify live API compatibility or desktop/mobile rendering.

## 2026.11.27.57 — whole-festival model and project classification

- Added project-purpose categories 檔期 / 新店開幕 / 特殊專案 to project editing, the budget rail and overview filtering. Legacy settings remain valid; the two user-confirmed baseline names default to 檔期, known opening/special projects retain explicit mappings, and other legacy projects show 待分類 instead of a guessed purpose. Saving a project records its selected category.
- Added a separate 檔期投資模型 view using 足球燒肉應援祭 and 感謝祭第5彈 together. Reads all child platform advertising plans regardless of management status, through each plan's advertising end date (not the parent event end). Whole-window costs, configured platform booking events, daily series and source audits remain available; no operations, revenue or attendance inputs are required. Stable unit/date ownership prevents overlapping project recognition. Unknown names, missing conversions and mixed currencies do not become zero.
- Added model-only provider methods: Meta combines verified current metadata and authoritative whole-period costs with raw daily configured-event outcomes. Google separately queries selected booking actions at ad/asset-group/day level, joins the cost units, and reconciles booking totals against campaign/day reports; unsupported, duplicated or unmatched sources stop this model update. Existing financial and anomaly query paths remain in place.
- The new observational Hill model shares response shape across the two whole flights, with separate response scales. It excludes today and the most recent three days (a modelling guard, not platform finality), requires sufficient mature observations/spend variation, and tests the last chronological 25% before refitting. Whole-flight budget scenarios assume comparable daily intensity/context over the selected project's advertising duration. A sweet point is shown only for an interior average-CPA minimum in the observed range; an upper requires an explicit acceptable marginal CPA and a crossing on the diminishing-response side. Missing identification stays unknown. These are conditional ad-attribution estimates, not causal incremental bookings, unique customers, operating ROI or guaranteed future ceilings. The earlier single-activity daily-band view is collapsed and labelled separately.
- Private festival-model.json snapshots are refreshed daily by the dedicated 09:15 Taipei workflow, independent of site visits and project closure. The workflow is registered on default main but explicitly checks out the live app branch. Installation also triggers the first model-only run; no LINE notification credentials or message step are included. The existing encrypted credential resolution is reused. Errors retain the previous successful data/model and last-success timestamp; configuration-signature changes suppress stale recommendations. UI chart/reference changes use the saved snapshot and do not reread platform APIs.
- Validation: 237 pytest tests passed; release completeness/internal-import check passes (78 files). New coverage includes advertising-versus-event cutoff, closed/preparing status independence, micros precision, selected Search/PMax booking joins, current Meta names, failure retention/redaction, overlapping recognition, synthetic holdout checks, no invented boundary optimum, project classification persistence and model UI snapshot reuse. Fixture tests are not proof of live API compatibility or model identification on production history. No production invoices, transfers, project budgets, advertising settings or LINE messages were submitted during tests.
- Deployment verification 2026-11-27: live-branch commit 58e29c8f679f104f86c8b427503f76797e945a0d passed GitHub integration run 45947680268. The default-branch workflow was installed through the single-file Contents API; commit d5973a22780e45940415f018a76abc4747fde278 adds only that workflow and preserves all three pre-existing main files byte-for-byte. Initial production model job 45947848530 / 140336559081 completed successfully against the live-branch commit and reported `Festival model status: estimated`. Actual model figures remain in the private snapshot and were not exposed in public logs. The public Streamlit app still displayed .55 after one reload; no owner restart controls were available in this browser, so live .57 visual deployment remains unverified/pending an owner restart.

## 2026.11.27.58 — unified workspace design and decision-first model screen

- Added a shared visual system in assets/dashboard.css and reusable escaped presentation components in mori/design_system.py. All pages inherit the forest-green/white/neutral palette, Microsoft JhengHei, consistent type scale, 46px control targets, visible keyboard focus, quiet borders, softened monetary fractions, native segmented controls and lighter tables. Sidebar destinations use decorative SVG masks, preserving accessible text names. The project rail is wider and retains its existing sticky/cached behavior. Large decorative page banners and redundant nested visual treatments are reduced.
- Rebuilt the festival model page around decisions: compact reference/settings/refresh toolbar, three large decision cards, a response chart with labelled sweet-point/upper markers, adjacent interpretation, then two comparable historical-project cards. The full recognition table and methodology/audit now default to collapsed. Settings use a native popover; edits remain local until explicit save. Unknown results and last-success/stale/error information remain visible. No changes to source queries, attribution, model fitting, scheduled refresh, financial calculations, credentials, invoices or budget transactions.
- Shared page headers now cover overview, budget, anomaly rules, notification scheduling, execution history and account/API settings. Overview account/date controls and primary read action sit in one toolbar; project/category/platform controls are grouped. Subsequent development is required by AGENTS.md to reuse these components and the same hierarchy, rather than introduce a separate visual theme per feature.
- Verification: 239 tests passed before final low-impact spacing/column refinements; release manifest/import check passes (81 files). New tests cover escaped project/card content and native model settings/reference/chart controls remaining local until explicit save, without changing source snapshots. GitHub CI validates the final tree. Browser QA used a separate, explicitly labelled synthetic-data preview (not production fallback): desktop model, settings popover, overview, budget and invoice navigation were inspected; a 390px iframe viewport had document width/scrollWidth 390 and stacked controls/cards. A fresh preview process verified the corrected style-only HTML injection and preview fixture identity. Actual mobile hardware was not tested. No production financial/settings records or advertising budgets were changed for this redesign.


## 2026.11.27.59 — current all-festival models

- All explicitly classified festival projects contribute independent diagnostics. Eligible individual models feed an equal-flight normalized pooled model; undersampled projects remain visible with observed seven-day candidates.
- Closing a project does not change its data signature or date eligibility. Reads include today; fitting excludes today and the prior three days. Hourly cache, six-hour background schedule, manual refresh; no LINE dispatch.
- CPA boundary minima are provisional visible candidates, not proven interior/global optima. All model output remains observational, with chronological holdout checks.
- Capacity sources are selected account/adset/campaign IDs, not manually entered budget/CPA thresholds. Meta uses current targeting estimates and whole-week deduplicated reach; Google uses non-overlapping brand historical search metrics and observed CTR/CPC. These are conditional demand proxies, not verified repeat customers or an identified profit-maximizing limit. No automatic 4:6-to-budget conversion.
- Unconfirmed sources or failed/malformed API data yield explicit missing capacity, never zero or a partial combined upper. No production capacity number may be claimed until actual sources are selected and APIs return complete data.
- Local Microsoft JhengHei/JhengHei UI stack with device font diagnostic; no proprietary font redistribution. Main text 18px, supporting 16px, controls 17px.


## 2026.11.28.60 — Meta-first CPA provenance

- User confirmed using Meta purchases first and leaving GTM/account conversion settings unchanged. Meta model uses Meta authoritative whole-period cost / Meta purchase count only; Google cost and candidate historical events remain separate diagnostics. No guessed Google historical booking totals.
- Historical Google event metadata and all event counts are retained per immutable matched unit/date. Selected events that start later than other booking candidates are flagged; no summing multiple tracking events into duplicate bookings. Optional dated overrides remain model-only; the default UI does not ask for event-date setup to use Meta.
- Actual CPA is shown before hypothetical CPA. The Meta 20/5/5/25/45 split is explicitly a proposed scenario, never historical truth. Component curves require individual samples, chronological holdout and joint observed spend support; missing types/new-old labels block scenario forecasts, not actual CPA. Marginal CPA uses the derivative of summed component responses, not average CPA.
- Meta capacity sources are discovered from campaign names containing 再行銷 and project-attributed adset IDs/names. Google brand candidates are derived from attributed search campaigns with verified brand-only keywords. No manual source selection/save is required. Current API audience estimates may still be unavailable or overlap cannot be deduplicated; unknown is displayed with reason.
- Audience capacity is conditional on delivery assumptions, not a mathematically proven profit-maximizing budget. No advertising spend or external GTM settings changed.

### Overview .68 — owner KPIs and fixed platform lanes
- Calendar-first range control includes left-hand shortcuts and actual project flight, custom dates, month/year navigation, explicit apply/cancel and server-side date validation. Period comparison is removed; only the explicit read action fetches advertising APIs.
- The four headline cards are media spend, attributed platform bookings, estimated revenue and estimated net profit. Spend/CPA stay before fees/tax; complete cost is separately reconciled as spend × (1 + platform fee) × (1 + VAT). Per-project ticket, group size, cancellation, profit margin/basis, fees and VAT persist in overview_economics through the existing settings store. Saving retains the loaded report snapshot.
- User confirmed that 8% is AFTER advertising costs. The default estimated profit is therefore estimated revenue × 8%, with no second deduction. The separately selectable before-ad margin mode deducts full advertising costs once. Revenue uses attributed bookings × guests/group × per-person ticket × (1 − cancellation). Both revenue and profit are explicitly scenarios, not actual financial results or deduplicated/incremental bookings.
- A project-specific loaded snapshot now retains its project scope through fragment reruns and widget cleanup. All-project estimates use each project's own settings; overlapping ownership suppresses financial estimates instead of double counting.
- Trends default to media spend, use a 400px plot with Meta blue/Google yellow and readable axes, and include revenue/profit options matching the cards. Allocation includes spend and percentages. Platform summaries, objective cards and detail controls are fixed in Meta-left/Google-right lanes; narrow layouts stack them.
- Verification: 332 tests passed locally, including economics, invalid inputs, cost reconciliation, preserved report snapshots on save, project widget cleanup, and actual-flight date shortcuts. Browser checks used explicitly labelled synthetic data: date apply/persistence, project-full-flight shortcut, desktop lanes and allocation, and 390px stacked cards with no document overflow; no JS/runtime exceptions. Financial records, ad delivery and the investment model were not modified by preview checks. Live API figures still require acceptance on the owner's deployed app.

### Overview .69 — comparable metrics, historical baselines and profit definitions
- Owner spend/booking cards use distinct blue/yellow platform rows. Estimated revenue/profit use decimal HALF_UP rounding to integer for display only. The net margin label is concise; expanded methods distinguish actual project net profit, company-margin scenarios and incremental advertising profit. The user's confirmed after-ad 8% margin is not charged for advertising twice.
- Per-project economics can use a manual confirmed margin or a selected set of operating months with a simple average. Missing months cannot save as zeros; source notes persist. The UI explicitly distinguishes an equal-month estimate from a revenue-weighted actual consolidated margin and records that the user reported James confirmed the June–July football campaign's 8% average.
- On explicit read, historical data for every classified festival and selected account are fetched over each platform plan's actual dates, capped at today. Rendering/filtering never fetches. Exact current snapshots are reused when project/account/dates match. Reference rows record the included projects/dates/day counts; partial failures and overlapping ownership do not become zero benchmarks. CPA/CPC/CTR/CPM are ratios of summed numerators/denominators; additive measures use total project calendar days including idle days. Financial reference values recalculate from current project assumptions without refetching.
- Historical reference rules use dashed platform-colored lines on the same chart. Meta daily reach is queried as a deduplicated selection/day and has strict unit/period checks; the weighted daily frequency reference is explicitly different from whole-flight frequency. Missing optional metrics remain unknown.
- Allocation uses an accessible blue/yellow donut with precise spend/% legend and retained budget progress. Header KPIs remain numeric cards because their units do not form a part-to-whole partition. All objective cards show spend, impressions, bookings, CPA, clicks and CPC with platform shares, plus expandable CTR/CPM and platform-specific metrics. Unique reach is never added across ads/campaigns/days for the whole-flight total.
- Fixed a provider validation bug that keyed ad/adset reach records by campaign ID and rejected distinct children sharing a campaign. Provider tests cover this and exact daily reach guards.
- Browser QA uses labelled synthetic data on a loopback-only server with external browser requests blocked and usage telemetry disabled. Verified platform rows, integer financial KPIs, real donut image load, reference-chart rendering, project/calendar apply/persistence, desktop lanes and 390px layouts without document overflow or JS/runtime exceptions. Initial preview startup was rejected because default Streamlit URL printing probes an external IP service; source inspection verified explicit loopback/serverAddress settings skip that probe before the safer check ran. Real account totals are not claimed verified from the owner's authenticated APIs; the supplied Ads Manager screenshot ends 11/30 while the dashboard screenshot ends 11/18 and cannot establish a same-period discrepancy.

### Interface .70 — shared brand shell and motion
- All existing pages use one new shared interface layer loaded through mori.design_system: inset white workspace, forest-green glass sidebar, selected native navigation pills, consistent cards/forms/tables/popovers, responsive spacing and preserved blue/yellow platform identities. Scope includes overview/model, all budget subpages, rules, schedules, execution history, account connections and API/vault settings. No business formulas, source queries, attribution, stored financial data, invoice files, advertising settings or notification destinations are modified by this release.
- The opening uses the exact last four paths/transforms from the original reversed wordmark as a transparent 肉/cow glyph. The full logo appears, the other lettering fades, the original glyph centers and moves to the measured sidebar brand target while the interface reveals. Same-tab sessionStorage prevents replay on date filters, reads or navigation; explicit appearance controls provide replay, disabled intro and reduced motion. Animation preferences are browser-session UI state, not private business settings.
- Native dialog semantics provide skip/Escape and focus restoration. Completion/skip clears scheduled phases and its failsafe; cleanup closes the modal, restores the sidebar mark and disconnects observers. Resize/visibility changes safely dismiss an in-flight intro. OS/user reduced motion bypasses intro and client reveal effects; calendar motion follows the same user preference. Reveal uses actual rendered values rather than interpolated/fake financial counters. Assets/scripts are bundled locally with no CDN, telemetry or data mutations.
- Verification before publishing: 343 Python tests passed, including all native pages preserving the loaded report snapshot when changing appearance/replay/navigation. The Python suite also runs seven Node client lifecycle tests covering exact completion, no later focus stealing, skip, once-per-tab, replay, Escape, resize, reduced motion, disposal and restoring staged cards after skip/cleanup. Vector tests assert source path identity. Release check includes 120 files; whitespace/import checks pass.
- Local visual inspection was not available through the cloud browser: its localhost request could not reach the separate execution environment, and the resulting browser error-page observation was denied by browser policy. No alternate browser surface or raw CDP workaround was attempted. The public deployed app was independently opened and verified as .69 before release; .70 must be visually checked at the public app URL after deployment. Preview server uses explicit loopback/serverAddress and disabled usage telemetry to avoid external IP probes.

## 2026.11.30.71 — overview layout correction
- The sidebar uses the complete original white logo. The original meat glyph appears only during the introduction and lands in its original position inside the full wordmark. Intro duration is about 4.3 seconds; skip, Escape, replay and reduced motion remain available.
- All four overview KPI cards use the same white surface, hierarchy and aligned platform rows. Financial formulas remain unchanged.
- Default trends show spend and bookings on separate, date-aligned charts. Native stretch sizing applies to each chart; historical average rules are pale, dashed and labelled. All existing single-metric options remain.
- Four compact composition panels show platform spend, platform bookings, Meta objective bookings and Google channel bookings. Unclassified categories and fractional Google conversions are retained. Incomplete data suppresses proportions.
- Automated checks cover composition reconciliation, missing values, chart grammar, native page navigation and animation lifecycle. Desktop/mobile visual inspection is pending because the current computer-use connection is unavailable; do not claim a live visual acceptance.


## 2026.11.30.72 — readable metrics, platform splits and full-height workspace
- The four hero values use larger typography. Booking counts and CPA in overview summary cards use decimal ROUND_HALF_UP, retaining raw precision for percentages, estimates and exports.
- Each hero includes a platform-share ring plus platform amounts and percentages. Revenue/profit splits use each platform's existing financial scenario, labelled attribution estimates. Negative profit remains a signed amount and suppresses the misleading pie.
- Composition panels use two columns, 260px rings and larger labels, values and percentages; narrow widths stack. Hero columns respond to the available workspace width.
- The main workspace is an auto-height, non-shrinking flex item. Its surface expands with all content instead of shrinking to a viewport while children overflow.
- Tests verify all four hero rings, raw Google conversion precision, integer display, original revenue/profit calculations, unknown/negative compositions and unchanged loaded snapshots.
- Live visual inspection remains pending: the current computer-use connection reports that its native pipe is unavailable. The automated checks are not a substitute for browser visual acceptance.


## 2026.12.01.73 — unified Meta interactions

- Introduced one API-component definition: post_reaction + comment + post + onsite_conversion.post_save. Removed inline_post_engagement from queries and old engagements from normalized views.
- All Meta benefit summaries, trend/CPE, detail results, comparisons, historical averages and exports use the same definition, including mixed video/image optimization goals.
- Google no longer queries metrics.interactions or persists its campaign interaction metrics. Google comparison tables omit interaction columns.
- Legacy raw actions can be recalculated; legacy aggregate-only values remain unknown. Old interaction benchmarks are rejected until refreshed; festival source version is bumped to 8.
- Added component columns and an interaction definition document for audit. Spend, booking conversion definitions, financial formulas, campaign settings and GTM are unchanged.
- Tests cover exclusion of large view/click counts, video/image equivalence, invalid/duplicate components, cache migration, Google suppression, weighted CPE and Meta-only trends.
- Live Meta account/API-versus-Ads-Manager reconciliation was not performed in this environment. Unit and integration fixtures verify code behavior, not exact production attribution totals. Meta's Interactions help page required login; the official Ads Action Stats reference verifies individual component field names.

## 2026.12.02.74｜同類專案基準、完整資料與圖片匯出

- 依簡報第二頁新增「同類專案基準」：沿用專案分類與歸案規則，分開檔期／開幕／特殊專案，逐平台走期讀取，雙平台與單平台切換不重讀。
- 成本基準採總分子／總分母；互動僅 Meta，跨類別重複歸案、缺失平台與重複每日單位不冒充完整平均。
- 專案成效、分類基準、專案預算加入 allowlist CSV utf-8-sig／xlsx／JSON。包含規則、走期、經濟假設及原始精度；不匯出 Secrets、權杖或個別訂位資料，並處理常見個資及試算表公式注入。
- 趨勢、模型／回測及 KPI／組成圓餅圖提供 PNG／JPG；以已載入圖表資料產生高解析圖片，不新增 API 讀取；補 Linux CJK 字型 fallback。
- 本機完整 pytest：374 passed；check_release：131 files。額外驗證有效 PNG／JPEG 格式與解析度、CSV BOM、Excel 文字精度、N/A 與缺值、UI 平台／格式切換及經濟參數更新。
- 未進行正式 Meta／Google 帳號之新功能數值對帳，也未宣稱已完成正式瀏覽器視覺驗收。

## 2026.12.02.75｜修正同類專案基準的誤判重複

- 已用混合 Meta、Google 搜尋及 PMAX 的 DataFrame 重現 .74 誤判：Meta 缺少 asset_group_id，合併後 NaN 具 truthy 值，舊版 `asset_group_id or ad_id` 未回退至真正廣告 ID，將同活動／日不同 Meta 廣告誤判重複。
- 改為依平台辨識真實廣告／素材群組 ID，正規化 None／NaN／pd.NA／空字串；Google 搜尋另外保留廣告群組範圍與資源類型，避免不同單位 ID 撞號。
- 真正同廣告／日重複仍停止該專案加總；不靜默刪資料、不取消檢查。缺少必要 ID 顯示獨立問題原因。
- 頁面診斷改用中文專案／狀態／原因，真重複可查看平台、日期、活動、廣告／素材群組 ID 與筆數；匯出保留稽核代碼。
- 快照辨識版本提升，舊失敗快照不再沿用，使用者須重新按「一鍵讀取同類專案」。
- 正式 API 數值尚未對帳；本次依使用者截圖與程式可重現的資料結構修復。
- 驗證：完整 pytest 386 passed；分類／匯出相關 21 passed；check_release 132 files。新增 12 項回歸案例覆蓋各類空值、雙平台合併、搜尋與 PMAX ID 範圍、真正重複及總花費／訂位保留。

## 2026.12.02.76｜抽獎 CPE 分組與分類基準頁重整

- 新增 Meta 廣告名稱含「抽獎」的固定分類規則；只看 ad_name，不以活動／群組／素材內容推測，Google 不適用。
- 同時提供全案含抽獎、排除抽獎、僅抽獎 CPE，各取匹配花費／互動總數，並呈現各組花費、互動次數、廣告數、逐檔來源；名稱待核對、零互動、無此類廣告、互動缺值分開處理。
- 分類基準改以 CPM／CPE／CPC／CPA 為主要數字，累計成果作次要數字，來源專案以標籤標示；新增原生互動口徑控制、三組 CPE 並列、逐檔對照，原始明細與算法收在展開區。
- 單一專案成效同步提供三組 CPE；各種完整匯出保留規則、所選口徑、原始精度、giveaway_group、giveaway_cpe 與逐專案 CPE。
- 完整 pytest 392 passed；針對抽獎／分類／匯出／版面 32 passed；check_release 137 files。
- 瀏覽器無法連線至本地預覽（ERR_CONNECTION_REFUSED）；後續預覽操作遭自動安全審查拒絕，理由為 Streamlit 啟動過程之外部 IP 探測。不再嘗試該路徑，未宣稱瀏覽器視覺驗收或正式 API 數值對帳。已完成 AppTest 操作、資料與輸出驗證。
