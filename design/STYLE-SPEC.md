# NoDoubt Scanner — style spec

Qt 6 / PySide6 stylesheet (QSS) on the **Fusion** style. No application code is in this folder; this is the visual contract.

**Dark is the default.** Three themes ship: dark, light, and Monokai, with an in-app toggle. The app is used for long desk sessions next to a camera preview, and a dark chrome keeps glare down and makes the live feed and card art easier to read.

Accent comes from NoDoubt Proxy’s Option B ink, `ACCENT = (22, 70, 86)` → **`#164656`**. On dark UI that value is too dull for a primary button, so the dark accent is a lifted sibling **`#1C7A8C`** that still reads as the same teal and meets WCAG AA for white label text (4.99:1). Light UI uses the brand value as-is.

Do not imitate the official Magic card back or Wizards branding. The small diamond in the title bar is the only mark, taken from the NoDoubt card-back language.

Mockup source: `scanner-mockup.html` + `styles.css`. Rendered mockups are not kept in the repository because they showed real card artwork. Screenshots of the built app are in `docs/screenshots/`.

---

## 1. Color tokens

Use these exact hex values. In QSS, define them once as comments at the top of the sheet and paste the hex into rules; Qt does not support CSS custom properties.

### Dark (default)

| Token | Hex | Use |
|---|---|---|
| bg | `#0E1417` | Window / page behind panels |
| surface | `#161E22` | Panels, table odd rows |
| surface-2 | `#1C262B` | Headers, even rows, secondary buttons |
| border | `#2A363C` | Panel, input, and table hairlines |
| border-strong | `#3A4A52` | Unchecked checkbox, stronger rules |
| text | `#E8EEF0` | Body, table, input values |
| text-muted | `#8A9BA3` | Section labels, hints, counts captions, keycaps |
| accent | `#1C7A8C` | Primary button, checked toggle, selected-result bar, slider fill |
| accent-hover | `#186E7E` | Primary hover |
| accent-pressed | `#145A68` | Primary pressed |
| accent-text | `#FFFFFF` | Text/icons on accent fills |
| accent-subtle | `#1C7A8C` at 18% on surface | Selected printing row, “Scan” mode chip |
| focus | `#4DB8C9` | Keyboard focus ring (not body text) |
| danger | `#E07070` | Delete, error status text |
| danger-bg | `#3A2224` | Error status bar background |
| success | `#5FBE90` | Success status, high OCR chip |
| success-bg | `#1A2F28` | Success chip / status wash |
| flagged-bg | `#3F3414` | Flagged / low-confidence row |
| flagged-text | `#F6E7B2` | All text on a flagged row |
| flagged-bar | `#C4A35A` | 3px left edge on a flagged row |
| selected-row | `#1A3A42` | Selected table row (not flagged) |
| selected-flagged-bg | `#343622` | Selected **and** flagged row |
| hover-row | `#1A2428` | Table row hover |
| titlebar | `#12191C` | Title bar and status bar |
| input-bg | `#12191C` | Inputs, combos, results list |
| track | `#2A363C` | Slider track, scroll groove |
| chip-bg | `#2C250E` | Value / Low conf chips |
| chip-text | `#F6E7B2` | Chip labels |
| disabled-bg | `#2A3F45` | Disabled primary fill |
| disabled-text | `#7A8B90` | Disabled control text |

### Light

| Token | Hex | Use |
|---|---|---|
| bg | `#E8EEF0` | Window |
| surface | `#FFFFFF` | Panels, table odd rows |
| surface-2 | `#F3F6F7` | Headers, even rows, secondary buttons |
| border | `#D0D8DC` | Hairlines |
| border-strong | `#B7C2C8` | Unchecked checkbox |
| text | `#142026` | Body |
| text-muted | `#5C6E76` | Labels, hints |
| accent | `#164656` | Primary (brand teal-navy) |
| accent-hover | `#123A48` | Primary hover |
| accent-pressed | `#0E2F3A` | Primary pressed |
| accent-text | `#FFFFFF` | Text on accent |
| accent-subtle | `#164656` at 10% on surface | Selected printing, mode chip |
| focus | `#1C7A8C` | Focus ring |
| danger | `#B42323` | Delete, error text |
| danger-bg | `#FDECEC` | Error status background |
| success | `#1B7A4A` | Success status, high OCR |
| success-bg | `#E5F5EC` | Success wash |
| flagged-bg | `#F8E7A0` | Flagged row |
| flagged-text | `#3A2F0A` | All text on a flagged row |
| flagged-bar | `#C4A35A` | 3px left edge |
| selected-row | `#D5E8EC` | Selected row |
| selected-flagged-bg | `#EDE7B7` | Selected **and** flagged row |
| hover-row | `#EEF3F5` | Row hover |
| titlebar | `#F7F9FA` | Title bar and status bar |
| input-bg | `#FFFFFF` | Inputs |
| track | `#D0D8DC` | Slider track |
| chip-bg | `#E8D078` | Value / Low conf chips |
| chip-text | `#3A2F0A` | Chip labels |
| disabled-bg | `#D5DEE1` | Disabled primary fill |
| disabled-text | `#5C6E76` | Disabled control text |

