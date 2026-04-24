# Output Specification — Three-Pillar Framework HTML Report

## Table of contents
1. File structure and self-containment rules
2. CSS variable system (light/dark mode)
3. Layout architecture — tabs, panels, sub-tabs
4. Component library — every reusable element
5. Canvas patterns — donut, glidepath
6. Colour system — segment colours, signal colours, sensitivity cell colours
7. Score strip template
8. Pillar 1 component patterns
9. Pillar 2 component patterns
10. Pillar 3 component patterns
11. Full shell template (copy and fill)

---

## 1. File structure and self-containment rules

Every output is a single `.html` file. No CDN links. No separate CSS or JS files.
Structure inside the file:
```
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>[TICKER] · Three-Pillar Analysis · [DATE]</title>
  <style>/* All CSS here */</style>
</head>
<body>
  <!-- All HTML here -->
  <script>/* All JS here */</script>
</body>
</html>
```

---

## 2. CSS variable system

Always define these at `:root` with dark-mode overrides:

```css
:root {
  --color-background-primary: #ffffff;
  --color-background-secondary: #f5f4ef;
  --color-text-primary: #1a1a18;
  --color-text-secondary: #6b6a64;
  --color-border-tertiary: rgba(0,0,0,0.12);
  --color-border-secondary: rgba(0,0,0,0.22);
  --color-border-primary: rgba(0,0,0,0.35);
  --font-sans: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
  --font-mono: 'SF Mono', 'Fira Code', monospace;
  --br-md: 8px;
  --br-lg: 12px;
}
@media (prefers-color-scheme: dark) {
  :root {
    --color-background-primary: #1e1e1c;
    --color-background-secondary: #2a2a28;
    --color-text-primary: #e8e6dc;
    --color-text-secondary: #9c9a92;
    --color-border-tertiary: rgba(255,255,255,0.10);
    --color-border-secondary: rgba(255,255,255,0.18);
    --color-border-primary: rgba(255,255,255,0.28);
  }
}
```

Never hardcode hex colours for text or backgrounds in the main layout.
Only use hardcoded hex for semantic signal cards and score bars (they are
intentionally opinionated and should not invert in dark mode).

---

## 3. Layout architecture

### Outer wrapper
```html
<body style="font-family:var(--font-sans);color:var(--color-text-primary);
  font-size:13px;line-height:1.5;background:var(--color-background-primary);
  padding:1.5rem 1rem 4rem;max-width:900px;margin:0 auto">
```

### Ticker bar (always at top)
```html
<div style="display:flex;align-items:center;gap:10px;padding:.7rem 1rem;
  background:var(--color-background-secondary);border-radius:12px;
  margin-bottom:1rem;flex-wrap:wrap;border:0.5px solid var(--color-border-tertiary)">
  <span style="font-size:19px;font-weight:500">[TICKER]</span>
  <span style="font-size:14px;color:var(--color-text-secondary)">$[PRICE] · [COMPANY] · [EXCHANGE]</span>
  <span class="chip-green">[+X% 52-week]</span>
  <span class="chip-amber">[SIGNAL]</span>
  <span style="margin-left:auto;font-size:11px;color:var(--color-text-secondary)">[DATE]</span>
</div>
```

### Score strip (always visible — never hidden inside a tab)
See section 7.

### Pillar tabs (3 tabs — never more)
```html
<div style="display:flex;gap:5px;margin-bottom:1rem;flex-wrap:wrap" id="pillar-tabs">
  <div class="ptab p1 on" onclick="showPillar('pp1',this)">
    <div class="pt-name">Pillar 1 — Core</div>
    <div class="pt-pts">100 pts · 3 lenses</div>
  </div>
  <div class="ptab p2" onclick="showPillar('pp2',this)">...</div>
  <div class="ptab p3" onclick="showPillar('pp3',this)">...</div>
</div>
```

