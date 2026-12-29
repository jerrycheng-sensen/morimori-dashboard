# Project-window regional brand Search analysis (.99)

Open 數據總覽 → Google 搜尋承接. Project choices come from stored groups
with Google plans, irrespective of category/closure status. First read and explicit
refresh collect the selected account/project window; navigation, exports and
opening the page never call the ads API. Each scope is saved privately under
`search-demand/<scope signature>.json` with source dates, account timezone,
classification, campaign IDs, method/version, update time and diagnostics.
No scheduler or advertising configuration is changed.

The group start (including preheat) through the formal flight end is used, not
the early delivery stop or rolling attribution end. Ongoing periods are clipped
to the current Taipei date. The snapshot path stays stable as days pass, and
the UI explicitly labels the saved end date. A changed formal window, group or
account creates a distinct scope. Snapshot writes use the previously read lease;
failed fetches/reconciliation never replace a previous good snapshot.

Six regions: 新北、桃園、新竹、台中、台南、高雄. Three exact campaign-name
suffixes: 品牌核心字, 品牌+門店/地區字, 品牌+高意圖字. Full-width symbols
and 臺 are normalized. Generic high-intent, PMAX, ambiguous regional names
and unknown categories remain excluded and visible, not added to a guessed scope.
Region labels represent campaign naming, not actual geographic residence.

Unsegmented campaign-window spend/impressions/clicks are displayed separately
from Google Search-only values. The latter are reconciled against daily totals
and used with period impression shares. Search partners are excluded from the
forecast denominator because they do not participate in impression-share data.
Served historical keyword-view impressions must cover all Search impressions and
all served keyword texts must contain the brand before pure-brand estimates run.
Failures preserve observed actuals with a visible forecast reason.

Budget recovery cost = Search cost * (IS + budget lost IS) / IS.
Full-eligibility theoretical cost = Search cost / IS.
Both hold historical CTR/CPC fixed; the second additionally assumes rank barriers
disappear. Neither is a Google budget forecast, unique audience size, verified
repeat-customer count, nor a hard festival investment ceiling. Percentage
censoring/missing values block estimates. No unobserved days are padded; scaling
to future days requires positive impression observations on every reference day.
Amounts stay in original API precision. Totals remain incomplete if required
region/type sources are absent; estimates are never silently summed over only
the successful subset. No conversion metric is queried or changed here.

CSV exports use the shared formula-safe UTF-8 BOM writer and an explicit field
allowlist. No settings, credentials, customer lists or raw API payloads are exported.