### Monokai

Classic Monokai: background `#272822`, foreground `#F8F8F2`, comment `#75715E`, line highlight `#3E3D32`, selection `#49483E`, yellow `#E6DB74`, orange `#FD971F`, red/pink `#F92672`, purple `#AE81FF`, cyan `#66D9EF`, green `#A6E22E`. Mapped onto the same token names as dark and light so one QSS template can swap token sets.

Two classic values cannot be used as-is for 13px text: comment `#75715E` is 3.03:1 on `#272822`, and pink `#F92672` is 3.93:1 on `#272822`. `text-muted` is a lifted comment khaki, and `danger` is a lifted pink. The raw palette values still appear as `surface-2`, `selected-row` / `border`, `flagged-text`, `focus`, `accent`, and the window close-hover.

| Token | Hex | Use |
|---|---|---|
| bg | `#272822` | Window (classic Monokai background) |
| surface | `#2E2F28` | Panels, table odd rows |
| surface-2 | `#3E3D32` | Headers, even rows, secondary buttons (classic line highlight) |
| border | `#49483E` | Panel, input, and table hairlines (classic selection) |
| border-strong | `#616054` | Unchecked checkbox, stronger rules |
| text | `#F8F8F2` | Body, table, input values (classic foreground) |
| text-muted | `#B2AC8F` | Labels, hints, keycaps (lifted from comment `#75715E`) |
| accent | `#A6E22E` | Primary button, checked toggle, selected-result bar, slider fill |
| accent-hover | `#92C728` | Primary hover |
| accent-pressed | `#7DAA22` | Primary pressed |
| accent-text | `#272822` | Dark text on green (9.58:1). Do not use white — it is 1.55:1 on `#A6E22E`. |
| accent-subtle | `#A6E22E` at 18% on surface | Selected printing row, “Scan” / “Monokai” chips |
| focus | `#66D9EF` | Keyboard focus ring (classic cyan) |
| danger | `#FF6B9D` | Delete, error status text (lifted from `#F92672`) |
| danger-bg | `#351E24` | Error status bar background |
| success | `#A6E22E` | Success status, high OCR chip |
| success-bg | `#363E23` | Success chip / status wash |
| flagged-bg | `#4D4C32` | Flagged / low-confidence row (20% `#E6DB74` into `#272822`) |
| flagged-text | `#E6DB74` | All text on a flagged row (classic yellow) |
| flagged-bar | `#E6DB74` | 3px left edge on a flagged row |
| selected-row | `#49483E` | Selected table row, not flagged (classic selection) |
| selected-flagged-bg | `#3F3E2C` | Selected **and** flagged row |
| hover-row | `#35362E` | Table row hover |
| titlebar | `#1F201B` | Title bar and status bar |
| input-bg | `#1F201B` | Inputs, combos, results list |
| track | `#49483E` | Slider track, scroll groove |
| chip-bg | `#2E2D1C` | Value / Low conf chips |
| chip-text | `#E6DB74` | Chip labels |
| disabled-bg | `#3A3C2A` | Disabled primary fill |
| disabled-text | `#B2AC8F` | Disabled control text |

On Monokai, the check mark and primary-button keycaps use `accent-text` (`#272822`), not white.

Never put `text-muted` on a flagged row; it fails AA on `flagged-bg`. Paint every cell in that row with `flagged-text`.

---

## 2. Typography

Ship **Inter** (variable, or static Regular/Medium/SemiBold/Bold) and **JetBrains Mono**. Windows fallbacks: `Segoe UI Variable`, `Segoe UI` for UI; `Cascadia Mono`, `Consolas` for mono. The files used in the mockup are in `assets/`.