Pillar tab CSS:
```css
.ptab{flex:1;min-width:120px;padding:8px 10px;border-radius:10px;cursor:pointer;
  text-align:center;border:0.5px solid transparent;opacity:.5}
.ptab.on{opacity:1}
.p1{background:#04342C;border-color:#0F6E56}
.p2{background:#042C53;border-color:#185FA5}
.p3{background:#412402;border-color:#854F0B}
.p1 .pt-name{color:#9FE1CB;font-size:12px;font-weight:500}
.p2 .pt-name{color:#85B7EB;font-size:12px;font-weight:500}
.p3 .pt-name{color:#FAC775;font-size:12px;font-weight:500}
.pt-pts{font-size:10px;opacity:.8}
.p1 .pt-pts{color:#5DCAA5}
.p2 .pt-pts{color:#378ADD}
.p3 .pt-pts{color:#EF9F27}
```

### Panel / sub-tab pattern
```css
.panel{display:none}.panel.on{display:block}
.tab{padding:4px 10px;font-size:11px;border:0.5px solid var(--color-border-secondary);
  border-radius:20px;cursor:pointer;background:transparent;color:var(--color-text-secondary)}
.tab.on{background:var(--color-text-primary);color:var(--color-background-primary)}
.spanel{display:none}.spanel.on{display:block}
```

### JS navigation (copy verbatim)
```javascript
function showPillar(id,btn){
  document.querySelectorAll('.panel').forEach(p=>p.classList.remove('on'));
  document.querySelectorAll('.ptab').forEach(t=>t.classList.remove('on'));
  document.getElementById(id).classList.add('on');
  btn.classList.add('on');
}
function showSub(pillar,id,btn){
  const p=document.getElementById(pillar);
  p.querySelectorAll('.spanel').forEach(s=>s.classList.remove('on'));
  p.querySelectorAll('.tab').forEach(t=>t.classList.remove('on'));
  document.getElementById(id).classList.add('on');
  btn.classList.add('on');
}
```

---

## 4. Component library

### Card
```html
<div style="background:var(--color-background-primary);border:0.5px solid
  var(--color-border-tertiary);border-radius:12px;padding:.85rem 1rem;margin-bottom:.6rem">
  ...
</div>
```

### Section label (stl)
```html
<div style="font-size:10px;font-weight:500;color:var(--color-text-secondary);
  text-transform:uppercase;letter-spacing:.06em;margin-bottom:.45rem">LABEL</div>
```

### Metric cell (mc)
```html
<div style="background:var(--color-background-secondary);border-radius:8px;padding:.55rem .7rem">
  <div style="font-size:10px;color:var(--color-text-secondary);margin-bottom:2px">Label</div>
  <div style="font-size:13px;font-weight:500">Value</div>
  <div style="font-size:11px;color:var(--color-text-secondary);margin-top:1px">Sub</div>
</div>
```

### Grid layouts
```css
.g2{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:.5rem}
.g3{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr) minmax(0,1fr);gap:.5rem}
.g4{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:.45rem}
```

### Alert/callout boxes
```css
/* Use hardcoded hex — these must work in both light and dark */
.ag{background:#173404;color:#C0DD97;border-left:3px solid #639922;
    padding:.55rem .85rem;border-radius:8px;font-size:12px;line-height:1.55}
.aa{background:#412402;color:#FAC775;border-left:3px solid #EF9F27;...}
.ar{background:#501313;color:#F7C1C1;border-left:3px solid #E24B4A;...}
.ai{background:#042C53;color:#B5D4F4;border-left:3px solid #185FA5;...}
```

### Score bar
```html
<div style="height:5px;background:var(--color-border-tertiary);
  border-radius:3px;margin-top:4px;overflow:hidden">
  <div style="height:5px;border-radius:3px;width:[X]%;background:[COLOR]"></div>
</div>
```
Bar colour by score: >70% = #639922 (green) · 40–70% = #EF9F27 (amber) · <40% = #E24B4A (red)

### Chip / badge
```css
.chip{display:inline-block;padding:2px 8px;border-radius:20px;font-size:11px;font-weight:500}
.chip-green{background:#173404;color:#C0DD97}
.chip-amber{background:#412402;color:#FAC775}
.chip-red{background:#501313;color:#F7C1C1}
.chip-blue{background:#042C53;color:#85B7EB}
.chip-teal{background:#04342C;color:#9FE1CB}
```

### Row with dot
```html
<div style="display:flex;align-items:flex-start;gap:8px;padding:5px 0;
  border-bottom:0.5px solid var(--color-border-tertiary);font-size:12px;line-height:1.5">
  <div style="width:7px;height:7px;border-radius:50%;flex-shrink:0;margin-top:4px;
    background:#639922"></div>  <!-- green / amber #EF9F27 / red #E24B4A -->
  <span>Content here</span>
</div>
```

