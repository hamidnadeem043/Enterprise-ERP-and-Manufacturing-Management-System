# Apex ERP Design System Specification

> **Design Baseline:** Matches the approved flat enterprise dashboard visual reference — `220px` dark navy sidebar (`#0F1B2D`), crisp white top bar, `#F6F7F9` canvas, navy page titles (`#1F3864`), `1px #E1E5EB` bordered flat `8px`-radius panels, zero shadows on resting surfaces, zero gradients, and zero emoji.

---

## 1. Color System (60-30-10 Rule)

- **60% Neutrals:** Page canvas (`#F6F7F9`), elevated flat card/table surfaces (`#FFFFFF`).
- **30% Structural Secondary:** Dark navy sidebar (`#0F1B2D`), borders (`#E1E5EB`), navy headings (`#1F3864`), primary/secondary text hierarchy.
- **10% Brand & Accent:** Brand blue (`#1D4E89`) for primary actions, avatar, approval KPI, and pipeline bars; teal (`#0F8B8D` / `#0B6E70`) used sparingly (e.g., `Invoiced` completion bar and positive trend callouts).
- **Strict Rules:** Flat surfaces (`box-shadow: none` on cards/panels; `1px` border `#E1E5EB`), `box-shadow` used only when an overlay (`ConfirmDialog`, dropdown popover, toast) floats above content. Status badges always include **text + Lucide icon** (never color alone) with `>= 4.5:1` contrast.

### 1.1 Light Theme Tokens

| Token | Value | Role | Usage |
|---|---|---|---|
| `--color-bg` | `#F6F7F9` | Neutral 60% | App canvas behind all panels |
| `--color-surface` | `#FFFFFF` | Neutral 60% | Top bar, cards, tables, modals, drawers |
| `--color-surface-subtle` | `#F0F2F5` | Neutral 60% | Sticky table header tint, row hover, skeleton |
| `--color-border` | `#E1E5EB` | Structural 30% | `1px` flat borders on cards, tables, topbar |
| `--color-border-control` | `#7B8596` | Structural 30% | Form input/select/checkbox borders (`>= 3.0:1` WCAG UI) |
| `--color-page-title` | `#1F3864` | Structural 30% | Navy `<h1>` page titles (from visual reference) |
| `--color-text` | `#1B2430` | Structural 30% | Primary body copy, table values, KPI figures |
| `--color-text-secondary` | `#5B6676` | Structural 30% | Muted subtitles, KPI labels, column headers |
| `--color-text-placeholder` | `#8791A1` | Structural 30% | Input placeholders only (never essential text) |
| `--color-sidebar-bg` | `#0F1B2D` | Structural 30% | Fixed `220px` dark navy sidebar rail |
| `--color-sidebar-heading` | `#8EA0B8` | Structural 30% | Uppercase group headers (`SALES`, `OPERATIONS`, `FINANCE`, `ADMIN`) |
| `--color-sidebar-text` | `#C9D3E3` | Structural 30% | Sidebar navigation labels and icons |
| `--color-sidebar-active` | `#1D3557` | Structural 30% | Active sidebar item pill tint (`6px` radius) |
| `--color-sidebar-active-text` | `#FFFFFF` | Structural 30% | Active sidebar item text and icon |
| `--color-primary` | `#1D4E89` | Brand 10% | Primary buttons, avatar badge, pending KPI figure, pipeline bars |
| `--color-primary-hover` | `#163D6E` | Brand 10% | Primary button/link hover fill |
| `--color-primary-tint` | `#E8F0FA` | Brand 10% | Pipeline track background, `Awaiting approval` / info badge fill |
| `--color-primary-text` | `#1D4E89` | Brand 10% | Primary link/KPI/badge text (`>= 4.5:1`) |
| `--color-accent` | `#0F8B8D` | Accent 10% | `Invoiced` bar / chart accent (`4.12:1` graphic) |
| `--color-accent-text` | `#0B6E70` | Accent 10% | Accessible teal text & solid fill (`>= 4.5:1`) |
| `--color-accent-tint` | `#E6F4F4` | Accent 10% | Teal pipeline track & accent tint |
| `--color-success` | `#1E7F4F` | Semantic | Completed icons, positive chart values |
| `--color-success-text` | `#186A42` | Semantic | `Ready to dispatch` / `Paid` badge text on tint (`>= 4.5:1`) |
| `--color-success-tint` | `#E6F4EC` | Semantic | Success badge background |
| `--color-warning` | `#B45309` | Semantic | Warning accent border / chart bar |
| `--color-warning-card-bg` | `#FEF3C7` | Semantic | `Below reorder level` warning KPI card background |
| `--color-warning-card-border` | `#E5C76B` | Semantic | Subtle warm amber border on warning KPI card |
| `--color-warning-text` | `#92400E` | Semantic | Warning KPI title/figure & `Overdue` badge text on `#FEF3C7` (`6.37:1`) |
| `--color-warning-tint` | `#FEF3C7` | Semantic | Warning badge background |
| `--color-danger` | `#B42318` | Semantic | Destructive action buttons and danger accent |
| `--color-danger-text` | `#B42318` | Semantic | `Shortage` / `Cancelled` badge text and form validation errors |
| `--color-danger-tint` | `#FDECEA` | Semantic | Danger badge & error banner background |

