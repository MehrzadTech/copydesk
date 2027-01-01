"""Built-in document checklists and official links (catalog.db tables `checklist` and `official_link`).

Raise HUB_VERSION after any change here: each PC then gets the new rows at its next start. A signed pack
made from a newer catalogue keeps its own rows. `verified_on` is set only when the body's own page was
read on that day; everything else says so on the screen.
"""
from __future__ import annotations

HUB_VERSION = 1
CHECKED = "2026-12-31"

# ---- item names used in more than one list
CNIC = "CNIC copy (front and back)"
PHOTOS = "Passport size photos"
ONLINE_PHOTO = "Photo for the online form"
ONLINE_SIGN = "Signature for the online form"
DOMICILE = "Domicile certificate"
MATRIC = "Matric certificate and marks sheet"
INTER = "Intermediate certificate and marks sheet"
DEGREE = "Degree and transcript"
EXPERIENCE = "Experience certificate"
NOC = "Departmental permission (NOC), government servants only"
FEE_SLIP = "Paid fee slip"
FORM = "Printed application form"

APPLY, TEST, INTERVIEW = "With the form", "For the test", "At the interview"


def item(name: str, copies: int = 1, attested: bool = False, when: str = APPLY, tool: str = "", doc_type: str = "") -> dict:
    return {"name": name, "copies": copies, "attested": attested, "when": when, "tool": tool, "doc_type": doc_type}


def _studies(copies: int, attested: bool, when: str) -> list[dict]:
    return [item(MATRIC, copies, attested, when, "scan_pdf"), item(INTER, copies, attested, when, "scan_pdf"),
            item(DEGREE, copies, attested, when, "scan_pdf")]


_ONLINE = [item(ONLINE_PHOTO, tool="portal", doc_type="photo"), item(ONLINE_SIGN, tool="portal", doc_type="signature")]


def _commission(when: str, *extra: dict) -> list[dict]:
    """The usual papers of a public service commission, for bodies whose own list could not be read."""
    return [item(CNIC, 2, True, when, "id_copy"), item(PHOTOS, 2, False, when, "passport"), item(DOMICILE, 2, True, when, "scan_pdf"),
            *_studies(2, True, when), item(EXPERIENCE, 2, True, when, "scan_pdf"), item(NOC, 1, False, when, "scan_pdf"),
            *extra, item(FEE_SLIP, 1, False, when, "scan_pdf")]


# name, words that identify it in an advert, portal presets, fee type, items, source, verified_on
CHECKLISTS = [
    ("FPSC", ["fpsc", "federal public service commission"], "FPSC", "psid",
     [*_ONLINE, item(CNIC, 2, True, INTERVIEW, "id_copy"), item(PHOTOS, 2, False, INTERVIEW, "passport"),
      item(DOMICILE, 2, True, INTERVIEW, "scan_pdf"), *_studies(2, True, INTERVIEW),
      item(EXPERIENCE, 2, True, INTERVIEW, "scan_pdf"), item(NOC, 1, False, INTERVIEW, "scan_pdf")],
     "https://fpsc.gov.pk/uploads/content/1786609635992_Instructions_to_the_candidates_-_updated_on_12.8.2026.pdf", CHECKED),
    ("PPSC", ["ppsc", "punjab public service commission"], "PPSC", "psid", [*_ONLINE, *_commission(INTERVIEW)],
     "https://www.ppsc.gop.pk", ""),
    ("SPSC", ["spsc", "sindh public service commission"], "SPSC", "ask",
     [*_ONLINE, *_commission(INTERVIEW, item("PRC (permanent residence certificate)", 2, True, INTERVIEW, "scan_pdf"))],
     "https://spsc.gov.pk", ""),
    ("KPPSC", ["kppsc", "khyber pakhtunkhwa public service commission"], "", "wallet", _commission(INTERVIEW),
     "https://kppsc.gov.pk/online_instructions", ""),
    ("BPSC", ["bpsc", "balochistan public service commission"], "", "challan",
     [item(PHOTOS, 5, False, APPLY, "passport"), item(CNIC, 1, False, APPLY, "id_copy"),
      item("Original treasury challan (green) and its photocopy", 1, False, APPLY, "scan_pdf"), *_studies(1, False, APPLY),
      item("Local or domicile certificate", 1, False, APPLY, "scan_pdf"), item(EXPERIENCE, 1, False, APPLY, "scan_pdf"),
      item(NOC, 1, False, APPLY, "scan_pdf"),
      item("Character certificates (one from the last school or college, two from gazetted officers)", 3, False, APPLY, "templates"),
      item("Photocopy of the filled application form", 1, False, APPLY, "scan_pdf")],
     "https://bpsc.gob.pk/BPSC/pages?FAQs", CHECKED),
    ("AJKPSC", ["ajkpsc", "ajk public service commission", "azad jammu and kashmir public service commission"], "", "challan",
     _commission(INTERVIEW), "https://ajkpsc.gov.pk", ""),
    ("NTS", ["nts", "national testing service"], "NTS", "challan",
     [item(FORM), item(PHOTOS, 2, False, APPLY, "passport"), item(CNIC, 1, False, APPLY, "id_copy"), item(FEE_SLIP, 1, False, APPLY, "scan_pdf"),
      *_studies(1, True, INTERVIEW), item(DOMICILE, 1, True, INTERVIEW, "scan_pdf")], "https://www.nts.org.pk", ""),
    ("ETEA", ["etea", "educational testing and evaluation agency"], "", "ask",
     [item(ONLINE_PHOTO, tool="passport"), item(CNIC, 1, False, TEST, "id_copy"), item(FEE_SLIP, 1, False, TEST, "scan_pdf"),
      *_studies(1, True, INTERVIEW), item(DOMICILE, 1, True, INTERVIEW, "scan_pdf")], "https://etea.edu.pk", ""),
    ("National Job Portal (NJP)", ["njp", "national job portal", "national jobs portal"], "", "free",
     [item("CNIC number"), item("Working email address"), item("CV", tool="templates")], "https://njp.gov.pk/help", CHECKED),
    ("Army, Navy, Air Force", ["pak army", "pakistan army", "pak navy", "pakistan navy", "air force", "paf"], "", "ask",
     [item("Online registration slip", when=TEST), item(CNIC, 1, True, TEST, "id_copy"), item(PHOTOS, 4, True, TEST, "passport"),
      item(DOMICILE, 1, True, TEST, "scan_pdf"), *_studies(1, True, TEST)], "", ""),
    ("Board / university", [], "Board / university", "challan",
     [item(ONLINE_PHOTO, tool="portal", doc_type="photo"), item(PHOTOS, 4, False, APPLY, "passport"), item("CNIC or B-Form copy", 2, True, APPLY, "id_copy"),
      item("Father's or guardian's CNIC copy", 1, True, APPLY, "id_copy"), item(MATRIC, 2, True, APPLY, "scan_pdf"),
      item(INTER, 2, True, APPLY, "scan_pdf"), item(DOMICILE, 1, True, APPLY, "scan_pdf"),
      item("Character certificate", 1, False, APPLY, "templates"), item(FEE_SLIP, 1, False, APPLY, "scan_pdf")], "", ""),
    ("Any other job", [], "", "ask",
     [item(FORM), item("CV", tool="templates"), item(PHOTOS, 2, False, APPLY, "passport"), item(CNIC, 1, True, APPLY, "id_copy"),
      item(DOMICILE, 1, True, APPLY, "scan_pdf"), *_studies(1, True, APPLY), item(EXPERIENCE, 1, True, APPLY, "scan_pdf"),
      item(NOC, 1, False, APPLY, "scan_pdf"), item(FEE_SLIP, 1, False, APPLY, "scan_pdf")], "", ""),
]