### Threshold row (for MOS bands, Δ scoring, etc.)
```html
<div style="display:flex;align-items:center;gap:8px;padding:4px 0;
  border-bottom:0.5px solid var(--color-border-tertiary);font-size:12px">
  <div style="width:8px;height:8px;border-radius:50%;background:#639922;flex-shrink:0"></div>
  <span style="width:70px;font-weight:500">&gt;40%</span>
  <span style="color:var(--color-text-secondary)">Very resilient</span>
</div>
```

---

## 5. Canvas patterns

### Revenue donut
```javascript
function drawDonut(canvasId, segments) {
  // segments = [{pct: 0.42, color: '#185FA5'}, ...]
  const dc = document.getElementById(canvasId);
  const ctx = dc.getContext('2d');
  const dpr = window.devicePixelRatio || 1;
  const size = 150; // logical px
  dc.width = size * dpr; dc.height = size * dpr;
  ctx.scale(dpr, dpr);
  const cx = size/2, cy = size/2, r = size*0.39, ir = size*0.22;
  let ang = -Math.PI / 2;
  segments.forEach(s => {
    const end = ang + s.pct * 2 * Math.PI;
    ctx.beginPath(); ctx.moveTo(cx, cy);
    ctx.arc(cx, cy, r, ang, end); ctx.closePath();
    ctx.fillStyle = s.color; ctx.fill();
    ang = end;
  });
  // Hole
  ctx.beginPath(); ctx.arc(cx, cy, ir, 0, 2 * Math.PI);
  ctx.fillStyle = '#ffffff'; // intentionally white — donut hole should be neutral
  ctx.fill();
  // Centre label
  ctx.textAlign = 'center'; ctx.fillStyle = '#6b6a64'; ctx.font = `bold ${size*0.09}px sans-serif`;
  ctx.fillText('$__B', cx, cy - 2);
  ctx.font = `${size*0.07}px sans-serif`;
  ctx.fillText('revenue', cx, cy + size*0.09);
}
```

Standard segment colours (always use these for visual consistency across analyses):
- Segment A (largest / main business): `#185FA5` (blue)
- Segment B (growth engine): `#1D9E75` (teal)
- Segment C (high-margin / software): `#854F0B` (amber)
- Segment D (IP / licensing): `#3C3489` (purple)
- Segment E (non-core / portfolio): `#5F5E5A` (gray)

### 10-year OIV glidepath
```javascript
function drawGlidepath(canvasId, worst, base, best, currentPrice) {
  // worst/base/best = arrays of 11 values (Y0–Y10)
  // currentPrice = number (e.g. 9.55)
  const c = document.getElementById(canvasId);
  const ctx = c.getContext('2d');
  const dpr = window.devicePixelRatio || 1;
  const W = c.offsetWidth || 800, H = 170;
  c.width = W * dpr; c.height = H * dpr; ctx.scale(dpr, dpr);
  const pad = {l:34, r:14, t:14, b:26};
  const pw = W - pad.l - pad.r, ph = H - pad.t - pad.b;
  const allVals = [...worst, ...base, ...best, currentPrice];
  const minV = Math.min(...allVals) - 1;
  const maxV = Math.max(...allVals) + 1;
  function xp(i) { return pad.l + (i/10) * pw; }
  function yp(v) { return pad.t + (1 - (v - minV) / (maxV - minV)) * ph; }
  // Grid lines
  const gridVals = [];
  for (let v = Math.ceil(minV); v <= Math.floor(maxV); v += 2) gridVals.push(v);
  gridVals.forEach(v => {
    ctx.beginPath(); ctx.strokeStyle = 'rgba(128,128,128,.09)'; ctx.lineWidth = 0.5;
    ctx.moveTo(pad.l, yp(v)); ctx.lineTo(pad.l + pw, yp(v)); ctx.stroke();
    ctx.fillStyle = 'rgba(128,128,128,.4)'; ctx.font = '9px sans-serif'; ctx.textAlign = 'right';
    ctx.fillText('$' + v, pad.l - 3, yp(v) + 3);
  });
  [0,2,4,6,8,10].forEach(i => {
    ctx.fillStyle = 'rgba(128,128,128,.4)'; ctx.font = '9px sans-serif'; ctx.textAlign = 'center';
    ctx.fillText('Y' + i, xp(i), H - 8);
  });
  // Current price dashed line
  ctx.beginPath(); ctx.strokeStyle = '#378ADD'; ctx.lineWidth = 0.8; ctx.setLineDash([3,3]);
  ctx.moveTo(pad.l, yp(currentPrice)); ctx.lineTo(pad.l + pw, yp(currentPrice));
  ctx.stroke(); ctx.setLineDash([]);
  // Case lines
  [[worst,'#E24B4A'], [base,'#EF9F27'], [best,'#639922']].forEach(([data, color]) => {
    ctx.beginPath(); ctx.strokeStyle = color; ctx.lineWidth = 2;
    data.forEach((v, i) => i === 0 ? ctx.moveTo(xp(i), yp(v)) : ctx.lineTo(xp(i), yp(v)));
    ctx.stroke();
    [5, 10].forEach(i => {
      ctx.beginPath(); ctx.arc(xp(i), yp(data[i]), 3, 0, Math.PI * 2);
      ctx.fillStyle = color; ctx.fill();
    });
  });
}
```