### 1.2 Dark Theme Tokens (`.dark` class toggle on `<html>`)

| Token | Value | Role | Usage |
|---|---|---|---|
| `--color-bg` | `#0B1220` | Neutral 60% | Dark canvas |
| `--color-surface` | `#111C2D` | Neutral 60% | Flat cards, tables, topbar, modals |
| `--color-surface-subtle` | `#17253B` | Neutral 60% | Table headers, hover rows, skeletons |
| `--color-border` | `#24344D` | Structural 30% | `1px` panel borders |
| `--color-border-control` | `#566985` | Structural 30% | Input/select borders (`3.06:1`) |
| `--color-page-title` | `#E6EDF6` | Structural 30% | Adapted high-contrast page title for dark canvas |
| `--color-text` | `#E6EDF6` | Structural 30% | Primary body & table text |
| `--color-text-secondary` | `#9FB0C7` | Structural 30% | Muted subtitles & labels |
| `--color-text-placeholder` | `#6E809B` | Structural 30% | Input placeholders only |
| `--color-sidebar-bg` | `#09111E` | Structural 30% | Navigation rail |
| `--color-sidebar-heading` | `#8EA0B8` | Structural 30% | Sidebar group labels |
| `--color-sidebar-text` | `#C9D3E3` | Structural 30% | Sidebar navigation labels and icons |
| `--color-sidebar-active` | `#1D3557` | Structural 30% | Active item tint |
| `--color-sidebar-active-text` | `#FFFFFF` | Structural 30% | Active sidebar item text |
| `--color-primary` | `#245C99` | Brand 10% | Primary button fill (`>= 4.5:1` with white label) |
| `--color-primary-hover` | `#1C4B7D` | Brand 10% | Primary button hover fill |
| `--color-primary-tint` | `#172B49` | Brand 10% | Info badge background & pipeline track |
| `--color-primary-text` | `#7AB3F5` | Brand 10% | Links & pending-approval highlight number |
| `--color-accent` | `#0E7D80` | Accent 10% | Teal bar/accent fill (`>= 4.5:1` with white label) |
| `--color-accent-text` | `#38B2B5` | Accent 10% | Teal text & highlight on dark surfaces |
| `--color-accent-tint` | `#112F34` | Accent 10% | Teal track background |
| `--color-success` | `#18794E` | Semantic | Completed fill |
| `--color-success-text` | `#6EE7B7` | Semantic | Foreground on `#0F2E22` tint |
| `--color-success-tint` | `#0F2E22` | Semantic | Success badge background |
| `--color-warning` | `#B45309` | Semantic | Warning border/accent |
| `--color-warning-card-bg` | `#33220B` | Semantic | Below-reorder warning KPI card background |
| `--color-warning-card-border` | `#785219` | Semantic | Warning KPI card border |
| `--color-warning-text` | `#FCD34D` | Semantic | Foreground on `#33220B` tint |
| `--color-warning-tint` | `#33220B` | Semantic | Warning badge background |
| `--color-danger` | `#B91C1C` | Semantic | Destructive button fill (`>= 4.5:1` with white label) |
| `--color-danger-text` | `#FCA5A5` | Semantic | Foreground on `#3B1518` tint |
| `--color-danger-tint` | `#3B1518` | Semantic | Danger badge & banner background |

---

## 2. Measured WCAG 2.2 AA Contrast Verification

Calculated via WCAG relative luminance (`(L1 + 0.05) / (L2 + 0.05)`):