| Role | Font | Size | Weight | Notes |
|---|---|---|---|---|
| Title bar / app name | Inter | 13px | 600 | Letter-spacing −0.01em |
| Section header | Inter | 11px | 650 | Uppercase, letter-spacing 0.08em, `text-muted` |
| Field label | Inter | 10.5–11px | 600 | Uppercase, letter-spacing 0.04em, `text-muted` |
| Body / inputs / buttons | Inter | 13px | 400 body, 600 buttons | Line-height 1.35 |
| Table body | Inter | 12.5px | 400 | 32px row height |
| Table header | Inter | 10.5px | 650 | Uppercase, letter-spacing 0.05em, `text-muted` |
| Mono / numbers / IDs | JetBrains Mono | 12–13px | 500 | Set, collector number, qty, bin, lang, TCGplayer Id, USD ref, last-scanned meta |
| Hint / status | Inter | 11px hint, 12px status | 400 | |
| Keycaps | Inter | 10px | 550 | `text-muted` |
| Chips | Inter | 11px | 600 | |

Enable tabular figures on every numeric column (`font-variant-numeric: tabular-nums`, or just use the mono font). Qt will not honor Inter’s `tnum` feature reliably in QSS — use JetBrains Mono / Cascadia Mono for those cells.

---

## 3. Spacing and radius

Spacing scale: **4 / 8 / 12 / 16 / 20 / 24**.

- Window padding around the panel grid: 12px
- Gap between panels: 10px
- Panel inner padding: 10–12px
- Control height: **28px** (primary footer/Add can stay 28–32px)
- Title bar: 36px
- Section header strip: 32px
- Table header: 28px; table row: 32px
- Toolbar: 44px; status bar: 26px
- Input / button horizontal padding: 8–12px

Corner radius:

- Panels and the camera preview: **8px**
- Buttons, inputs, combos, results list: **6px**
- Chips, keycaps, mode switch: **4px** (chips may be fully pill-shaped)
- Checkboxes: **3px**
- Slider thumb: 12px circle; track 4px pill

---

## 4. Component states

### Primary button (Add, Export CSVs)

| State | Background | Border | Text |
|---|---|---|---|
| Normal | accent | accent | accent-text |
| Hover | accent-hover | accent-hover | accent-text |
| Pressed | accent-pressed | accent-pressed | accent-text |
| Disabled | disabled-bg | disabled-bg | disabled-text |
| Focus | same as normal | **focus**, 2px | accent-text |

Do not drop the focus ring just because the button is already accent-colored. A 2px `focus` border (or a 2px outline offset by 2px if you draw it in a proxy style) must remain visible.

### Secondary button (Search, Import SKU map)

| State | Background | Border | Text |
|---|---|---|---|
| Normal | surface-2 | border | text |
| Hover | a step toward border | border-strong | text |
| Pressed | bg | border-strong | text |
| Disabled | surface | border | disabled-text |
| Focus | surface-2 | **focus**, 2px | text |

### Danger / ghost (Delete row)

Transparent background, `border` hairline, `danger` text. Hover uses `danger-bg`. Focus gets the same `focus` ring as secondary, not a red ring — keyboard focus stays the same color everywhere.

### Inputs and combos (QLineEdit, QComboBox, QSpinBox)

| State | Background | Border |
|---|---|---|
| Normal | input-bg | border |
| Hover | input-bg | border-strong |
| Focus | input-bg | **focus**, 2px. Target look is a 3px 35%-opacity glow outside the border (see mockup search field). QSS cannot do the glow; the 2px solid `focus` border is the required minimum. |
| Disabled | surface-2 | border, text disabled-text |

Dropdown arrow and spinbox steppers use `text-muted`.

### Checkboxes and the Auto / Manual toggle

- Checkbox 14×14, radius 3. Checked: accent fill, check mark in `accent-text` (white in dark and light; `#272822` in Monokai). Unchecked: input-bg, border-strong.
- Focus: 2px `focus` ring around the indicator.
- Auto / Manual is a two-segment control (QToolButton exclusive group or similar). The on segment is accent fill + accent-text. The off segment is transparent + text-muted. Keycap `T` sits beside it.

### Sliders (exposure, focus)

