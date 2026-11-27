# BDG GAME website features

**Target:** [bdgin9.com](https://bdgin9.com/#/)  
**Review date:** 2026-11-23  
**Scope:** Public guest experience visible in the browser and the locally available rendered-page capture. No account credentials, deposits, wagers, or authenticated pages were used.

## Confidence labels

- **Confirmed**: directly visible in the live guest UI or in a page resource reference.
- **Likely**: a reasonable interpretation of visible UI, but not verified by an authenticated or functional flow.
- **Unknown**: not exposed in the public session or not supported by inspectable evidence.

## Homepage — Confirmed

- Mobile-first game lobby with a header containing language selector (`EN`), welcome text, **Download APP**, and **Customer Service** controls.
- Announcement ticker and **Detail** button. The ticker displayed withdrawal-processing advice and, in another observed state, UPI recharge guidance.
- Wallet strip displayed a masked member label and rupee balance, plus refresh and message/bell icons in the captured guest rendering. These values were not verified against an account.
- Top-level lobby categories: **Lottery, Original, Slots, Sports, Popular, Casino, Rummy, Fishing**. **Original** and **Fishing** expose **Mini games** and **View All** in one observed state.
- Lottery catalog has tabs **All, Win Go, MotoRace, Trx Win, K3, 5D** and 16 visible game tiles (listed in `GAME_FUNCTIONALITY.md`).
- A **Winning information** feed displays masked member names and rupee amounts. A **Today's earnings chart** shows ranked masked names and large rupee totals. These are displayed claims, not independently verified transactions.
- Bottom navigation: **Home, Activity, Get ₹500, Promotion, Account**. **Add to Desktop** is also shown.

## Login and registration

- **Confirmed:** Public login route observed as `/#/login?redirect=/`. The page offers **Phone Number** and **Email / Account** modes, a country-code selector (India `+91` initially), phone/account and password inputs, **Remember password**, **Forgot password?**, and **Log in** / **Register** controls.
- **Confirmed:** The login page says to contact customer service if the password is forgotten.
- **Unknown:** Whether registration requires OTP, email verification, referral code, KYC, terms acceptance, or what fields appear after selecting a registration flow. No credentials or personal data were entered and no form was submitted.

## Dashboard, profile, wallet, transaction history, notifications, settings

- **Confirmed:** The guest lobby has a masked member label, visible balance-like amount, refresh icon, and message/bell icon. The **Account** entry led to a login flow in the observed session.
- **Unknown:** Authenticated dashboard, profile fields, wallet ledger, deposit/withdraw screens, transaction records, notification inbox, security preferences, language settings beyond the visible selector, and account settings. They require a login or were not reached in the guest session.
- The banner's UPI/withdrawal text is informational copy only; it does not establish which payment providers or settlement systems are used.

## Games and categories

- **Confirmed:** The lottery names and subtype list are visible before login. A detail page, game round, betting panel, result screen, and per-user history were not observed in this session.
- **Confirmed:** Top-level categories include Original, Slots, Sports, Popular, Casino, Rummy, Fishing. Category selection changes the lobby section in-place; hash URL remains `/#/` in observed cases.
- **Confirmed:** Popular tiles display percentage values labelled **RTP**. These figures are presentation text and were not validated against game mathematics.
- **Unknown:** Exact game catalog behind each non-lottery category, playable rules, game provider, launch behavior, availability by account/location, or real-time results.

## Promotions and rewards

- **Confirmed:** `/#/promotion` shows an **Agency / Agency promotion center** page. It says login is needed to view invitation code, subordinate data, and commission details.
- **Confirmed:** Public promotion copy describes six subordinate levels, invitation-code/link attribution, commissions following an invitee's registration and deposit, a daily commission calculation beginning at 01:00, commission credit to a wallet, variable commission percentages by agency/member level and game type, and a TOP20 commission ranking. This is the site's own description, not independent confirmation of actual settlement.
- **Confirmed:** Activity page exposed **Invite Wheel**, **Gifts** (redeem-code prompt), and **Attendance bonus** (consecutive sign-in reward) labels; content also advertised recharge, invitation, lottery, Aviator, rebate, and random-bonus promotions. A login gate says event rewards require login.
- **Unknown:** Eligibility rules, reward terms, actual redemption, bonus balances, and promotion APIs.

## Customer support

- **Confirmed:** A **Customer Service** button appears in the homepage header; login copy also refers users to support for password recovery.
- **Unknown:** Whether it opens live chat, a web form, external messaging, or a service provider. The support destination was not opened or contacted.

## Routes observed

| Route | Observation |
| --- | --- |
| `/#/` | Guest homepage and in-place category switching. |
| `/#/promotion` | Public agency promotion information, with a login gate for personal data. |
| `/#/login?redirect=/` | Login form with phone/account modes. |

Other routes are **Unknown**; routes were not guessed or probed.

## Limits

This is a guest-accessible UI review, not a full account audit. The guest page sometimes showed event-reward overlays and loading/empty states. No private routes were accessed, no account was created, and no gambling, payment, or customer-support action was performed.
