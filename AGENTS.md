# Interface conventions

## User communication

- Reply in Traditional Chinese. Use short, clearly separated headings such as
  【結論】, 【執行】, and 【預估】 where relevant. Lead with the result and next action.
- Keep the main response brief. Put optional methods and evidence in a separate
  details section only when needed; do not repeat long explanations on every turn.
- Distinguish completed changes, pending verification, and estimates. Do authorized
  edits, checks and deployment without asking again for routine permission.

- All current and newly added site text must use Microsoft JhengHei (微軟正黑體).
  Keep the font stack in `.streamlit/config.toml` and `assets/dashboard.css`, loaded centrally by
  `mori/dashboard.py`; include chart/canvas text when adding charts. Preserve
  Material Symbols for icon glyphs only. Do not redistribute proprietary font
  files without an authorized source; devices without the font use the fallback.
- Keep the Mori brand primary color `#17421E`.
- Budget navigation uses real, labelled Streamlit buttons with selected states,
  not bare text tabs. Only render the selected section.
- Project navigation indexes stored project groups dynamically, not platform names.
  Year is a lookup filter; never clip spend windows to the selected calendar year.
  Navigation changes reuse loaded reports and must not trigger new API requests.

# Shared design standard

- Every new screen must use `mori.design_system` and `assets/dashboard.css`, loaded centrally by `mori/dashboard.py`. Preserve the same page header, decision cards, controls, tables, empty states and section spacing; do not introduce a separate visual theme per feature.
- Use forest green #17421E, white surfaces, a quiet neutral canvas and restrained champagne accents. Avoid decorative gradients, large colour banners, nested card borders and tiny low-contrast text.
- Lead with the result and the primary action; show comparisons and charts next. Put configuration in a native popover and long methods/audits in collapsed expanders. Keep errors and stale-data status visible.
- Body text is at least 18px, supporting text 16px and control targets 44px or larger. Use tabular figures; Meta money is integer, Google/combined money keeps a smaller, softer fraction.
- Use real Streamlit controls with visible keyboard focus. Test desktop and narrow layouts when preview is available, using explicitly labelled synthetic data; never insert demo figures into production failures.

- Inject styles with `st.html`, not Markdown concatenations of multiple style blocks. Keep decorative icons out of accessible control names.

# Interaction metric definition (2026-12-01)

- Meta interaction counts are the sum of Ads Insights actions post_reaction, comment, post and onsite_conversion.post_save. Use mori.interaction_metrics as the single definition.
- Never substitute inline_post_engagement, post_engagement, page_engagement, clicks, photo views, 3-second video plays or ThruPlay for interactions.
- The Meta engagement benefit uses this count and matching spend/count CPE regardless of video or image format and optimization goal.
- Do not query, persist or display Google Ads interactions as an engagement benefit. Keep Google clicks/CPC/CTR separately.
- Old snapshots need original action components for recomputation; otherwise show unknown. Require the new definition marker for historical interaction averages.

# Reporting and exports (2026-12-02)

- Category comparisons use stored project classifications and platform-specific ad windows. Never mix openings or special projects into festival benchmarks.
- Cost benchmarks are ratios of summed raw numerators and denominators, not averages of per-day or per-project cost ratios. Meta engagement uses only Meta spend.
- Export only explicit safe fields via mori.report_exports. Never serialize whole settings, credentials, raw API payloads, tokens, or individual booking records.
- Preserve unrounded API precision; null/blank means missing and N/A means inapplicable. CSV is utf-8-sig, formula-safe; exact Excel numbers are strings to avoid its 15-digit coercion.
- New charts use mori.chart_exports to provide PNG/JPG downloads, without additional API reads. Images must be self-contained; no remote URLs during rendering.

# Giveaway comparability (2026-12-02)

- A Meta ad is a giveaway only if its ad_name contains the literal substring 抽獎. Do not infer from campaign/adset names, objectives, copy or Google rows.
- Show all-Meta CPE including giveaways, Meta CPE excluding giveaways, and giveaway-only CPE. Each divides matching spend by matching interaction counts; never average CPEs or retain excluded ads' cost.
- Unknown/unverified ad names are a separate group; do not silently classify them as non-giveaways. Preserve missing interactions and zero-result/no-ad distinctions.
- Category benchmarks lead with comparable unit costs, show per-project giveaway context, and disclose raw counts and formulas on demand. Use the existing Mori theme and real controls.
