# CopyDesk website

Product website for **copydesk.mehrzad.pk**, built with [Astro](https://astro.build) as plain static pages.

## Architecture

- **Static output.** Every page is rendered to HTML at build time (`npm run build` → `dist/`). No server, no database, no cookies, no analytics.
- **Data first.** Page content that may change lives in typed data files, so most edits never touch page markup:
  - `src/data/site.ts`: name, tagline, contact details (WhatsApp, email, Facebook: **placeholders, fill in before launch**), pilot facts.
  - `src/data/plans.ts`: plans, one-time fees, payment options (from the product plan, marked introductory).
  - `src/data/modules.ts`: desktop modules (v1.0, Phase 2, Phase 3), Android modes, headline numbers.
- **One layout.** `src/layouts/Base.astro` sets SEO tags, Open Graph image, JSON-LD and fonts (Inter latin + Noto Nastaliq Urdu, self-hosted via Fontsource).
- **Components:** `Header`, `Footer`, `Logo` (SVG of the app icon), `ModuleCard`, `Cta`.
- **Look:** colours copied from the desktop app (`desktop/app/ui/theme.py`): navy `#0F1B3D`, blue `#2447A8`, grey canvas `#F3F5F9`, green `#1E8A4C`.

## Page flow

| Page | Path | Purpose |
| --- | --- | --- |
| Home | `/` | What CopyDesk does, time saved, phone + PC, privacy, plans teaser, pilot call |
| Features | `/features/` | Every desktop module, counter, presets, Android capture and owner modes, later phases |
| Pricing | `/pricing/` | ID Desk / Counter / Pro, monthly codes, fees, trial, founding offer, payments |
| Pilot | `/pilot/` | Sign-up form: opens WhatsApp (or email) with the details filled in; stores nothing |
| Download | `/download/` | Windows and Android: "coming with version 1.0" |
| Privacy | `/privacy/` | Privacy policy (ID images stay on the shop PC, deleted after 24 hours) |
| Contact | `/contact/` | WhatsApp, email, location |

Home → Features or Pricing → Pilot is the main path; every page ends with the pilot call to action.

## Before launch

1. Set `whatsapp` and/or `email` in `src/data/site.ts`. Until one is set, the pilot form shows "sign-up opens soon" and its button stays off.
2. Optionally set `facebook`.
3. Review the privacy policy and prices.

## Commands

```bash
cd web
npm ci
npm run dev      # http://localhost:4321
npm run build    # output in web/dist
```

## Deploy (Cloudflare Pages)

Workers & Pages → Create → Pages → Connect to Git → `MehrzadTech/copydesk`.
Framework preset **Astro**, root directory `web`, build command `npm run build`, output `dist`,
environment variable `NODE_VERSION` = `22`. Then Custom domains → `copydesk.mehrzad.pk`.
`public/_headers` sets security and cache headers on Cloudflare Pages.
