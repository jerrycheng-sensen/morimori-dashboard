# Mori brand assets

Source: user-provided `2020森森燒肉_品牌標準LOGO.ai` (PDF-compatible Illustrator file).

- `mori-logo.svg`: original horizontal wordmark, page 13, trimmed artboard.
- `mori-logo-white.svg`: original reversed horizontal wordmark, page 14, with the background rectangle removed for transparency.
- `mori-icon.svg`: application favicon, using the first 森 glyph from the original reversed logo (page 7), on brand color #17421E.

Logo paths retain the original vector artwork. No AI-generated or replacement lettering is used.

- `mori-bull-icon.svg`: current application favicon, using the original 肉/cow-shaped wordmark glyph (page 7), on #17421E. Replaces the initial 森-character icon per brand guidance.

## Advertising platform identifiers (2026-11-22)

- `meta-logo.svg`: scalable Meta symbol from Simple Icons' `meta.svg`, displayed in Meta blue; upstream https://github.com/simple-icons/simple-icons/blob/develop/icons/meta.svg . Brand reference: https://www.meta.com/brand/resources/meta/company-brand/ .
- `google-ads-logo.svg`: unmodified 192 × 192 Google Ads product PNG embedded in an SVG envelope for local delivery; source https://www.gstatic.com/images/branding/product/2x/ads_96dp.png .

These marks identify the advertising platforms, retain their brand colours, and are bundled locally rather than requested from third-party hosts by dashboard visitors. Their accompanying platform names remain visible. Trademarks belong to their respective owners.

## Brand opening and shared interface (2026-11-30)
- `mori-meat-glyph.svg`: exact last four vector paths/transforms from `mori-logo-white.svg`, on a transparent artboard (`viewBox="114 0 46.57592 33.5"`). This is the original 肉/cow glyph, not newly drawn lettering.
- `brand-intro.html` / `brand-intro.css` / `interface-motion.js`: client-only logo opening, original-glyph extraction/flight, skip/Escape/replay, same-tab session guard, reduced-motion handling and progressive content/chart reveal. No CDN, advertising API request, telemetry or business-data mutation.
- `interface.css`: shared inset workspace, brand sidebar, surfaces, fields, native navigation/focus states and responsive layouts. Loaded last by `mori.design_system.stylesheet()` for all existing pages.
