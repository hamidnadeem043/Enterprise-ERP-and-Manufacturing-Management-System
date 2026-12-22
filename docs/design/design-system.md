# Apex ERP Design System Specification

> **Design Philosophy:** Calm, trustworthy, precise enterprise workspace inspired by Linear, Stripe Dashboard, and SAP Fiori. High data density, strict visual restraint, zero decorative fluff, and WCAG 2.2 AA compliance across light and dark themes.

---

## 1. Color System (60-30-10 Rule)

- **60% Neutrals:** Page canvas backgrounds, elevated card/table surfaces, clean whitespace.
- **30% Structural Secondary:** Dark navigation rail (`#0F1B2D`), borders, muted chrome, primary/secondary text hierarchy.
- **10% Brand & Semantic Meaning:** Deep blue primary actions (`#1D4E89`), sparing teal accent (`#0F8B8D` / `#0B6E70`), and semantic status states (never decorative).
- **Strict Constraints:** No gradients, no glassmorphism, no neon colors, no purple-blue AI palettes, no heavy shadows. Flat `1px` borders with at most one subtle overlay shadow (`--shadow-overlay`). Status indicators always pair **text + Lucide icon** (never color alone).

### 1.1 Light Theme Tokens

| Token | Value | Role | Usage |
|---|---|---|---|
| `--color-bg` | `#F6F7F9` | Neutral 60% | App canvas behind panels |
| `--color-surface` | `#FFFFFF` | Neutral 60% | Cards, data tables, drawers, dialogs |
| `--color-surface-subtle` | `#F0F2F5` | Neutral 60% | Sticky table headers, zebra hover, skeleton base |
| `--color-border` | `#E1E5EB` | Structural 30% | Panel, card, and table grid dividers |
| `--color-border-control` | `#7B8596` | Structural 30% | Interactive input, select, checkbox borders (`>= 3:1` UI contrast; adjusted from `#8791A1` which measured `2.97:1` on `#F6F7F9`) |
| `--color-text` | `#1B2430` | Structural 30% | Headings, table data, body copy |
| `--color-text-secondary` | `#5B6676` | Structural 30% | Labels, metadata, column headers, breadcrumbs |
| `--color-text-placeholder` | `#8791A1` | Structural 30% | Input placeholders only (never essential text) |
| `--color-sidebar-bg` | `#0F1B2D` | Structural 30% | Left navigation rail background |
| `--color-sidebar-text` | `#C9D3E3` | Structural 30% | Sidebar navigation labels and icons |
| `--color-sidebar-active` | `#1D3557` | Structural 30% | Active sidebar item background tint |
| `--color-sidebar-active-text` | `#FFFFFF` | Structural 30% | Active sidebar item text and icon |
| `--color-primary` | `#1D4E89` | Brand 10% | Primary action buttons, links, active tabs, focus ring |
| `--color-primary-hover` | `#163D6E` | Brand 10% | Primary button/link hover state |
| `--color-primary-tint` | `#E8F0FA` | Brand 10% | Info badge background, active stepper node tint |
| `--color-accent` | `#0F8B8D` | Accent 10% | Chart series, non-text metric indicators (`4.12:1` UI contrast) |
| `--color-accent-text` | `#0B6E70` | Accent 10% | Accessible teal text/solid button fill (`>= 4.5:1`; adjusted from `#0F8B8D` which measured `4.12:1`) |
| `--color-accent-tint` | `#E6F4F4` | Accent 10% | Subtle highlight surface |
| `--color-success` | `#1E7F4F` | Semantic | Completed status icons, chart positive bars |
| `--color-success-text` | `#186A42` | Semantic | Success badge/alert foreground on tint (`>= 4.5:1`; adjusted from `#1E7F4F` which measured `4.40:1` on `#E6F4EC`) |
| `--color-success-tint` | `#E6F4EC` | Semantic | Success badge and alert background |
| `--color-warning` | `#B45309` | Semantic | Pending/partial icons, chart amber series |
| `--color-warning-text` | `#92400E` | Semantic | Warning text on tint (extra AA margin) |
| `--color-warning-tint` | `#FEF3C7` | Semantic | Warning badge and banner background |
| `--color-danger` | `#B42318` | Semantic | Error text, destructive buttons, cancelled/overdue icons |
| `--color-danger-tint` | `#FDECEA` | Semantic | Error banner and danger badge background |
| `--color-info-text` | `#1D4E89` | Semantic | Info badge foreground (`= --color-primary`) |
| `--color-info-tint` | `#E8F0FA` | Semantic | Info badge background (`= --color-primary-tint`) |