---

## 6. Colour system

### Sensitivity table cells
```css
.sc-vg{background:#173404;color:#C0DD97}  /* well above price */
.sc-g {background:#27500A;color:#C0DD97}  /* above price */
.sc-a {background:#412402;color:#FAC775}  /* near price ±5% */
.sc-r {background:#501313;color:#F7C1C1}  /* below price */
.sc-vr{background:#791F1F;color:#F09595}  /* well below price */
```

### Competitor table badges
```css
.badg-a{background:#173404;color:#97C459;padding:1px 5px;border-radius:5px;font-size:10px}
.badg-d{background:#501313;color:#F09595;padding:1px 5px;border-radius:5px;font-size:10px}
.badg-n{background:#042C53;color:#85B7EB;padding:1px 5px;border-radius:5px;font-size:10px}
```

### Decision signal cards (full dark-background — always hardcoded, never CSS vars)
```css
.sig-g{background:#173404;border:0.5px solid #3B6D11;border-radius:12px;padding:.7rem 1rem;margin-bottom:.45rem}
.sig-g .sig-dot{background:#4ADE80}
.sig-g .sig-lbl{color:#C0DD97;font-size:13px;font-weight:500}
.sig-g .sig-body{color:#9FE1CB;font-size:12px;line-height:1.5}

.sig-y{background:#1a1500;border:0.5px solid #854F0B;...}
.sig-y .sig-dot{background:#FACC15}
.sig-y .sig-lbl{color:#FAC775}
.sig-y .sig-body{color:#EF9F27}

.sig-o{background:#2a1200;border:0.5px solid #993C1D;...}
.sig-o .sig-dot{background:#FB923C}
.sig-o .sig-lbl{color:#F0997B}
.sig-o .sig-body{color:#F5C4B3}

.sig-r{background:#501313;border:0.5px solid #A32D2D;...}
.sig-r .sig-dot{background:#F87171}
.sig-r .sig-lbl{color:#F7C1C1}
.sig-r .sig-body{color:#F09595}
```

Signal card HTML structure:
```html
<div class="sig-[g/y/o/r] [cur-sig if active]">
  <div style="display:flex;align-items:center;gap:9px;margin-bottom:.3rem">
    <div class="sig-dot" style="width:13px;height:13px;border-radius:50%;flex-shrink:0"></div>
    <span class="sig-lbl">Green — Hold / Add on pullback</span>
  </div>
  <div class="sig-body">Signal description here.</div>
</div>
```

Active/current signal: add `border-width:2px` to the active card class.

---

## 7. Score strip template (always visible, before pillar tabs)

