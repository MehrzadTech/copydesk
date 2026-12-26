// The Basic package (26 Dec 2026). The same prices live on the CopyDesk cloud (PACKAGES on the
// copydesk-api Worker, backend/wrangler.toml), which the My account page reads live.
export interface Plan {
  id: 'basic';
  name: string;
  monthly: number;
  quarterly: number;
  yearly: number;
  summary: string;
  includes: string[];
  recommended?: boolean;
}

export const plans: Plan[] = [
  {
    id: 'basic',
    name: 'Basic',
    monthly: 3000,
    quarterly: 8500,
    yearly: 30000,
    summary: 'The full CopyDesk counter for one shop PC, with the Android app for staff phones and the owner.',
    includes: [
      'ID copy maker with phone capture, PVC copy (non-official cards)',
      'Passport photo desk and portal presets (pixel, KB and format)',
      'Scan to clean PDF, with tone presets for faded cards and copies',
      'Print inbox for WhatsApp, USB and email files',
      'Token queue, price calculator, udhaar ledger and daily cash close',
      'Forms starter set (Urdu, Sindhi, English)',
      'Android app: capture for up to 2 phones, and owner mode',
    ],
    recommended: true,
  },
];

export const fees = [
  { item: 'Installation over AnyDesk, with 20-minute training', price: 'Rs 1,000' },
  { item: 'Installation in person, Karachi', price: 'Rs 2,000' },
  {
    item: 'Installation in person, outside Karachi',
    price: 'Rs 2,000 + travel at cost, or free when 3 or more shops in one town book the same day',
  },
  { item: 'Each extra PC in the same shop', price: 'Rs 1,000 a month, Rs 2,800 for 3 months or Rs 10,000 a year' },
  { item: 'Free trial', price: '14 days of Basic on 1 PC: start it yourself on My account, or we install it over AnyDesk' },
  { item: 'Renewal reminders', price: 'CopyDesk warns 5 days before the end and keeps working 3 days after it' },
  { item: 'Founding-shop offer', price: 'First 100 shops: no installation fee and the yearly price fixed for 2 years' },
];

export const payments = [
  'Cash at in-person installation',
  'JazzCash and Easypaisa transfer to the Mehrzad Technologies merchant account',
  'Raast QR',
  'Bank transfer (IBFT) for schools, offices and resellers',
];

export const rs = (n: number) => `Rs ${n.toLocaleString('en-PK')}`;
