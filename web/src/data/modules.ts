// Modules from the product plan. "before" and "after" are the plan's field
// estimates of time per job by hand today and with CopyDesk.
export interface Module {
  icon: string;
  name: string;
  nameUr?: string;
  what: string;
  before?: string;
  after?: string;
}

export const mvpModules: Module[] = [
  {
    icon: '🪪',
    name: 'ID copy maker',
    nameUr: 'شناختی کارڈ کاپی',
    what: 'A phone photo of any card is auto-cropped to true size: front on page 1, back on page 2, aligned for one double-sided print. Up to 10 cards per side, with an optional “For [purpose] only” stamp across the copy.',
    before: '2 to 4 min',
    after: 'under 30 s',
  },
  {
    icon: '🧑',
    name: 'Passport photo desk',
    nameUr: 'پاسپورٹ تصویر',
    what: 'White background, 35 × 45 mm crop with a face guide, print sheets of 4, 6, 8 or 12, plus a digital file for upload. No Photoshop needed.',
    before: '10 to 20 min',
    after: 'under 1 min',
  },
  {
    icon: '🌐',
    name: 'Portal presets',
    what: 'One click to the pixel size, KB limit and format each portal wants for photo, signature, thumb and documents: FPSC, PPSC, SPSC, NTS, boards and universities.',
    before: '5 to 15 min',
    after: 'under 20 s',
  },
  {
    icon: '📄',
    name: 'Scan to clean PDF',
    what: 'Deskew, crop, black-and-white or greyscale, merge pages and compress for WhatsApp or upload. Works with a phone, a scanner or a webcam.',
    before: '5 to 10 min',
    after: '1 to 2 min',
  },
  {
    icon: '📥',
    name: 'Print inbox',
    what: 'Watches the WhatsApp Desktop download folder, USB drives and a hot folder. Names each file by customer, counts pages, prices the job and prints.',
    before: '3 to 8 min',
    after: 'under 1 min',
  },
  {
    icon: '🧾',
    name: 'Counter and ledger',
    nameUr: 'ادھار کھاتہ',
    what: 'Per-page price calculator, token numbers for the queue, an udhaar register for schools and offices, and a daily cash close.',
    before: '1 to 3 min',
    after: 'seconds',
  },
];

export const phase2: Module[] = [
  { icon: '📝', name: 'Applications library', what: 'Fill-in Urdu, Sindhi and English templates: darkhwast to SHO, DC, principal, WAPDA or bank; leave and NOC.' },
  { icon: '⚖️', name: 'Affidavit and agreement text', what: 'Halaf nama, rent agreement and undertaking text sized for stamp paper. Text only: the customer signs and the oath commissioner attests.' },
  { icon: '👤', name: 'CV builder', what: 'Pakistani-style CV templates with photo and an Urdu name option, exported to PDF.' },
  { icon: '✅', name: 'Form-season checklists', what: 'For each job ad: documents, photo sizes, attested copies and fee type, linked to the portal presets.' },
  { icon: '🔗', name: 'Official links hub', what: 'Checked government links with a clear “this service is free” warning for customers.' },
];

export const phase3: Module[] = [
  { icon: '🏫', name: 'School paper maker', what: 'MCQ, short and long question layouts in Urdu and English, 2 papers per A4, with an answer key.' },
  { icon: '💳', name: 'Bulk ID card maker', what: 'School, staff and club cards from an Excel list plus photos, with a hard block on CNIC-like designs.' },
  { icon: '💌', name: 'Wedding and visiting cards', what: 'Urdu and English card templates with fast name, date and venue edits.' },
];

export const android = {
  capture: [
    'Pairs with the shop PC by QR code over the shop’s own Wi-Fi, hotspot or USB',
    'Shoots card fronts and backs, document pages and passport photos with auto-capture',
    'Sends each photo straight to the PC; nothing is saved in the phone gallery',
    'Needs no internet',
  ],
  owner: [
    'Today’s tokens, cash, digital payments and new udhaar',
    'Udhaar balances for schools, offices and regulars',
    'Licence expiry and update alerts',
    'Sign in with Google, included in Basic',
  ],
};

export const stats = [
  { value: '20 to 100', label: 'CNIC copies a day at a busy counter' },
  { value: '10 to 20 min', label: 'per passport photo in Photoshop today' },
  { value: '24 h', label: 'until customer ID images delete themselves' },
  { value: '0', label: 'internet needed for daily work' },
];