```html
<div style="display:flex;gap:.4rem;flex-wrap:wrap;margin-bottom:.85rem">
  <!-- repeat for each component -->
  <div style="flex:1;min-width:70px;background:var(--color-background-secondary);
    border-radius:8px;padding:.5rem .6rem;text-align:center;
    border:0.5px solid var(--color-border-tertiary)">
    <div style="font-size:10px;color:var(--color-text-secondary);margin-bottom:1px">1A · Op. MOS</div>
    <div style="font-size:14px;font-weight:500">[SCORE]</div>
    <div style="font-size:10px;color:var(--color-text-secondary)">/ 10</div>
  </div>
  <!-- 1B OIV /10 · 1C Financial /10 · Son /30 · Lynch /40 · Moat /70 · Val.MOS /30 -->
  <!-- Total pill: border-color:var(--color-border-primary) -->
  <div style="flex:1;min-width:70px;background:var(--color-background-secondary);
    border-radius:8px;padding:.5rem .6rem;text-align:center;
    border:0.5px solid var(--color-border-primary)">
    <div style="font-size:10px;color:var(--color-text-secondary);margin-bottom:1px">Total</div>
    <div style="font-size:14px;font-weight:500">[TOTAL]</div>
    <div style="font-size:10px;color:var(--color-text-secondary)">/ 200</div>
  </div>
</div>
```

---

## 8. Pillar 1 — sub-tab structure

Sub-tabs for Pillar 1:
1. `1A · Op. Sales MOS` — formula card, 3-threshold bands, sensitivity note
2. `1B · OIV discipline` — all 5 steps: segment→model, α, 3-case g, triangulate, IV°/Δ
3. `1C · Financial reality` — 4 dimensions with survival gate callout
4. `Son lens` — 2A/2B/2C/2D with bottleneck test box
5. `Lynch lens` — 3A/3B/3C with stage map and milestone cards
6. `Execution flow` — 5-step coloured flow cards

### WACC segment cards (for 1B / Pillar 2 WACC tab)
Each segment gets its own coloured card:
```css
/* Growth segment */
.ws-growth{background:#04342C;border:0.5px solid #0F6E56;border-radius:10px;padding:.7rem 1rem;margin-bottom:.5rem}
/* Mature segment */
.ws-mature{background:#042C53;border:0.5px solid #185FA5;...}
/* IP licensing */
.ws-ip{background:#26215C;border:0.5px solid #534AB7;...}
/* Non-core */
.ws-noncore{background:#412402;border:0.5px solid #854F0B;...}
```

---

## 9. Pillar 2 — sub-tab structure

Sub-tabs:
1. `7 moat walls` — each wall: name, score /10, coloured bar, description, upgrade condition
2. `Valuation MOS` — formula, 5-value IV box row, 3 MOS position sizing blocks
3. `Segment WACC` — blended WACC summary + one coloured card per segment
4. `Sensitivity table` — one table per key segment, colour-coded cells
5. `Competitor map` — segment selector buttons + table per segment

### Moat wall template
```html
<div style="background:var(--color-background-secondary);border-radius:8px;
  padding:.55rem .75rem;margin-bottom:.4rem">
  <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:3px">
    <span style="font-size:13px;font-weight:500">Switching costs</span>
    <span style="font-size:12px;font-weight:500;color:#639922">8 / 10
      <span style="display:inline-block;width:65px;vertical-align:middle">
        <div style="height:5px;background:var(--color-border-tertiary);border-radius:3px;overflow:hidden">
          <div style="height:5px;border-radius:3px;width:80%;background:#639922"></div>
        </div>
      </span>
    </span>
  </div>
  <div style="font-size:11px;color:var(--color-text-secondary)">Description of wall + evidence.</div>
  <span style="font-size:11px;padding:3px 8px;border-radius:6px;display:inline-block;margin-top:3px;
    background:#042C53;color:#85B7EB">Maintain: watch Open RAN adoption quarterly</span>
</div>
```

### Competitor table template
```html
<div style="overflow-x:auto">
<table style="width:100%;border-collapse:collapse;font-size:11px">
  <tr>
    <th style="background:var(--color-background-secondary);padding:5px 7px;
      font-weight:500;text-align:left;border:0.5px solid var(--color-border-tertiary)">Company</th>
    <th ...>Type</th>
    <th ...>Market share</th>
    <th ...>Gross margin</th>
    <th ...>Fwd P/E</th>
    <th ...>Their edge</th>
    <th ...>Nokia's advantage</th>
  </tr>
  <!-- Your company row: background:var(--color-background-secondary), font-weight:500 -->
  <!-- Use .badg-a / .badg-d / .badg-n for advantage/disadvantage/neutral badges -->
</table>
</div>
```