### 1.2 Dark Theme Tokens (`.dark` class toggle on `<html>`)

| Token | Value | Role | Usage |
|---|---|---|---|
| `--color-bg` | `#0B1220` | Neutral 60% | Dark app canvas |
| `--color-surface` | `#111C2D` | Neutral 60% | Elevated cards, data tables, dialogs |
| `--color-surface-subtle` | `#17253B` | Neutral 60% | Table headers, hover rows, skeletons |
| `--color-border` | `#24344D` | Structural 30% | Structural dividers |
| `--color-border-control` | `#566985` | Structural 30% | Interactive input/control borders (`>= 3:1`) |
| `--color-text` | `#E6EDF6` | Structural 30% | Primary readable copy |
| `--color-text-secondary` | `#9FB0C7` | Structural 30% | Secondary labels and metadata |
| `--color-text-placeholder` | `#6E809B` | Structural 30% | Input placeholders only |
| `--color-sidebar-bg` | `#09111E` | Structural 30% | Navigation rail |
| `--color-sidebar-text` | `#C9D3E3` | Structural 30% | Sidebar items |
| `--color-sidebar-active` | `#1D3557` | Structural 30% | Active item background |
| `--color-sidebar-active-text` | `#FFFFFF` | Structural 30% | Active item text |
| `--color-primary` | `#2B6CB0` | Brand 10% | Primary action button fill |
| `--color-primary-hover` | `#1F5696` | Brand 10% | Primary button hover fill |
| `--color-primary-text` | `#7AB3F5` | Brand 10% | Text links & inline primary labels on dark surfaces |
| `--color-primary-tint` | `#172B49` | Brand 10% | Info badge background (`#BFDBFE` foreground) |
| `--color-accent` | `#38B2B5` | Accent 10% | Dark mode accent icons, links, chart series |
| `--color-accent-tint` | `#112F34` | Accent 10% | Highlight surface |
| `--color-success-text` | `#6EE7B7` | Semantic | Success foreground on `#0F2E22` tint |
| `--color-success-tint` | `#0F2E22` | Semantic | Success badge/banner background |
| `--color-warning-text` | `#FCD34D` | Semantic | Warning foreground on `#33220B` tint |
| `--color-warning-tint` | `#33220B` | Semantic | Warning badge/banner background |
| `--color-danger-text` | `#FCA5A5` | Semantic | Danger foreground on `#3B1518` tint |
| `--color-danger-tint` | `#3B1518` | Semantic | Danger badge/banner background |

### 1.3 Chart Categorical Palette (Colorblind-Safe)

1. `#1D4E89` (Deep Blue — light `8.39:1` / dark `#60A5FA` `6.73:1`)
2. `#0F8B8D` (Teal — light `4.12:1` / dark `#38B2B5` `6.68:1`)
3. `#B45309` (Ochre Amber — light `5.02:1` / dark `#F59E0B`)
4. `#4B5563` (Cool Slate — light `7.56:1` / dark `#9CA3AF`)

Semantic green (`#1E7F4F`) and red (`#B42318`) are reserved strictly for explicit positive/negative or reconciled/variance series.

---

## 2. Measured WCAG 2.2 AA Contrast Verification

All contrast ratios below were calculated using the WCAG 2.2 relative luminance formula (`(L1 + 0.05) / (L2 + 0.05)`). Minimum thresholds: **4.5:1** normal text, **3.0:1** large text (`>= 18.67px` bold or `>= 24px`) and interactive UI borders/icons.

