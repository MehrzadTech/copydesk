// Site-wide settings. Fill in the contact details before going live:
// the pilot form and contact page use them. Leave a value empty ("")
// and the site shows "coming soon" in its place instead of a broken link.
export const site = {
  name: 'CopyDesk',
  fullName: 'Mehrzad CopyDesk',
  company: 'Mehrzad Technologies',
  url: 'https://copydesk.mehrzad.pk',
  parentUrl: 'https://mehrzad.pk',
  tagline: 'The counter app for Pakistan’s photostate shops',
  taglineUr: 'فوٹو اسٹیٹ دکان کا اپنا سافٹ ویئر',
  description:
    'CopyDesk turns a photostate shop’s slowest daily jobs into one-minute tasks: true-size CNIC copies, passport photos, portal presets, scan to PDF, print inbox and an udhaar ledger. Fully offline on Windows, with an Android capture app.',

  // ── Contact: PLACEHOLDERS, set these before launch ──────────────────
  // WhatsApp number in international format without + or spaces, e.g. "923001234567".
  whatsapp: '923336366291',
  // Public email for shop owners, e.g. "copydesk@mehrzad.pk".
  email: 'copydesk@mehrzad.pk',
  // Facebook page link (the plan names the @MehrzadTech page).
  facebook: '', // e.g. the full link to the @MehrzadTech page
  // Office or city shown on the contact page.
  location: 'Jacobabad, Sindh · Karachi',

  // Dates from the product plan (planning estimates).
  pilotShops: 20,
  pilotCities: ['Karachi', 'Jacobabad'],
  launch: 'May 2027',
  lastUpdated: '26 December 2026',

  // CopyDesk cloud (backend/) and the Google sign-in Web client id it accepts.
  api: 'https://copydesk-api.mehrzad.pk',
  googleClientId: '49772957812-8b6c7onqot2r6bctgkcs7obht06idv4u.apps.googleusercontent.com',
} as const;

export const nav = [
  { href: '/features/', label: 'Features' },
  { href: '/pricing/', label: 'Pricing' },
  { href: '/download/', label: 'Download' },
  { href: '/jobs/', label: 'Govt jobs' },
  { href: '/privacy/', label: 'Privacy' },
  { href: '/contact/', label: 'Contact' },
  { href: '/account/', label: 'My account' },
] as const;

export const waLink = (text: string) =>
  site.whatsapp ? `https://wa.me/${site.whatsapp}?text=${encodeURIComponent(text)}` : '';
export const mailLink = (subject: string, body = '') =>
  site.email
    ? `mailto:${site.email}?subject=${encodeURIComponent(subject)}${body ? `&body=${encodeURIComponent(body)}` : ''}`
    : '';
