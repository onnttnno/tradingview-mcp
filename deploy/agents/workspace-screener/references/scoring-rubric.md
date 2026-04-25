# Scoring Rubric — Edge Cases and Adjustments

## Table of contents
1. Pre-revenue / Stage 1–2 companies
2. Cyclical businesses (semiconductors, energy, mining)
3. Conglomerates and holding companies
4. IP-pure / royalty businesses
5. Capital-intensive infrastructure
6. Turnaround situations
7. Adjusting the MOS calculation when data is incomplete
8. When to use scenario-based valuation

---

## 1. Pre-revenue / Stage 1–2 companies

### 1A — Operating Sales MOS
If the company has no meaningful revenue, MOS% cannot be computed from the formula.
Instead, score 1A on **cash runway adequacy**:
- >24 months cash at current burn rate, no imminent dilution → 6/10
- 12–24 months → 4/10
- <12 months → 1/10 (flag as survival risk regardless of other scores)

### 1B — OIV
Use scenario-based valuation. Do not run a DCF with near-zero revenue — the terminal
value will dominate beyond 90% of EV, which violates policy.

Instead:
- Define 3 scenarios (product approval/launch / partial success / failure)
- Assign probability weights (e.g. 20% / 50% / 30%)
- Compute expected IV = Σ(weight × scenario IV)
- Use that as the base case IV

Triangulation: EPV is unavailable. Use reverse DCF (implied revenue needed at current
price) and NAV (IP value + net cash). Two-point triangulation still applies ≤20% rule.

### Son lens
Pre-revenue companies that pass the Son lens (bottleneck test) can score highly on
2A and 2B. Score 2C and 2D conservatively — platform expansion without revenue
is hypothesis, not evidence.

### Lynch lens
Stage 1–2 → most Lynch score comes from 3C (milestones). Be rigorous on the failure
condition. Without a hard failure date, the Lynch score is capped at 15/40.

---

## 2. Cyclical businesses

### 1A — Operating Sales MOS
Cyclicals often look fragile at trough revenue and resilient at peak. Always use
**normalised revenue** (mid-cycle estimate), not the most recent quarter.
Normalised revenue = average of the last full cycle (peak + trough) / 2.

### 1B — OIV
Use Hybrid DCF + cycle normalisation:
- Normalise EBIT through the cycle before applying WACC
- Model 3 cases anchored to cycle position (late-cycle peak / mid-cycle base / trough)
- Apply a cycle premium to WACC of 0.5–1% to account for timing risk

Reverse DCF for cyclicals: ask what growth rate is implied *at normalised EBIT*,
not current EBIT. This prevents the common error of computing DCF on peak earnings.

### Competitor table
For cyclicals, add a "cycle position" column — peers at different cycle positions
will show distorted P/E multiples that are not comparable without normalisation.

---

## 3. Conglomerates and holding companies

### Segment WACC
Every distinct business segment needs its own WACC. Do not use one rate for the
holding company — it will be wrong for every segment simultaneously.

### 1B — Sum-of-parts valuation
For conglomerates, SOP is the primary model (not DCF of the consolidated entity).
Holding company discount: apply 10–20% discount to SOP IV to reflect governance
friction, management overhead, and conglomerate complexity. Document the discount chosen.

### Moat assessment
Assess each segment's moat walls separately. The holding company itself may score
low on brand, cost, and culture while owning a segment with switching costs of 8/10.
The total moat score should weight by segment revenue contribution, not be averaged
across unrelated businesses.

---

## 4. IP-pure / royalty businesses

### 1A — Operating Sales MOS
IP/royalty businesses have near-100% gross margins and very low fixed costs.
MOS% will appear extremely high (often 70–90%). Do not over-score — the real risk
is **royalty renewal risk** and **litigation risk**, which do not show in MOS.
Cap 1A score at 8/10 regardless of MOS% for pure royalty businesses; add a note
on contract renewal concentration.