| Foreground / Fill Pair | Hex Pair | Measured Ratio | Requirement | Status |
|---|---|---|---|---|
| Light primary text on surface | `#1B2430` / `#FFFFFF` | **15.65:1** | `>= 4.5:1` | Pass (AAA) |
| Light primary text on canvas bg | `#1B2430` / `#F6F7F9` | **14.60:1** | `>= 4.5:1` | Pass (AAA) |
| Light secondary text on surface | `#5B6676` / `#FFFFFF` | **5.82:1** | `>= 4.5:1` | Pass (AA) |
| Light secondary text on canvas bg | `#5B6676` / `#F6F7F9` | **5.43:1** | `>= 4.5:1` | Pass (AA) |
| Light control border on surface | `#7B8596` / `#FFFFFF` | **3.72:1** | `>= 3.0:1` | Pass (AA UI) |
| Light control border on canvas bg | `#7B8596` / `#F6F7F9` | **3.48:1** | `>= 3.0:1` | Pass (AA UI) |
| Sidebar text on rail | `#C9D3E3` / `#0F1B2D` | **11.45:1** | `>= 4.5:1` | Pass (AAA) |
| Sidebar active text on active tint | `#FFFFFF` / `#1D3557` | **12.36:1** | `>= 4.5:1` | Pass (AAA) |
| White text on Primary button | `#FFFFFF` / `#1D4E89` | **8.39:1** | `>= 4.5:1` | Pass (AAA) |
| White text on Primary hover | `#FFFFFF` / `#163D6E` | **10.90:1** | `>= 4.5:1` | Pass (AAA) |
| Primary text on Primary tint | `#1D4E89` / `#E8F0FA` | **7.30:1** | `>= 4.5:1` | Pass (AAA) |
| Accent text (`#0B6E70`) on surface | `#0B6E70` / `#FFFFFF` | **6.04:1** | `>= 4.5:1` | Pass (AA) |
| Accent text (`#0B6E70`) on tint | `#0B6E70` / `#E6F4F4` | **5.35:1** | `>= 4.5:1` | Pass (AA) |
| Accent graphic (`#0F8B8D`) on surface | `#0F8B8D` / `#FFFFFF` | **4.12:1** | `>= 3.0:1` | Pass (AA UI/Chart only) |
| Success text (`#186A42`) on tint | `#186A42` / `#E6F4EC` | **5.82:1** | `>= 4.5:1` | Pass (AA) |
| Warning text (`#B45309`) on tint | `#B45309` / `#FEF3C7` | **4.51:1** | `>= 4.5:1` | Pass (AA) |
| Danger text (`#B42318`) on tint | `#B42318` / `#FDECEA` | **5.75:1** | `>= 4.5:1` | Pass (AA) |
| Light focus ring on canvas | `#1D4E89` / `#F6F7F9` | **7.83:1** | `>= 3.0:1` | Pass (AA UI) |
| Dark primary text on surface | `#E6EDF6` / `#111C2D` | **14.50:1** | `>= 4.5:1` | Pass (AAA) |
| Dark primary text on canvas bg | `#E6EDF6` / `#0B1220` | **15.88:1** | `>= 4.5:1` | Pass (AAA) |
| Dark secondary text on surface | `#9FB0C7` / `#111C2D` | **7.74:1** | `>= 4.5:1` | Pass (AAA) |
| Dark control border on surface | `#566985` / `#111C2D` | **3.06:1** | `>= 3.0:1` | Pass (AA UI) |
| Dark white text on Primary button | `#FFFFFF` / `#2B6CB0` | **5.42:1** | `>= 4.5:1` | Pass (AA) |
| Dark link `#7AB3F5` on surface | `#7AB3F5` / `#111C2D` | **7.81:1** | `>= 4.5:1` | Pass (AAA) |
| Dark accent `#38B2B5` on surface | `#38B2B5` / `#111C2D` | **6.68:1** | `>= 4.5:1` | Pass (AA) |
| Dark success text on tint | `#6EE7B7` / `#0F2E22` | **9.61:1** | `>= 4.5:1` | Pass (AAA) |
| Dark warning text on tint | `#FCD34D` / `#33220B` | **10.60:1** | `>= 4.5:1` | Pass (AAA) |
| Dark danger text on tint | `#FCA5A5` / `#3B1518` | **8.47:1** | `>= 4.5:1` | Pass (AAA) |
| Dark focus ring on surface | `#60A5FA` / `#111C2D` | **6.73:1** | `>= 3.0:1` | Pass (AA UI) |

---

## 3. Typography, Spacing, Shape & Motion

### 3.1 Self-Hosted Fonts & Type Scale
- **UI Sans:** `Inter` (`@fontsource/inter` bundled locally — zero external font CDN calls under strict CSP `font-src 'self'`).
- **Monospace:** `JetBrains Mono` (`@fontsource/jetbrains-mono`) strictly for order/PO/WO/invoice/journal numbers, SKUs, and trace IDs.
- **Weights Allowed:** `400` (Regular), `500` (Medium), `600` (Semibold) only.
- **Numeric Rules:** `font-variant-numeric: tabular-nums` on all tables, KPIs, and amounts. Money and quantities are right-aligned in tables and formatted with `Intl.NumberFormat` (no raw unformatted floats).

