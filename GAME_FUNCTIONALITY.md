# BDG GAME: publicly observable game functionality

**Target:** [bdgin9.com](https://bdgin9.com/#/)  
**Reviewed:** 2026-11-23  
**Scope:** Public lobby and game screens available without entering an account, placing a bet, or initiating a payment. Screens were inspected in guest mode. No result manipulation was attempted.

## Confidence and evidence limits

- **Confirmed** means visible in the live guest UI or the game's own displayed help text.
- Rules below are descriptions published by the site; they do not prove fairness, actual odds, backend implementation, or that displayed outcomes are independently auditable.
- **Unknown** means the game or information was not exposed to a guest, was image-only/ambiguous, or would require an account/action to inspect.
- The site has rotating/lazy-loaded game tiles. This catalog covers names legible in the observed public catalog, not necessarily every title available to every account, provider, or region.

## Summary of public game families

| Family | Guest-visible titles / catalog | Rules and interface status |
| --- | --- | --- |
| Win Go | 30s, 1Min, 3Min, 5Min | **Confirmed:** color/number/size controls and help text inspected for 30s and 1Min. Other duration rules were not separately opened. |
| 5D | 1Min, 3Min, 5Min, 10Min | **Confirmed:** 1Min rules and result history inspected; other interval names visible as selectors. |
| K3 | 1Min, 3Min, 5Min, 10Min | **Confirmed:** 1Min rules, selection markets, and result history inspected; other interval names visible as selectors. |
| TRX Win Go | 1Min, 3Min, 5Min, 10Min | **Confirmed:** 1Min screen has color/size controls and public-chain/block-history fields. Rules for the game outcome were not exposed by its help panel. |
| MotoRace | 1Min | **Confirmed:** rank-based number/parity/size interface. Results did not finish loading in the inspected guest screen. |
| Original > Mini games | 15 legible tile titles plus one indistinct card-game tile | Titles and art are visible; mechanics and launch results are **Unknown**. |
| Fishing | 15 legible tile titles | Names/art visible; gameplay and rounds are **Unknown**. |
| Sports, Slots, Casino, Rummy, Popular | Category tiles, vendor/brand art, or RTP labels | See the catalog below. Many individual titles are image-only and not legible in accessible page text. |

## 1. Win Go

### Observed interface and round lifecycle

The game route follows the form `/#/saasLottery/WinGo?gameCode=...&lottery=WinGo`. Its screen shows duration tabs, current period identifier, **Time remaining** countdown, **How to play**, color controls (**Green, Violet, Red, Random**), multipliers (**X1, X5, X10, X20, X50, X100**), **Big / Small**, and tabs **Game history, Chart, My history**. The live current-issue countdown is visible before any bet. This supports a timed round interface; no bet was submitted.

### Site-published rules observed

- **WinGo 30sec:** help text says one issue per 30 seconds, a 25-second order window, 5 seconds waiting for the draw, all-day operation, and 2,880 issues. It describes a 2% service fee in its worked example (100 stake becomes 98 contract amount). Green wins for 1, 3, 7, or 9 at 2x and for 5 at 1.5x; Red wins for 2, 4, 6, or 8 at 2x and for 0 at 1.5x; Violet wins on 0 or 5 at 4.5x; a selected exact number wins at 9x; Big is 5–9 and Small 0–4, both described at 2x.
- **WinGo 1Min:** help text says one issue per minute, 55 seconds to order, 5 seconds waiting for the draw, all-day operation, and 1,440 issues. It gives the same color, number, and size descriptions and the same 2% fee example.
- **Win Go 3Min and 5Min:** names were visible in the catalog. Their own help text and cadence were not separately verified; do not assume the 30s/1Min timing applies.

### Results and history

- **Confirmed:** Game history columns are **Period, Number, Big Small, Color**. Rows showed periods, digits, size labels, and color markers. The pager displayed `1/50` in the observed game screen.
- **Confirmed:** Chart view says **Statistic (last 100 Periods)** and includes **Winning Numbers**, digit rows, **Missing**, **Avg missing**, **Frequency**, and **Max consecutive**.
- **Confirmed:** My history is a separate tab. It showed **No data** in the guest session; this does not establish what an authenticated user's history contains.
- **Unknown:** Whether result values originate from the backend, an external source, or another mechanism. No request/response or verifiable seed was inspected.

## 2. 5D

### Observed interface and rules

The 5D 1Min route is `/#/saasLottery/D5?gameCode=D5_1M&lottery=D5`. The page showed duration tabs 1, 3, 5, and 10 minutes, a **Lottery results** strip with digits labelled A–E and their sum, period identifier, countdown, digit/market choices, and **Game history / Chart / My history** tabs.

The site's **5D 1min** help text states that a five-digit number from `00000` to `99999` is drawn each period. It maps the five digits to A, B, C, D, and E and calculates `SUM = A+B+C+D+E`. It says users may select A–E and SUM markets, with digit choices 0–9, low/high, and odd/even; for SUM it specifies low 0–22, high 23–45, odd/even values in that range. The screen showed 2x labels for Big/Small/Odd/Even and 9x labels for exact digits; values displayed by the interface should not be interpreted as verified payouts.

### Results and history

- **Confirmed:** History rows showed period, five result digits, and sum-result categories (including S/B and O/E markers). The pager showed `1/50`.
- **Unknown:** The source or implementation of the draw beyond the help text's description of a random five-digit draw. The backend generator, its certification, and auditability were not observable.
- The 3/5/10-minute variants were named in the UI but their rules/help text were not separately inspected.

## 3. K3

### Observed interface and rules

The K3 1Min route is `/#/saasLottery/K3?gameCode=K3_1M&lottery=K3`. Duration tabs show 1, 3, 5, and 10 minutes. The screen shows period and countdown, **Total**, and selection-market labels including **2 same**, **3 same**, **Different**, **Small/Big**, and **Even/Odd**.

The site's help text describes a three-number result using values 1–6 (examples such as 111 through 666), with no zero in the array and no particular order. It lists Sum Value; three-same all/single; two-same multiple/single; three numbers different; two numbers different; and three consecutive numbers all. The help panel describes matching combinations as winning conditions. The screen displays total odds by sum (3 through 18), plus Big/Small and Even/Odd options with 2x labels. These are the site's displayed rules/labels, not an independently verified payout table.

### Results and history

- **Confirmed:** History table has **Period, Sum, Results**. Rows displayed a sum and Big/Small and Even/Odd categories. The pager showed `1/50`.
- **Unknown:** The backend's randomization/result-generation process and any audit method. Help text describes the game outcome but does not establish an RNG implementation.
- The 3/5/10-minute versions were visible but not individually opened.

## 4. TRX Win Go

### Observed interface

The TRX Win Go 1Min route is `/#/saasLottery/TrxWinGo?gameCode=TrxWinGo_1M&lottery=TrxWinGo`. Its screen has 1/3/5/10-minute tabs; period and draw-time countdown; **Public Chain Query**; **Green, Violet, Red, Random**, `x1/x5/x10/x20/x50/x100`, **Big/Small**, and history/chart/my-history tabs.

### Results, rules, and chain fields

- **Confirmed:** The public game-history table labels columns **Period, Block height, Block time, Hash value, Result**. Sample values displayed a block height and time, a partially masked hash, a digit, and B/S marker.
- **Confirmed:** The help panel opened a general explanation of hash values. It did not explain how the game result is derived from a block/hash, identify a blockchain/network endpoint, or provide a verifiable result calculation.
- **Unknown:** Exact selection rules and any mapping from block data to result. “TRX” and “Public Chain Query” are UI labels, not proof of TRON integration or provable fairness. The 3/5/10-minute tabs were not individually inspected.
- **Unknown:** Backend communication. No API request, chain query response, or provider callback was captured.

## 5. MotoRace

The catalog exposes **MotoRace 1Min** and the game route `/#/saasLottery/MotoRace?gameCode=MotoRace_1M&lottery=MotoRace`. The screen title is **Moto Racing**, with a race image, **Time remaining**, and a **Betting Area**.

- **Confirmed interface:** Tabs for **1st Number, 2nd Number, 3rd Number**; a selected-number odds label (observed as 9.8x); per-rank **Odd/Even** choices (2x labels); per-rank **Big/Small** choices (Big defined by the screen as 6 and over, Small under 6; 2x labels); and **My history**.
- **Unknown rules:** The observed page does not explain all number ranges, how winners are selected, or settlement details.
- **Round start:** A countdown area is present, but the game area remained in a **LOADING** state during observation. Round timing and race animation/result flow could not be confirmed.
- **Results/history:** No public round result or general game-history table appeared during the guest inspection. **My history** resolved to **No data**.
- **Generation/backend:** **Unknown.** No result generator, API, socket, or external provider was observed.

## 6. Other public catalog games

These names were read from visible tile artwork. For each, the guest catalog did not expose rules, detailed game screens, round start conditions, result presentation, game history, result generation, or backend communication. Those properties are therefore **Unknown**. Opening a tile was not necessary to identify these and no game was played.

### Original → Mini games

| Legible tile title | Rules / interface / round / results / history / generation / backend |
| --- | --- |
| Chicken Road 2 | **Unknown** |
| Aviator | **Unknown** |
| Chicken Road | **Unknown** |
| PUBG 1MIN | **Unknown** |
| Dragon Tiger | **Unknown** |
| Vortex | **Unknown** |
| UpDown | **Unknown** |
| Mines | **Unknown** |
| Keno 80 | **Unknown** |
| Javelin | **Unknown** |
| Mines Pro | **Unknown** |
| Cricket | **Unknown** |
| Clash of Hands | **Unknown** |
| Coin Wave | **Unknown** |
| Unlabelled card-game artwork | **Title and gameplay unknown** |

### Fishing

| Legible tile title | Rules / interface / round / results / history / generation / backend |
| --- | --- |
| Jackpot Fishing | **Unknown** |
| Dragon Fishing | **Unknown** |
| Dragon Fishing 2 | **Unknown** |
| Cai Shen Fishing | **Unknown** |
| Shade Dragons Fishing | **Unknown** |
| Fishing Yilufa | **Unknown** |
| Dragon Master | **Unknown** |
| Fishing Disco | **Unknown** |
| Royal Fishing | **Unknown** |
| All-Star Fishing | **Unknown** |
| Bombing Fishing | **Unknown** |
| Dinosaur Tycoon | **Unknown** |
| Dragon Fortune | **Unknown** |
| Boom Legend | **Unknown** |
| Mega Fishing | **Unknown** |

### Other categories and provider/catalog labels

| Category | Publicly visible labels | What remains unknown |
| --- | --- | --- |
| Slots | Slot-themed catalog with vendor artwork; **JILI GAME** and **JDB GAME** branding visible | Individual slot names where artwork was not legible, rules, game screens, history, backend. |
| Sports | Five tiles appeared with the generic label **Sports** and sports-themed artwork | Provider/product names, sports/events/markets, rules, results, history, API. |
| Casino | Three tiles labelled **Casino**; **Evo** and **Choice** branding legible on artwork | Actual game titles/rules/provider relationship, outcomes and game history. |
| Rummy | Three **PVC** tiles; artwork includes **V8 Poker** and **365** | Third tile title and all gameplay/round/history details. “PVC” was preserved as the site's label; its meaning is unknown. |
| Popular | Popular-game artwork with percentages labelled **RTP** | Complete legible title inventory, RTP calculation/source, gameplay and actual return. |

## 7. History and result screens across games

- **Confirmed:** Win Go, 5D, and K3 provide visible general **Game history** and **Chart** views as well as a separate **My history** tab. Their guest-visible general history showed recent periods/results. The help and UI describe page navigation (`1/50`) and chart statistics for Win Go.
- **Confirmed:** TRX Win Go's history adds block height, block time, and hash-value fields (sample hashes were masked in the public UI).
- **Unknown:** Whether rows are fetched from an API, the historical retention period, whether 50 pages are always available, or whether guest and signed-in views differ.
- **Confirmed for current guest session only:** Personal-history views displayed no data. No wager was placed to test record creation.

## 8. Backend communication and result generation

No REST/GraphQL request, WebSocket/SSE stream, provider launch callback, or backend payload was available in the game screens. Therefore:

- Game-specific endpoint and message contracts: **Unknown**.
- Whether round timers/results are pushed, polled, bundled, or supplied by an external game host: **Unknown**.
- 5D help copy says its five-digit draw is random; the actual generator and validation method are **Unknown**.
- K3 help describes the three-number outcome and ranges; the actual generator is **Unknown**.
- TRX Win Go exposes chain-related UI fields, but any cryptographic derivation is **Unknown**.
- Win Go and MotoRace generation/settlement: **Unknown**.
- No evidence from the separate FastAPI project in this workspace has been attributed to bdgin9.com.

## 9. Observable round flow (lottery screens)

```mermaid
flowchart LR
  L[Choose a public lottery tile] --> G[Game screen loads]
  G --> P[Current period and countdown visible]
  P --> C[Choose a market / option]
  C --> W[Place wager]
  W -. not performed .-> R[Round result]
  R -. observed on public history for Win Go / 5D / K3 .-> H[Game history and chart]
  G --> M[My history tab]
  M -->|guest showed no data| U[Personal history unavailable in this session]
```

The wager and result-transition edges are intentionally marked as unobserved. The diagram captures the UI affordances and public result tables, not a tested transaction or server flow.
