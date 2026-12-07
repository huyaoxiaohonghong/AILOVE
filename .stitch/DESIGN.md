---
name: "AILOVE — Warm Editorial Atelier"
colors:
  background: "#FCF9F6"
  surface: "#FFFFFF"
  surface_container_lowest: "#FFFFFF"
  surface_container_low: "#F6F3F0"
  surface_container: "#F0EDEA"
  surface_container_high: "#EAE8E5"
  surface_container_highest: "#E5E2DF"
  surface_variant: "#E5E2DF"
  on_surface: "#1C1C1A"
  on_surface_variant: "#594043"
  primary: "#A20F39"
  primary_container: "#C42E4F"
  on_primary: "#FFFFFF"
  on_primary_container: "#FFE4E5"
  secondary: "#8B5000"
  secondary_container: "#FFF3E4"
  on_secondary: "#FFFFFF"
  on_secondary_container: "#6D3E00"
  tertiary: "#005D43"
  tertiary_container: "#E8FBF3"
  on_tertiary: "#FFFFFF"
  on_tertiary_container: "#00513B"
  outline: "#8D7072"
  outline_variant: "#E1BEC0"
  error: "#BA1A1A"
  error_container: "#FFF1F2"
  on_error: "#FFFFFF"
  on_error_container: "#93000A"
  inverse_surface: "#1E151B"
  inverse_on_surface: "#FAF7F5"
typography:
  display: "Newsreader"
  body: "Plus Jakarta Sans"
  mono: "JetBrains Mono"
  cjk_fallback: "PingFang SC"
rounded: "12px"
spacing:
  unit: "4px"
  card_padding: "24px"
  section_gap: "24px"
  sidebar_width: "244px"
---

# Design System: AILOVE — Warm Editorial Atelier

## 1. Visual Theme & Atmosphere
AILOVE embodies a **Warm Editorial Atelier** aesthetic—combining the calm, paper-like tactility of an independent literary journal with the precision of a modern AI operations console and intimate emotional companion. Surfaces unfold across a unified sunlit **Warm Silk Alabaster** canvas (`#F8F5F2`) shared seamlessly between Web Admin Console and WeChat MiniProgram, layered with crisp pure-white elevated sheets (`#FFFFFF`), translucent warm-ivory frosted headers (`rgba(252, 249, 246, 0.84)` + `14px` blur), and warm obsidian ink (`#1B151D`).

Brand emotion is anchored in **Velvet Rose** (`#C42E4F` → `#DE4566`), accented sparingly with **Burnished Champagne-Amber** (`#C97A16`) for warm highlights and **Botanical Jade** (`#0E8462`) for trust health & Knowledge Wiki Skill provenance. Editorial typography pairs **Newsreader** serif display titles with crisp **Plus Jakarta Sans** UI controls and **JetBrains Mono** tabular metrics—eliminating generic SaaS clutter in favor of generous breathing room, crisp hairlines, and quiet warmth.

## 2. Color Palette & Roles
- **Warm Silk Alabaster (`#F8F5F2`)**: Unified primary viewport canvas across Web and MiniProgram.
- **Warm Ivory Glass (`#FCF9F6`)**: Collapsible navigation rail, floating glass toolbars, and quiet secondary panes.
- **Pure Paper Card (`#FFFFFF`)**: Primary bento cards, AI assistant bubbles, modal sheets, and elevated surfaces.
- **Warm Stone Well (`#F2ECE8` / `#EAE2DC`)**: Recessed segmented control tracks, input wells, reasoning foldouts, and subtle hover surfaces.
- **Warm Obsidian (`#1B151D`) / Plum Slate (`#544B58`) / Dusty Mauve (`#857C8A`)**: Three-tier editorial ink hierarchy with strong AA/AAA contrast.
- **Velvet Rose (`#C42E4F` / `#DE4566` / `#A3203E`)**: Primary CTAs, rose gradient user bubbles, trend stroke, active left bar, and interactive focus rings.
- **Blush Silk Tint (`#FFF1F4` / `#FDE6EC`)**: Soft active pill containers, ghost CTA fills, and emotional profile badges.
- **Burnished Amber (`#C97A16` / `#FFF8EB`)**: Incognito倾诉 notice, spark accents, and admin badge highlights.
- **Botanical Jade (`#0E8462` / `#ECFDF5`)**: System health live dots, verified email trust states, and LLM Wiki Skill citation chips.
- **Nocturne Obsidian (`#1D1620` → `#140F17`)**: Editorial dark narrative contrast panel on Login and syntax code blocks with soft rose/champagne ambient glow.

## 3. Typography Rules
- **Editorial Display (`Newsreader`, `'Noto Serif SC'`, serif)**: Page titles (`24px`–`32px`, tight `-0.025em` tracking), hero greetings, brand wordmark, and editorial pull-quotes.
- **Interface & Reading (`Plus Jakarta Sans`, `'PingFang SC'`, sans-serif)**: Navigation items, buttons, form controls, card labels, and conversational messages (`14px`, `1.6` line-height on Web; `28rpx`, `1.65` on MiniProgram).
- **Tabular Data & Micro-Labels (`JetBrains Mono`, monospace)**: KPI counters, token/latency metrics (`tabular-nums`), uppercase section eyebrows (`11px`, `0.08em` tracking), and session IDs.

## 4. Component & Surface Stylings
- **Bento Cards**: `#FFFFFF`, `1px solid rgba(27,21,29,0.075)`, `18px` radius (`26rpx` mobile), generous `24px` padding, soft warm shadow `0 1px 2px rgba(27,21,29,0.03), 0 10px 28px -8px rgba(27,21,29,0.055)`. Hover gently lifts `-2px` with `#F5C6D2` border whisper.
- **Decluttered AI Workbench**: Clean 2-tier layout—compact top status strip (Model selector + Skill selector + Quota pill + History toggle), serene persona pill bar, airy editorial chat stream (max readable measure `760px`), and a floating frosted composer dock integrating quick emotional tools (`帮我回消息 / 识图`, `先别发`, `无痕倾诉`, `情感档案`) cleanly without toolbar clutter.
- **Buttons & Segmented Controls**: Primary CTA uses velvet rose gradient (`#DE4566` → `#C42E4F`) with soft glow `0 8px 22px -6px rgba(196,46,79,0.36)`, `12px` radius desktop / `999px` pill mobile. Recessed `#F2ECE8` segmented switches with elevated `#FFFFFF` active pill.
- **Emotional Guardrail & Skill Provenance**: Assistant messages cleanly separate collapsible warm-stone Reasoning traces, Jade Wiki Skill citation pills, and soft blush-champagne Emotion Care cards.
- **WeChat MiniProgram**: Refined velvet-rose editorial hero with subtle champagne sheen, balanced 2-column quick action cards (`帮我回消息` + `先别发`), tactile advisor list, airy chat canvas, and floating rose-fox mascot **Lian (恋恋)**.

## 5. Layout Principles
- **Breathing Room First**: Strict `4px` spacing grid, `24px` bento gutters, max `1360px` desktop container, generous whitespace separating narrative headers from data modules.
- **Asymmetric Editorial Hierarchy**: Dashboard pairs a 4-column KPI ribbon with an asymmetric 15:9 AI usage trend + rankings bento and balanced 12:12 infrastructure & runtime cards.