Track `track`, 4px. Fill and thumb only when Auto is off: fill = accent, thumb = light (≈ `#F2F6F7`) with a 12px diameter. When Auto is checked, the slider is enabled-looking but dimmed to ~40% opacity and is not keyboard-focusable (the checkbox is).

### Table (QTableView / QTableWidget)

- Header: surface-2 background, 11px uppercase muted label, 1px border-bottom.
- Alternating rows: surface / surface-2. Turn `alternatingRowColors` on, but **flagged and selected rows override the zebra**.
- Hover: hover-row, only when the row is not selected.
- Selected (unflagged): selected-row, body `text`.
- Flagged (low confidence, value, SKU unknown, etc.): flagged-bg, flagged-text, 3px flagged-bar on the left edge of the first cell.
- Selected + flagged: selected-flagged-bg, flagged-text, 3px **accent** bar on the left (so selection is still obvious on a yellow row).
- Chips in the Flags column: chip-bg / chip-text, 4px radius or pill, 1px hairline mixed from flagged-bar.

QSS cannot color individual rows from a model flag. Implement flagged (and selected+flagged) with a `QStyledItemDelegate`, or with `BackgroundRole` / `ForegroundRole` on the model. Do not try to hack it with `:nth-child` or hardcoded row numbers.

### Status bar

| Kind | Text | Bar background |
|---|---|---|
| Normal | text-muted | titlebar |
| Success | success | titlebar (optional success-bg wash) |
| Error | danger | danger-bg |

A 6px current-color dot before the message is optional. Errors must not rely on color alone — keep the wording explicit, as in “Scryfall cache update failed: …”.

### Keyboard focus (required)

Every interactive control — buttons, inputs, combos, spinboxes, checkboxes, the capture toggle, sliders (when Manual), and the table — shows the `focus` ring when it has keyboard focus. Do not set `outline: none` without a replacement. The mockup shows the target ring on the search field.

---

## 5. Layout notes (so upcoming features have a home)

Keep the three-panel top row + rows table + toolbar + status bar.

- **Last scanned** is its own center column, not a thumbnail tucked under the add form. In a future Bulk sort mode this column becomes the large pile label; a muted Scan / Bulk sort switch in the title bar is enough of a hook — do not build the sort UI now.
- Camera header already has the Auto/Manual capture toggle (`T`) and an OCR confidence chip. Mid/low confidence should switch that chip to the warning/flagged colors.
- Keycaps next to the controls they belong to: `T` capture, `F` finish, `1–5` condition, `+` `−` qty, `Ctrl+F` search, `Ctrl+Z` undo, `Ctrl+E` export.
- Toolbar counts: Rows, Cards, and **USD ref** (Scryfall lagged reference total — never a list price, and never written into the staged TCGplayer file).
- Value flags are chips in the Flags column plus the flagged row treatment.
- **Theme toggle** sits in the title bar, to the left of the window caption buttons: Dark / Light / Monokai. Persist the choice with `QSettings` (for example `Organization=HernandoMedia`, `Application=NoDoubtScanner`, key `ui/theme` = `dark` | `light` | `monokai`). Default is `dark` when the key is missing. Apply the three token sets through **one QSS template** (string replace or a small dict of token → hex, then `app.setStyleSheet(...)`); also update the `QPalette` to match. Do not maintain three full copies of the stylesheet.

---

## 6. Qt / QSS implementation notes

1. **`app.setStyle("Fusion")` first**, then apply the QSS, and also set a `QPalette` for Window, Base, Text, Button, Highlight, HighlightedText, and PlaceholderText. Some native elements ignore QSS if the palette still looks like a light Windows Fusion theme.
2. QSS **cannot** do box-shadows, `color-mix`, CSS variables, or a true offset focus ring. Use solid hex, a 2px `focus` border, and a delegate for anything per-row.
3. `border-radius` works on QFrame, QPushButton, QLineEdit, QComboBox, and QTextEdit in Qt 6. The table itself usually stays square; the panel around it carries the 8px radius.
4. QComboBox needs explicit rules for `QComboBox`, `::drop-down`, `::down-arrow`, and `QComboBox QAbstractItemView`. QSpinBox needs `::up-button` / `::down-button`. QSlider needs `::groove`, `::sub-page`, `::handle`. QCheckBox needs `::indicator:checked` / `:unchecked` / `:focus`.
5. For the window chrome, a native Windows 11 dark title bar is acceptable. A custom title bar is optional and should match `titlebar` / 36px.
6. Keyboard navigation and the focus ring are part of this spec, not polish.
7. Themes: keep a single QSS template and swap the token hex values (see Theme toggle in §5). Changing the theme should not rebuild widgets, only the stylesheet, palette, and the toggle’s current-item state.