| Foreground / Background Pair | Hex Pair | Ratio | Threshold | Result |
|---|---|---|---|---|
| Page title `#1F3864` on `#F6F7F9` | `#1F3864` / `#F6F7F9` | **10.84:1** | `>= 4.5:1` | Pass (AAA) |
| Primary text on `#FFFFFF` | `#1B2430` / `#FFFFFF` | **15.65:1** | `>= 4.5:1` | Pass (AAA) |
| Primary text on `#F6F7F9` | `#1B2430` / `#F6F7F9` | **14.60:1** | `>= 4.5:1` | Pass (AAA) |
| Secondary text on `#FFFFFF` | `#5B6676` / `#FFFFFF` | **5.82:1** | `>= 4.5:1` | Pass (AA) |
| Secondary text on `#F6F7F9` | `#5B6676` / `#F6F7F9` | **5.43:1** | `>= 4.5:1` | Pass (AA) |
| Sidebar text on `#0F1B2D` | `#C9D3E3` / `#0F1B2D` | **11.45:1** | `>= 4.5:1` | Pass (AAA) |
| Sidebar active on `#1D3557` | `#FFFFFF` / `#1D3557` | **12.36:1** | `>= 4.5:1` | Pass (AAA) |
| Control border on `#FFFFFF` | `#7B8596` / `#FFFFFF` | **3.72:1** | `>= 3.0:1` | Pass (AA UI) |
| Control border on `#F6F7F9` | `#7B8596` / `#F6F7F9` | **3.48:1** | `>= 3.0:1` | Pass (AA UI) |
| White on Primary `#1D4E89` | `#FFFFFF` / `#1D4E89` | **8.39:1** | `>= 4.5:1` | Pass (AAA) |
| Primary on `#FFFFFF` (KPI figure) | `#1D4E89` / `#FFFFFF` | **8.39:1** | `>= 4.5:1` | Pass (AAA) |
| Info badge `#1D4E89` on `#E8F0FA` | `#1D4E89` / `#E8F0FA` | **7.30:1** | `>= 4.5:1` | Pass (AAA) |
| Accent graphic `#0F8B8D` on `#FFFFFF` | `#0F8B8D` / `#FFFFFF` | **4.12:1** | `>= 3.0:1` | Pass (AA UI/Bar) |
| Accent text `#0B6E70` on `#FFFFFF` | `#0B6E70` / `#FFFFFF` | **6.04:1** | `>= 4.5:1` | Pass (AA) |
| Success badge `#186A42` on `#E6F4EC` | `#186A42` / `#E6F4EC` | **5.82:1** | `>= 4.5:1` | Pass (AA) |
| Warning KPI/badge `#92400E` on `#FEF3C7` | `#92400E` / `#FEF3C7` | **6.37:1** | `>= 4.5:1` | Pass (AA) |
| Danger badge `#B42318` on `#FDECEA` | `#B42318` / `#FDECEA` | **5.75:1** | `>= 4.5:1` | Pass (AA) |
| Dark primary text on `#111C2D` | `#E6EDF6` / `#111C2D` | **14.50:1** | `>= 4.5:1` | Pass (AAA) |
| Dark secondary text on `#111C2D` | `#9FB0C7` / `#111C2D` | **7.74:1** | `>= 4.5:1` | Pass (AAA) |
| Dark control border on `#111C2D` | `#566985` / `#111C2D` | **3.06:1** | `>= 3.0:1` | Pass (AA UI) |
| Dark link `#7AB3F5` on `#111C2D` | `#7AB3F5` / `#111C2D` | **7.81:1** | `>= 4.5:1` | Pass (AAA) |
| Dark success `#6EE7B7` on `#0F2E22` | `#6EE7B7` / `#0F2E22` | **9.61:1** | `>= 4.5:1` | Pass (AAA) |
| Dark warning `#FCD34D` on `#33220B` | `#FCD34D` / `#33220B` | **10.60:1** | `>= 4.5:1` | Pass (AAA) |
| Dark danger `#FCA5A5` on `#3B1518` | `#FCA5A5` / `#3B1518` | **8.47:1** | `>= 4.5:1` | Pass (AAA) |
| White on Dark primary `#245C99` | `#FFFFFF` / `#245C99` | **6.85:1** | `>= 4.5:1` | Pass (AA) |
| White on Dark danger `#B91C1C` | `#FFFFFF` / `#B91C1C` | **6.47:1** | `>= 4.5:1` | Pass (AA) |
| White on Dark success `#18794E` | `#FFFFFF` / `#18794E` | **5.45:1** | `>= 4.5:1` | Pass (AA) |
| White on Dark accent `#0E7D80` | `#FFFFFF` / `#0E7D80` | **4.93:1** | `>= 4.5:1` | Pass (AA) |
| Dark info `#7AB3F5` on `#172B49` | `#7AB3F5` / `#172B49` | **6.44:1** | `>= 4.5:1` | Pass (AA) |