JOBS, ID, HELP, STUDY = "Jobs and tests", "ID card, passport and licence", "Support and complaints", "Education and tax"

# label, address, category, charge ('free' = the body itself says so, 'fee' = an official fee applies, '' = depends), note, verified_on
LINKS = [
    ("FPSC: federal jobs and CSS", "https://www.fpsc.gov.pk", JOBS, "fee", "Apply only on this website. The fee is paid against a PSID.", CHECKED),
    ("PPSC: Punjab jobs", "https://www.ppsc.gop.pk", JOBS, "fee", "", ""),
    ("SPSC: Sindh jobs", "https://spsc.gov.pk", JOBS, "fee", "", CHECKED),
    ("KPPSC: Khyber Pakhtunkhwa jobs", "https://www.kppsc.gov.pk", JOBS, "fee", "", CHECKED),
    ("BPSC: Balochistan jobs", "https://bpsc.gob.pk", JOBS, "fee", "The fee is paid by treasury challan.", CHECKED),
    ("AJKPSC: Azad Kashmir jobs", "https://ajkpsc.gov.pk", JOBS, "fee", "", ""),
    ("National Job Portal (NJP)", "https://njp.gov.pk", JOBS, "free", "Registration and job applications here are free.", CHECKED),
    ("Punjab Job Portal", "https://jobs.punjab.gov.pk", JOBS, "", "", ""),
    ("Join Pakistan Army", "https://www.joinpakarmy.gov.pk", JOBS, "", "", ""),
    ("Join Pakistan Navy", "https://www.joinpaknavy.gov.pk", JOBS, "", "", ""),
    ("Join Pakistan Air Force", "https://joinpaf.gov.pk", JOBS, "", "", ""),
    ("ETEA: Khyber Pakhtunkhwa tests", "https://etea.edu.pk", JOBS, "fee", "", CHECKED),
    ("NTS: National Testing Service", "https://www.nts.org.pk", JOBS, "fee", "A testing company, not a government department.", CHECKED),
    ("STS: SIBA Testing Services", "https://sts.net.pk", JOBS, "fee", "", CHECKED),
    ("NADRA Pak ID: ID card online", "https://id.nadra.gov.pk", ID, "fee", "", ""),
    ("NADRA main website", "https://www.nadra.gov.pk", ID, "", "", ""),
    ("Passport office (DGIP)", "https://dgip.gov.pk", ID, "fee", "", CHECKED),
    ("Online passport renewal", "https://onlinemrp.dgip.gov.pk", ID, "fee",
     "The fee is paid by card on the website. Photo: 350 x 467 px, white background, JPG.", CHECKED),
    ("Punjab driving licence (DLIMS)", "https://dlims.punjab.gov.pk", ID, "fee", "", CHECKED),
    ("BISP 8171: check eligibility", "https://8171.bisp.gov.pk", HELP, "free",
     "The survey and registration are free. Real messages come only from 8171.", CHECKED),
    ("BISP main website", "https://www.bisp.gov.pk", HELP, "free", "", CHECKED),
    ("Pakistan Citizen Portal", "https://citizenportal.gov.pk", HELP, "", "", CHECKED),
    ("Prime Minister's Youth Programme", "https://pmyp.gov.pk", HELP, "", "", CHECKED),
    ("HEC degree attestation", "https://eservices.hec.gov.pk", STUDY, "fee", "", CHECKED),
    ("FBR IRIS: income tax return", "https://iris.fbr.gov.pk", STUDY, "", "", CHECKED),
]