---

## 7. Contrast (WCAG AA)

Checked at the specified sizes (body and button text at 13px, so 4.5:1; non-text focus rings 3:1):

| Pair | Ratio | Result |
|---|---|---|
| `#FFFFFF` on dark accent `#1C7A8C` | 4.99 | AA |
| `#FFFFFF` on accent-hover `#186E7E` | 5.88 | AA |
| `#FFFFFF` on light accent `#164656` | 10.27 | AA |
| `#E8EEF0` on `#0E1417` / `#161E22` | 15.8 / 14.4 | AA |
| `#8A9BA3` on `#161E22` | 5.87 | AA |
| `#F6E7B2` on `#3F3414` / `#2C250E` / `#343622` | ≥ 9.9 | AA |
| `#5FBE90` on `#12191C` | 7.83 | AA |
| `#E07070` on `#12191C` | 5.69 | AA |
| `#4DB8C9` on `#0E1417` / `#161E22` (ring) | 8.0 / 7.3 | Pass (3:1) |
| `#142026` on `#FFFFFF` / `#E8EEF0` / `#F8E7A0` | ≥ 13 | AA |
| `#5C6E76` on `#FFFFFF` / `#E8EEF0` | 5.32 / 4.54 | AA |
| `#3A2F0A` on `#F8E7A0` / `#E8D078` | ≥ 9 | AA |
| `#1B7A4A` on `#F7F9FA` | 5.06 | AA |
| `#B42323` on `#FFFFFF` | 6.55 | AA |
| `#1C7A8C` on `#FFFFFF` (light ring) | 4.99 | Pass |
| `#272822` on Monokai accent `#A6E22E` | 9.58 | AA |
| `#272822` on accent-hover `#92C728` | 7.38 | AA |
| `#272822` on accent-pressed `#7DAA22` | 5.41 | AA |
| `#FFFFFF` on `#A6E22E` (do not use) | 1.55 | Fail |
| `#F8F8F2` on `#272822` / `#2E2F28` / `#49483E` | 13.9 / 12.7 / 8.64 | AA |
| `#B2AC8F` on `#272822` / `#2E2F28` / `#3E3D32` | 6.50 / 5.92 / 4.79 | AA |
| `#75715E` on `#272822` (classic comment, do not use as muted) | 3.03 | Fail |
| `#E6DB74` on flagged `#4D4C32` / selected-flagged `#3F3E2C` / chip `#2E2D1C` | 6.16 / 7.62 / 9.78 | AA |
| `#A6E22E` on `#272822` / `#1F201B` (success text) | 9.58 / 10.6 | AA |
| `#FF6B9D` on `#272822` / `#2E2F28` / `#1F201B` / `#351E24` | 5.55 / 5.05 / 6.12 / 5.76 | AA |
| `#F92672` on `#272822` (classic pink, do not use as 13px text) | 3.93 | Fail |
| `#66D9EF` on `#272822` / `#2E2F28` / `#3E3D32` (ring) | 9.01 / 8.20 / 6.64 | Pass (3:1) |
| `#B2AC8F` on disabled `#3A3C2A` | 4.94 | AA |

Do not use `text-muted` on flagged backgrounds (dark 4.26:1, light 4.29:1 — both miss 4.5). On Monokai, also do not use classic comment `#75715E` as label text, or white / `#F8F8F2` on the green primary button.

---

## 8. Rendering the mockup

The mockup reads fonts and card images from an `assets/` folder that is not in the repository. Add your own images there with the file names the HTML uses, then from this folder:

```bash
google-chrome --headless=new --disable-gpu --hide-scrollbars --no-sandbox \
  --force-device-scale-factor=2 --window-size=1600,1000 \
  --screenshot=/tmp/scanner-dark-2x.png \
  "file://$PWD/scanner-mockup.html?theme=dark"
# ?theme=light and ?theme=monokai for the other variants; downscale 3200×2000 → 1600×1000 with LANCZOS
```

Do not commit card artwork or renders that contain it. The app keeps using its own cached Scryfall images at runtime.
