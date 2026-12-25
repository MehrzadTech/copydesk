// Prices from the CopyDesk product plan (24 Dec 2026). The plan marks all of
// them as estimates to test with pilot shops, so the site says "introductory".
export interface Plan {
  id: 'id-desk' | 'counter' | 'pro';
  name: string;
  yearly: number;
  monthly: number;
  summary: string;
  includes: string[];
  recommended?: boolean;
}

export const plans: Plan[] = [
  {
    id: 'id-desk',
    name: 'ID Desk',
    yearly: 6000,
    monthly: 600,
    summary: 'The ID-and-photo desk for shops that want speed on the busiest jobs.',
    includes: [
      'ID copy maker with phone capture',
      'PVC card copy (non-official cards)',
      'Passport photo desk',
      'Portal presets (pixel, KB and format)',
      'Scan to clean PDF',
      'Android app in capture mode, up to 2 phones',
    ],
  },
  {
    id: 'counter',
    name: 'Counter',
    yearly: 9000,
    monthly: 900,
    summary: 'Everything in ID Desk plus the counter, the ledger and the owner’s phone.',
    includes: [
      'Everything in ID Desk',
      'Print inbox for WhatsApp, USB and email files',
      'Token queue, price calculator and daily cash close',
      'Udhaar ledger for schools, offices and regulars',
      'Forms starter set (Urdu, Sindhi, English)',
      'Android owner mode: today’s jobs, cash and udhaar',
    ],
    recommended: true,
  },
  {
    id: 'pro',
    name: 'Pro',
    yearly: 15000,
    monthly: 1500,
    summary: 'For busy shops that also type, design and do batch work.',
    includes: [
      'Everything in Counter',
      'Full forms library: applications, affidavit text, CVs',
      'Every Phase 2 and Phase 3 module as it ships',
      'School paper maker, bulk ID cards, card templates',
    ],
  },
];

export const fees = [
  { item: 'Installation over AnyDesk, with 20-minute training', price: 'Rs 1,000' },
  { item: 'Installation in person, Karachi', price: 'Rs 2,000' },
  {
    item: 'Installation in person, outside Karachi',
    price: 'Rs 2,000 + travel at cost, or free when 3 or more shops in one town book the same day',
  },
  { item: 'Extra PC in the same shop', price: '50% of the plan’s licence' },
  { item: 'Free trial', price: '14 days of the full Counter plan, installed over AnyDesk' },
  { item: 'Founding-shop offer', price: 'First 100 shops: no installation fee and the yearly price fixed for 2 years' },
];

export const payments = [
  'Cash at in-person installation',
  'JazzCash and Easypaisa transfer to the Mehrzad Technologies merchant account',
  'Raast QR',
  'Bank transfer (IBFT) for schools, offices and resellers',
];

export const rs = (n: number) => `Rs ${n.toLocaleString('en-PK')}`;