### Sensitivity table template
```html
<table style="width:100%;border-collapse:collapse;font-size:11px">
  <tr>
    <th style="background:var(--color-background-secondary);...">WACC \ g</th>
    <th ...>g = [worst]%</th>
    <th ...>g = [base]%</th>
    <th ...>g = [best]%</th>
    <th ...>g = [stretch]%</th>
  </tr>
  <tr>
    <td style="font-weight:500;background:var(--color-background-secondary)">WACC − 1%</td>
    <td class="sc-g">$__</td>
    <td class="sc-vg">$__</td>
    <td class="sc-vg">$__</td>
    <td class="sc-vg">$__</td>
  </tr>
  <!-- base WACC row, +1%, +2% rows follow -->
</table>
```

---

## 10. Pillar 3 — sub-tab structure

Sub-tabs:
1. `Monitoring system` — thesis / moat / financial risk rows with coloured dots
2. `Decision signals` — 4 full signal cards (green/yellow/orange/red)
3. `Milestone timeline` — vertical timeline with dot states
4. `Revenue mix + glidepath` — donut canvas + glidepath canvas + legend

### Milestone timeline template
```html
<div style="position:relative;padding-left:26px">
  <!-- Vertical line -->
  <div style="position:absolute;left:8px;top:6px;bottom:6px;width:1.5px;
    background:var(--color-border-secondary)"></div>

  <!-- Item -->
  <div style="position:relative;margin-bottom:.75rem">
    <!-- Dot: done=green, active=amber+glow, breakthrough=blue+glow, future=outline -->
    <div style="position:absolute;left:-20px;top:3px;width:9px;height:9px;
      border-radius:50%;border:2px solid #639922;background:#639922"></div>
    <div style="font-size:10px;color:var(--color-text-secondary);margin-bottom:1px">2025 · Done</div>
    <div style="font-size:13px;font-weight:500;margin-bottom:2px">Milestone title</div>
    <div style="font-size:11px;color:var(--color-text-secondary);line-height:1.45">Sub-detail</div>
  </div>

  <!-- Active dot -->
  <div style="...background:#EF9F27;border-color:#EF9F27;
    box-shadow:0 0 0 3px rgba(239,159,39,.2)"></div>

  <!-- Breakthrough dot -->
  <div style="...background:#185FA5;border-color:#185FA5;
    box-shadow:0 0 0 3px rgba(24,95,165,.2)"></div>

  <!-- Future dot -->
  <div style="...background:var(--color-background-primary);
    border-color:var(--color-border-secondary)"></div>
</div>
```

---

## 11. IV box row template

```html
<div style="display:flex;gap:.4rem;flex-wrap:wrap;margin-bottom:.6rem">
  <div style="flex:1;min-width:70px;padding:.55rem .65rem;border-radius:8px;
    text-align:center;background:#501313;color:#F7C1C1">
    <div style="font-size:10px;margin-bottom:1px">Worst case</div>
    <div style="font-size:16px;font-weight:500">$6.50</div>
    <div style="font-size:10px;margin-top:1px">AI fails · g=1.5%</div>
  </div>
  <!-- Base: background:#412402;color:#FAC775 -->
  <!-- Best: background:#173404;color:#C0DD97 -->
  <!-- Price: background:#042C53;color:#85B7EB -->
  <!-- IV°: background:#26215C;color:#AFA9EC -->
</div>
```

---

## Position sizing blocks

```html
<div style="padding:.65rem 1rem;border-radius:10px;border:0.5px solid #3B6D11;
  margin-bottom:.4rem;background:#173404">
  <div style="font-size:10px;font-weight:500;text-transform:uppercase;
    letter-spacing:.04em;margin-bottom:2px;color:#C0DD97">MOS &gt; 30%</div>
  <div style="font-size:20px;font-weight:500;color:#C0DD97">Full position</div>
  <div style="font-size:11px;margin-top:1px;color:#9FE1CB">Explanation here.</div>
</div>
<!-- MOS 15-30%: border #854F0B / bg #412402 / text #FAC775 / sub #EF9F27 -->
<!-- MOS < 15%: border #A32D2D / bg #501313 / text #F7C1C1 / sub #F09595 -->
```