---

## 3. Deviations & Adaptations from Visual Reference (and Why)

| Area | Visual Reference | Adaptation in Production Spec | Reason |
|---|---|---|---|
| **Status Badges** | Text-only pills (`Awaiting approval`, `Ready to dispatch`, `Shortage`, `Overdue`) | Add a `14px` `lucide-react` icon left of each badge label; adjust green text from `#1E7F4F` (`4.40:1`) to `#186A42` (`5.82:1`) on `#E6F4EC`, and teal text `#0B6E70` (`6.04:1`) | Section 11.3 requires icon + text ("never rely on color alone") and `>= 4.5:1` measured WCAG AA contrast |
| **Needs Attention Table Overflow** | Shows inner horizontal/vertical scrollbars around rows | Render clean responsive columns with zero horizontal overflow at `>= 1280px` and clean row capping (`View all` link) | Eliminates clipped columns and inner scrollbar clutter while keeping keyboard focusability |
| **Sidebar Taxonomy & Collapsibility** | Fixed `220px` rail with `SALES`, `OPERATIONS`, `FINANCE` | Keep exact `220px` desktop rail and 3 core groups (`SALES`, `OPERATIONS`, `FINANCE`) + `ADMIN` group strictly for `manager`/`admin`; hide unauthorized items per role and collapse into drawer below `1024px` | Required by Section 11.5 (role-filtered navigation, `Admin` module) and Section 11.8 (usable on tablet) |
| **Top Bar Controls** | Search input + user avatar/name/role | Keep exact labelled search left + avatar/name/role right; add subtle icon buttons for **Theme (`Light/Dark`)**, **Locale (`EN/UR`)**, and **Logout** in the user menu | Required by Section 11.2 (`react-i18next`/RTL), Section 11.3 (dark mode toggle), and Section 5 (authenticated logout) |
| **Dashboard Second Chart** | 1 chart (`Order-to-cash pipeline`) + `Needs attention` table | Preserve exact 2-panel top row above the fold; place a second focused flat chart (**Inventory Valuation by Category**) cleanly below in the dashboard grid | Satisfies Section 11.5 ("two focused charts") while preserving the reference's above-the-fold layout |
| **Page Title in Dark Mode** | Navy `#1F3864` page heading | Light mode uses `#1F3864` (`10.84:1`); dark mode swaps `--color-page-title` to `#E6EDF6` (`15.88:1`) | Prevents illegible dark-navy text on dark `#0B1220` background |

---

## 4. Typography, Spacing, Shape & Component Library

- **Fonts:** Self-hosted `Inter` (`@fontsource/inter`, weights `400`, `500`, `600`) for UI; `JetBrains Mono` (`@fontsource/jetbrains-mono`) for SKUs, document IDs (`SO-...`, `PR-...`, `WO-...`, `INV-...`), and `trace_id`s.
- **Scale:** `12px`, `13px`, `14px` (base), `16px`, `20px`, `24px`, `32px`; line height `1.4`–`1.6`; `tabular-nums` and `Intl.NumberFormat` on all numbers/money.
- **Grid & Radii:** `4px` base unit (`4`, `8`, `12`, `16`, `24`, `32`, `48`), `24px` page padding, `6px` control radius, `8px` panel radius, `1px` borders, `150ms` transitions respecting `prefers-reduced-motion`.
- **Components:** `AppShell`, `SidebarNav`, `TopBar`, `KpiCard` (default, warning, brand-accent variants), `PipelineBarChart`, `ValuationBarChart`, `DataTable` (TanStack Table v8: sticky header, sort, pagination, column toggle, saved filters, CSV export), `StatusBadge`, `OrderLifecycleStepper`, `AuditTimeline`, `ConfirmDialog`, `TraceErrorBanner`, `EmptyState`, `Skeleton`, `ToastRegion`.

Companion specs: [page-map-and-navigation.md](page-map-and-navigation.md) · [wireframes.md](wireframes.md) · [missing-endpoints.md](missing-endpoints.md)