### 1B — OIV
Use NAV / royalty stream DCF:
- Project royalty run-rate × expected years remaining on key contracts
- Apply royalty-specific WACC (see comparables: InterDigital, ARM, Qualcomm licensing)
- No terminal growth in perpetuity — model contract renewal probability explicitly

### Moat walls
Switching costs: 0/10 for IP licensing (licensees can design around patents eventually)
Regulation: high if the patents are standards-essential (SEPs) — 7–9/10
Capital intensity: 0–1/10 (near-zero capex, so not a barrier)

---

## 5. Capital-intensive infrastructure

### 1C — Capex structure
For fabs, pipelines, grid infrastructure, or data centres, growth capex can exceed
10% of revenue for extended periods. This is not a red flag — it is structurally normal.
Instead, assess:
- Return on growth capex (incremental ROIC on new projects)
- Capex payback period (revenue uplift / project capex)
- Whether the capex creates a capital moat (time-to-replicate > 5 years = strong moat wall 6)

### 1B — OIV
NAV model or hybrid. For regulated infrastructure, use a regulatory asset base (RAB)
approach where the regulator sets allowed returns. Reverse DCF against allowed ROE,
not market pricing.

### Segment WACC
Infrastructure has the lowest betas (0.4–0.7 unlevered). Examples:
- Regulated electric utilities: β ≈ 0.35–0.50
- Toll roads / airports: β ≈ 0.55–0.75
- Data centres: β ≈ 0.80–1.00 (higher due to tech demand cyclicality)
Do not use a general industrials beta for regulated infrastructure — it will significantly
overstate the WACC and understate IV.

---

## 6. Turnaround situations

### Special handling
A business in turnaround has temporarily distorted financials. Apply these rules:

**1A:** Use 2-year-forward normalised revenue in the MOS calculation, not current trough.
Document the normalisation clearly.

**1C survival gate:** This is the most critical check for turnarounds. If current
cash runway < 18 months AND no refinancing is credibly available AND the business is
burning FCF → hard fail on survival gate → do not proceed regardless of thesis quality.

**Lynch lens — milestones:** For turnarounds, the first milestone is always the
financial inflection (EBITDA positive date). If management cannot state a credible
timeline for EBITDA positivity, the Lynch score cannot exceed 15/40.

**Moat walls — culture:** Newly installed management in a turnaround gets credit for
intent but not execution. Cap culture score at 4/10 until the first full year of results
under new leadership is available.

---

## 7. Adjusting the MOS calculation when data is incomplete

When segment-level revenue or cost data is not publicly available:

1. Use consolidated gross margin as a proxy and note the limitation
2. Find the closest comparable company (same business mix) and reference their margins
3. State the assumption explicitly in the analysis — never use an undisclosed proxy
   silently; if the assumption is wrong, the IV is wrong

When beta data is unavailable for a pure-play comparable:
- Use the Damodaran sector beta table (reference damodaran.com) for the relevant sector
- Note the source in the WACC derivation box
- Apply a ±0.15 sensitivity band to the beta and show the IV range that produces

---

## 8. When to use scenario-based valuation (vs DCF)

Use scenario-based valuation when:
- The company is pre-revenue or pre-profit (Stage 1–2)
- A binary event (regulatory approval, clinical trial result, contract award) dominates
  the value — DCF cannot model binary outcomes
- Revenue CAGR assumptions vary by more than 20 percentage points across scenarios
  (e.g. AI-RAN market adoption: 5% to 40% — DCF averages this, losing the option value)
- The company is in an emerging market where comparable companies do not yet exist

Scenario-based approach:
1. Define 3–5 discrete scenarios (not just optimistic/pessimistic — name the event)
2. Assign probability weights that sum to 100%
3. Compute IV in each scenario independently
4. Weighted IV = Σ(probability × scenario IV)
5. Use weighted IV as the base case for MOS calculation
6. Show all scenarios and their weights in the sensitivity section

The failure condition for scenario-based analyses: "If scenario [X] (probability Y%)
occurs, the weighted IV falls to $Z — which is [percentage] below current price.
This is the maximum loss if the negative scenario materialises."