| Token | Size | Weight | Line Height | Usage |
|---|---|---|---|---|
| `--text-xs` | `12px` | `500` | `1.4` | Table metadata, helper text, badges, timestamps |
| `--text-sm` | `13px` | `500` | `1.4` | Table cells, compact form labels, filter pills |
| `--text-base` | `14px` | `400` | `1.5` | Body copy, inputs, navigation items |
| `--text-md` | `16px` | `600` | `1.45` | Section titles, card headers, dialog headings |
| `--text-lg` | `20px` | `600` | `1.4` | Sub-page headings |
| `--text-xl` | `24px` | `600` | `1.4` | Page header titles, primary KPI values |
| `--text-2xl` | `32px` | `600` | `1.4` | Login headline / summary total callouts |

### 3.2 Spacing Grid, Shape & Elevation
- **4px Grid:** `--space-1` (`4px`), `--space-2` (`8px`), `--space-3` (`12px`), `--space-4` (`16px`), `--space-6` (`24px`), `--space-8` (`32px`), `--space-12` (`48px`).
- **Page Padding:** Consistent `24px` (`--space-6`) around main workspace content; `16px` (`--space-4`) inside cards and filter bars.
- **Radius:** `6px` (`--radius-control`) on buttons, inputs, selects, badges, tabs; `8px` (`--radius-panel`) on cards, tables, modals, drawers.
- **Elevation:** `1px solid var(--color-border)` on panels; `--shadow-overlay: 0 4px 16px rgba(15, 27, 45, 0.12)` used strictly on dropdowns, popovers, toasts, and modal dialogs.
- **Motion:** `150ms cubic-bezier(0.2, 0, 0, 1)` on hover, focus rings, modal entry, and toast transitions; wrapped in `@media (prefers-reduced-motion: reduce)` (`0ms`).

---

## 4. Reusable Component Library (`frontend/src/components/`)

Every UI page composes strictly these token-driven primitives (built on Radix UI primitives + `lucide-react` icons exclusively):

1. **App Layout:** `AppShell` (collapsible sidebar + main viewport), `SidebarNav` (role-filtered module groups), `TopBar` (global search command bar, dynamic breadcrumbs, attention popover, user menu, theme toggle, language/RTL switcher).
2. **Data Display:** `PageHeader` (title, mono subtitle/ID, status badge, primary/secondary actions), `KpiCard` (metric, formatted tabular value, subtle link/context — never 4 identical decorative cards), `DataTable` (TanStack Table v8: sticky `<thead>`, server-side sorting & pagination, column visibility toggle, saved filter presets, CSV export, keyboard row focus), `StatusBadge` (semantic tint + border + Lucide icon + text), `OrderLifecycleStepper` (5-stage Order-to-Cash horizontal stepper), `AuditTimeline` (chronological actor/action/diff feed), `MoneyCell` / `MonoId`.
3. **Forms & Feedback:** `FormSection`, `FormField` (label above input, required `*` indicator, inline validation error, unsaved-changes dirty guard), `Button` (`primary`, `secondary`, `ghost`, `danger`), `ConfirmDialog` (Radix AlertDialog mandatory before destructive/financial postings, voiding, period closing, cancellations), `TraceErrorBanner` (displays API `error.message`, `error.code`, copyable `trace_id`, and retry button), `EmptyState` (clear message + next permitted CTA), `TableSkeleton` / `CardSkeleton`, `ToastRegion`.

---

## 5. Companion Design Documents & Security Rules

- **Page Map & Per-Role Navigation:** See [page-map-and-navigation.md](page-map-and-navigation.md)
- **Six Key Screen Wireframes:** See [wireframes.md](wireframes.md)
- **Missing Backend Endpoints Proposal:** See [missing-endpoints.md](missing-endpoints.md)
- **Frontend Security & Accessibility Guarantees:**
  - Access JWT stored in **React memory only** (zero `localStorage`/`sessionStorage`); refresh JWT remains `HttpOnly`, `Secure`, `SameSite=Strict` via same-origin `/api/v1/` Nginx proxy with `X-CSRFToken`.
  - No `dangerouslySetInnerHTML`; all backend error messages and notes rendered strictly as escaped React text nodes.
  - Typed API client generated directly from [openapi.yaml](../api/openapi.yaml) (`openapi-typescript`) so contract drift breaks CI (`tsc --noEmit`).
  - Central HTTP interceptor handles `401` (silent single-flight refresh -> redirect `/login`) and `403` (render `<AccessDeniedPage />` without leaking endpoints).
  - Full `i18next` structure (`en` default, RTL `dir="rtl"` logical CSS properties `ms-*`/`pe-*`/`start`/`end` ready for Urdu).
