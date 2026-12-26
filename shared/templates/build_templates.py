"""Builds CopyDesk's starter library of Word and Excel templates.

Every template is written by Mehrzad Technologies for CopyDesk (no text copied from other sites).
Blanks are {{Field name}}; CopyDesk shows one box per blank and fills them in.

Run:  python build_templates.py <out_dir>
Writes <out_dir>/<Folder>/<id>.docx|.xlsx and <out_dir>/index.json.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt, RGBColor
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "templates")
INDEX: list[dict] = []

# Paper layouts. Stamp paper and court values are starting points: every shop measures its own
# paper with CopyDesk's alignment page and changes them (no official figure was found).
PAPERS = {
    "a4": {"page": "A4", "w": 210, "h": 297, "top": 20, "bottom": 18, "left": 22, "right": 20},
    "legal": {"page": "Legal", "w": 215.9, "h": 355.6, "top": 25, "bottom": 20, "left": 38, "right": 20},
    "stamp": {"page": "Legal", "w": 215.9, "h": 355.6, "top": 25, "bottom": 20, "left": 38, "right": 20, "stamp_top_mm": 100},
    "letter": {"page": "A4", "w": 210, "h": 297, "top": 18, "bottom": 18, "left": 25, "right": 22},
}


def new_doc(paper: str = "a4", font: str = "Calibri", size: float = 11.5) -> Document:
    p = PAPERS[paper]
    d = Document()
    s = d.sections[0]
    s.page_width, s.page_height = Mm(p["w"]), Mm(p["h"])
    s.top_margin, s.bottom_margin = Mm(p["top"]), Mm(p["bottom"])
    s.left_margin, s.right_margin = Mm(p["left"]), Mm(p["right"])
    st = d.styles["Normal"]
    st.font.name = font
    st.font.size = Pt(size)
    st.element.rPr.rFonts.set(qn("w:eastAsia"), font)
    st.paragraph_format.space_after = Pt(4)
    if paper == "stamp":
        # The blank top of the first page, for the printed stamp. CopyDesk sets its height from the shop's setting.
        sp = d.add_paragraph()
        sp.paragraph_format.space_before = Pt(0)
        sp.paragraph_format.space_after = Pt(0)
        sp.paragraph_format.line_spacing = Pt(1)
        sp.add_run("{{CD_STAMP_SPACE}}").font.size = Pt(1)
    return d


def para(d, text="", bold=False, size=None, align=None, italic=False, colour=None, after=4, before=0, font=None):
    p = d.add_paragraph()
    if text:
        r = p.add_run(text)
        r.bold, r.italic = bold, italic
        if size:
            r.font.size = Pt(size)
        if colour:
            r.font.color.rgb = RGBColor.from_string(colour)
        if font:
            r.font.name = font
    if align == "c":
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    elif align == "r":
        p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    elif align == "j":
        p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p.paragraph_format.space_after = Pt(after)
    p.paragraph_format.space_before = Pt(before)
    return p


def shade(cell, hex_colour):
    tc = cell._tc.get_or_add_tcPr()
    sh = OxmlElement("w:shd")
    sh.set(qn("w:val"), "clear")
    sh.set(qn("w:color"), "auto")
    sh.set(qn("w:fill"), hex_colour)
    tc.append(sh)


def borders(table, size=4, colour="999999"):
    tbl = table._tbl
    pr = tbl.tblPr
    b = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        e = OxmlElement(f"w:{edge}")
        e.set(qn("w:val"), "single" if size else "nil")
        e.set(qn("w:sz"), str(size))
        e.set(qn("w:color"), colour)
        b.append(e)
    pr.append(b)


def kv_table(d, rows, widths=(55, 110), bold_keys=True, size=None):
    t = d.add_table(rows=0, cols=2)
    borders(t, 4, "BBBBBB")
    for k, v in rows:
        c = t.add_row().cells
        c[0].width, c[1].width = Mm(widths[0]), Mm(widths[1])
        r = c[0].paragraphs[0].add_run(k)
        r.bold = bold_keys
        if size:
            r.font.size = Pt(size)
        r2 = c[1].paragraphs[0].add_run(v)
        if size:
            r2.font.size = Pt(size)
    d.add_paragraph().paragraph_format.space_after = Pt(2)
    return t


def grid(d, headers, rows=3, colour="DDE4F2", size=None):
    t = d.add_table(rows=1, cols=len(headers))
    borders(t, 4, "999999")
    for i, h in enumerate(headers):
        c = t.rows[0].cells[i]
        r = c.paragraphs[0].add_run(h)
        r.bold = True
        if size:
            r.font.size = Pt(size)
        shade(c, colour)
    for n in range(rows):
        cells = t.add_row().cells
        for i, h in enumerate(headers):
            cells[i].paragraphs[0].add_run("{{" + f"{h} {n + 1}" + "}}" if n == 0 else "")
    d.add_paragraph().paragraph_format.space_after = Pt(2)
    return t


def signature_block(d, left="Deponent", right=None, left_lines=("Name: {{Full name}}", "CNIC: {{CNIC number}}")):
    t = d.add_table(rows=1, cols=2)
    borders(t, 0)
    a, b = t.rows[0].cells
    for i, line in enumerate(["", "____________________", left, *left_lines]):
        a.paragraphs[0].add_run(("\n" if i else "") + line).bold = line == left
    if right:
        for i, line in enumerate(["", "____________________", right]):
            b.paragraphs[0].add_run(("\n" if i else "") + line).bold = line == right
        b.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.RIGHT


def save(d, folder, tid, title, desc, paper="a4", kind="docx", tags=""):
    path = OUT / folder / f"{tid}.{kind}"
    path.parent.mkdir(parents=True, exist_ok=True)
    d.save(path)
    INDEX.append({"id": tid, "folder": folder, "title": title, "description": desc, "kind": kind,
                  "file": f"{folder}/{tid}.{kind}", "paper": PAPERS.get(paper, PAPERS["a4"])["page"],
                  "layout": paper, "tags": tags, "version": 1})


# ---------------------------------------------------------------- CVs (12)

CV_STYLES = [
    # id, title, font, accent, layout, heading style, description, role sections
    ("cv-01-classic", "CV: Classic", "Times New Roman", "000000", "single", "rule", "Plain black and white, suits any job.", "general"),
    ("cv-02-professional-blue", "CV: Professional blue", "Calibri", "1F4E79", "single", "bar", "Blue headings, clean and modern.", "general"),
    ("cv-03-sidebar", "CV: Two column with sidebar", "Arial", "2E7D6B", "sidebar", "plain", "Contact and skills in a side column.", "general"),
    ("cv-04-fresher", "CV: Fresher / student", "Calibri", "7030A0", "single", "bar", "For first jobs and internships: education first.", "fresher"),
    ("cv-05-teacher", "CV: Teacher / lecturer", "Cambria", "8B4513", "single", "rule", "Teaching experience, subjects and qualifications.", "teacher"),
    ("cv-06-engineer", "CV: Engineer / technical", "Arial", "C55A11", "single", "bar", "Projects, tools and certifications.", "engineer"),
    ("cv-07-accounts", "CV: Accountant / finance", "Calibri", "385723", "single", "rule", "Accounts, software and audit work.", "accounts"),
    ("cv-08-medical", "CV: Doctor / nurse / medical", "Calibri", "C00000", "single", "bar", "Registration, clinical postings and skills.", "medical"),
    ("cv-09-simple", "CV: Simple one page (driver, guard, helper)", "Arial", "404040", "single", "plain", "Short and easy for skilled and general work.", "simple"),
    ("cv-10-it", "CV: IT / computer operator", "Segoe UI", "0070C0", "sidebar", "bar", "Software, typing speed and IT skills.", "it"),
    ("cv-11-sales", "CV: Sales and marketing", "Calibri", "BF8F00", "single", "bar", "Targets, clients and achievements.", "sales"),
    ("cv-12-biodata", "Bio Data (government job style)", "Times New Roman", "000000", "biodata", "rule", "The personal particulars table many offices ask for.", "biodata"),
]

ROLE = {
    "general": ("Experience", ["{{Job title 1}}, {{Organisation 1}} ({{From 1}} to {{To 1}})", "{{Duties 1}}",
                               "{{Job title 2}}, {{Organisation 2}} ({{From 2}} to {{To 2}})", "{{Duties 2}}"],
                ["{{Skill 1}}", "{{Skill 2}}", "{{Skill 3}}", "{{Skill 4}}"]),
    "fresher": ("Internships and projects", ["{{Internship or project 1}}", "{{Internship or project 2}}"],
                ["MS Word, Excel, PowerPoint", "{{Skill 1}}", "{{Skill 2}}", "Team work and communication"]),
    "teacher": ("Teaching experience", ["{{Designation 1}}, {{School or college 1}} ({{From 1}} to {{To 1}}): classes {{Classes 1}}, subjects {{Subjects 1}}",
                                        "{{Designation 2}}, {{School or college 2}} ({{From 2}} to {{To 2}}): classes {{Classes 2}}, subjects {{Subjects 2}}"],
                ["Lesson planning and assessment", "Classroom management", "{{Subject expertise}}", "Use of multimedia in class"]),
    "engineer": ("Experience and projects", ["{{Job title 1}}, {{Company 1}} ({{From 1}} to {{To 1}})", "Project: {{Project 1}}",
                                             "{{Job title 2}}, {{Company 2}} ({{From 2}} to {{To 2}})", "Project: {{Project 2}}"],
                 ["{{Software or tool 1}}", "{{Software or tool 2}}", "Site supervision / drawings", "PEC registration: {{PEC number}}"]),
    "accounts": ("Experience", ["{{Job title 1}}, {{Company 1}} ({{From 1}} to {{To 1}}): {{Duties 1}}",
                                "{{Job title 2}}, {{Company 2}} ({{From 2}} to {{To 2}}): {{Duties 2}}"],
                 ["Peachtree / QuickBooks / Tally", "MS Excel (VLOOKUP, pivot tables)", "Tax returns and withholding", "Bank reconciliation"]),
    "medical": ("Clinical experience", ["{{Designation 1}}, {{Hospital 1}} ({{From 1}} to {{To 1}}), department {{Department 1}}",
                                        "{{Designation 2}}, {{Hospital 2}} ({{From 2}} to {{To 2}}), department {{Department 2}}"],
                ["Registration: {{PMDC or PNC number}}", "BLS / first aid", "{{Clinical skill 1}}", "{{Clinical skill 2}}"]),
    "simple": ("Work done", ["{{Work 1}} at {{Place 1}}, {{Years 1}} years", "{{Work 2}} at {{Place 2}}, {{Years 2}} years"],
               ["Driving licence: {{Licence type}}", "{{Skill 1}}", "Honest and on time"]),
    "it": ("Experience", ["{{Job title 1}}, {{Organisation 1}} ({{From 1}} to {{To 1}}): {{Duties 1}}",
                          "{{Job title 2}}, {{Organisation 2}} ({{From 2}} to {{To 2}}): {{Duties 2}}"],
           ["Typing: {{English WPM}} wpm English, {{Urdu WPM}} wpm Urdu", "MS Office, InPage", "Data entry and online forms", "{{Skill 1}}"]),
    "sales": ("Experience and achievements", ["{{Job title 1}}, {{Company 1}} ({{From 1}} to {{To 1}}): {{Achievement 1}}",
                                              "{{Job title 2}}, {{Company 2}} ({{From 2}} to {{To 2}}): {{Achievement 2}}"],
              ["Client dealing", "Target achievement", "Social media marketing", "{{Skill 1}}"]),
}


def cv_heading(d, text, style, accent, font):
    if style == "bar":
        t = d.add_table(rows=1, cols=1)
        c = t.rows[0].cells[0]
        shade(c, accent)
        r = c.paragraphs[0].add_run(text.upper())
        r.bold, r.font.size = True, Pt(11)
        r.font.color.rgb = RGBColor(255, 255, 255)
        d.add_paragraph().paragraph_format.space_after = Pt(0)
    elif style == "rule":
        p = para(d, text.upper(), bold=True, size=11.5, colour=accent, after=2, before=6)
        pPr = p._p.get_or_add_pPr()
        bd = OxmlElement("w:pBdr")
        b = OxmlElement("w:bottom")
        b.set(qn("w:val"), "single")
        b.set(qn("w:sz"), "8")
        b.set(qn("w:color"), accent)
        bd.append(b)
        pPr.append(bd)
    else:
        para(d, text, bold=True, size=12.5, colour=accent, after=2, before=6)


def bullets(d, items):
    for it in items:
        p = d.add_paragraph(style="List Bullet")
        p.add_run(it)
        p.paragraph_format.space_after = Pt(1)


def build_cv(tid, title, font, accent, layout, hstyle, desc, role):
    d = new_doc("a4", font, 11)
    if layout == "biodata":
        para(d, "BIO DATA", bold=True, size=18, align="c", after=10)
        kv_table(d, [("Name", "{{Full name}}"), ("Father's name", "{{Father's name}}"), ("Date of birth", "{{Date of birth}}"),
                     ("CNIC number", "{{CNIC number}}"), ("Domicile", "{{Domicile}}"), ("Religion", "{{Religion}}"),
                     ("Marital status", "{{Marital status}}"), ("Postal address", "{{Address}}"), ("Mobile", "{{Mobile}}"),
                     ("Email", "{{Email}}")])
        cv_heading(d, "Academic qualification", hstyle, accent, font)
        grid(d, ["Degree / certificate", "Board / university", "Year", "Marks / grade"], 4)
        cv_heading(d, "Experience", hstyle, accent, font)
        grid(d, ["Post", "Organisation", "From", "To"], 3)
        cv_heading(d, "Other information", hstyle, accent, font)
        para(d, "{{Other information}}")
        para(d, "")
        para(d, "Signature: ____________________          Date: {{Date}}", before=18)
        save(d, "CVs", tid, title, desc, tags="cv resume biodata")
        return
    heading, exp, skills = ROLE[role]
    if layout == "sidebar":
        t = d.add_table(rows=1, cols=2)
        borders(t, 0)
        side, main = t.rows[0].cells
        side.width, main.width = Mm(58), Mm(110)
        shade(side, "F2F2F2")
        sp = side.paragraphs[0]
        r = sp.add_run("{{Full name}}\n")
        r.bold, r.font.size = True, Pt(17)
        r.font.color.rgb = RGBColor.from_string(accent)
        sp.add_run("{{Job title wanted}}\n\n").italic = True
        for k in ("Mobile", "Email", "Address", "Date of birth", "CNIC number"):
            rr = sp.add_run(k + "\n")
            rr.bold, rr.font.size = True, Pt(9.5)
            sp.add_run("{{" + k + "}}\n").font.size = Pt(9.5)
        rr = sp.add_run("\nSKILLS\n")
        rr.bold = True
        rr.font.color.rgb = RGBColor.from_string(accent)
        for s in skills:
            sp.add_run("• " + s + "\n").font.size = Pt(9.5)
        rr = sp.add_run("\nLANGUAGES\n")
        rr.bold = True
        rr.font.color.rgb = RGBColor.from_string(accent)
        sp.add_run("Urdu, English, {{Other language}}\n").font.size = Pt(9.5)
        mp = main.paragraphs[0]
        for sec, lines in (("PROFILE", ["{{Short profile}}"]), ("EDUCATION", ["{{Degree 1}}, {{Institute 1}} ({{Year 1}}), {{Marks 1}}",
                                                                                "{{Degree 2}}, {{Institute 2}} ({{Year 2}}), {{Marks 2}}"]),
                           (heading.upper(), exp), ("REFERENCES", ["Available on request."])):
            rr = mp.add_run(sec + "\n")
            rr.bold = True
            rr.font.color.rgb = RGBColor.from_string(accent)
            for ln in lines:
                mp.add_run(ln + "\n")
            mp.add_run("\n")
        save(d, "CVs", tid, title, desc, tags="cv resume")
        return
    # single column
    para(d, "{{Full name}}", bold=True, size=22, colour=accent, after=0, align="c" if hstyle == "rule" else None)
    para(d, "{{Job title wanted}}", italic=True, size=12, after=2, align="c" if hstyle == "rule" else None)
    para(d, "{{Mobile}}  ·  {{Email}}  ·  {{Address}}", size=10, after=8, align="c" if hstyle == "rule" else None)
    order = ["Education", heading] if role in ("fresher", "teacher") else [heading, "Education"]
    cv_heading(d, "Profile" if role != "simple" else "About me", hstyle, accent, font)
    para(d, "{{Short profile}}", align="j")
    for sec in order:
        cv_heading(d, sec, hstyle, accent, font)
        if sec == "Education":
            if role == "simple":
                para(d, "{{Last class passed}}, {{School}} ({{Year}})")
            else:
                grid(d, ["Degree", "Institute", "Year", "Marks / CGPA"], 3, size=10)
        else:
            bullets(d, exp)
    cv_heading(d, "Skills", hstyle, accent, font)
    bullets(d, skills)
    if role not in ("simple",):
        cv_heading(d, "Personal information", hstyle, accent, font)
        kv_table(d, [("Father's name", "{{Father's name}}"), ("Date of birth", "{{Date of birth}}"), ("CNIC", "{{CNIC number}}"),
                     ("Languages", "Urdu, English, {{Other language}}")], size=10)
    cv_heading(d, "References", hstyle, accent, font)
    para(d, "Available on request.")
    save(d, "CVs", tid, title, desc, tags="cv resume")


# ---------------------------------------------------------------- affidavits (stamp paper)

AFFIDAVITS = [
    ("aff-general", "Affidavit: general", "For any statement of facts the customer swears to.",
     ["That I am a citizen of Pakistan and a resident of the above address.", "{{Statement 1}}", "{{Statement 2}}",
      "That I am making this affidavit for the purpose of {{Purpose}}."]),
    ("aff-name-correction", "Affidavit: name / date of birth correction", "When a name or date differs between documents.",
     ["That my correct name is {{Correct name}} and my correct date of birth is {{Correct date of birth}}.",
      "That in my {{Document with the mistake}} my name / date of birth has wrongly been written as {{Wrong entry}}.",
      "That {{Correct name}} and {{Wrong entry}} are one and the same person, that is, the deponent.",
      "That this affidavit is made for the correction of the record with {{Office}}."]),
    ("aff-lost-document", "Affidavit: lost document", "For a lost CNIC, degree, licence, registration book or cheque book.",
     ["That my original {{Document lost}} bearing number {{Document number}} was lost on or about {{Date lost}} near {{Place lost}}.",
      "That I have searched for it everywhere but could not find it, and a report was made at {{Police station}} vide {{Report number}}.",
      "That the said document has not been pledged, sold or given to anyone.",
      "That if the original is found I shall return the duplicate / surrender it to {{Issuing office}}."]),
    ("aff-single-status", "Affidavit: single / unmarried status", "Often asked for nikah registration abroad and some jobs.",
     ["That I am unmarried and have never contracted a marriage before.", "That I am not engaged in any marriage contract at present.",
      "That this affidavit is required for {{Purpose}}."]),
    ("aff-residence", "Affidavit: residence / domicile", "Supports a domicile or residence certificate application.",
     ["That I am a permanent resident of {{Permanent address}}, District {{District}}, and have been living here since {{Since year}}.",
      "That I have not obtained a domicile certificate from any other district or province.",
      "That this affidavit is required for the issue of a domicile / residence certificate from {{Office}}."]),
    ("aff-no-criminal-record", "Affidavit: no criminal record / good conduct", "Character statement for jobs and visas.",
     ["That I have never been convicted by any court of law in Pakistan.", "That no criminal case is pending against me in any court or police station.",
      "That this affidavit is made for {{Purpose}}."]),
    ("aff-income", "Affidavit: income / financial support", "Income or support statement for fee concession, scholarship or visa.",
     ["That I am working as {{Occupation}} at {{Workplace}} and my monthly income from all sources is Rs {{Monthly income}}.",
      "That I support {{Number of dependants}} dependants, including {{Name of student or applicant}}.",
      "That this affidavit is required for {{Purpose}}."]),
    ("aff-student-undertaking", "Undertaking / affidavit: student", "Admission or hostel undertaking by a student and parent.",
     ["That I, the deponent, am the {{Relation}} of {{Student name}}, a student of {{Class}} at {{Institution}}.",
      "That the documents submitted for admission are genuine and correct.",
      "That the student shall obey the rules of the institution and shall not take part in any unlawful activity.",
      "That if any document is found false, the admission may be cancelled without any claim."]),
]


def build_affidavit(tid, title, desc, points):
    d = new_doc("stamp", "Times New Roman", 12.5)
    para(d, "AFFIDAVIT", bold=True, size=15, align="c", after=10)
    para(d, "I, {{Full name}}, son / daughter / wife of {{Father's or husband's name}}, CNIC No. {{CNIC number}}, "
            "resident of {{Address}}, do hereby solemnly affirm and declare as under:", align="j", after=8)
    for i, pt in enumerate(points, 1):
        para(d, f"{i}. {pt}", align="j", after=6)
    para(d, "")
    signature_block(d, "DEPONENT")
    para(d, "VERIFICATION", bold=True, align="c", before=14, after=6)
    para(d, "Verified on oath at {{City}} on {{Date}} that the contents of the above affidavit are true and correct to the best "
            "of my knowledge and belief and nothing has been concealed therein.", align="j")
    para(d, "DEPONENT", bold=True, align="r", before=24)
    save(d, "Affidavits (stamp paper)", tid, title, desc + " Printed on stamp paper; signed before an oath commissioner.",
         "stamp", tags="affidavit halafnama stamp")


# ---------------------------------------------------------------- court (advocates)

def build_court():
    folder = "Court and advocates"
    d = new_doc("legal", "Times New Roman", 12.5)
    para(d, "IN THE COURT OF {{Court name}}, {{City}}", bold=True, align="c")
    para(d, "{{Case title}}   versus   {{Opposite party}}", align="c")
    para(d, "Case No. {{Case number}} of {{Year}}", align="c", after=10)
    para(d, "VAKALATNAMA", bold=True, size=15, align="c", after=10)
    para(d, "I / We, {{Client name}}, {{Client status in case}}, do hereby appoint and retain {{Advocate name}}, Advocate "
            "{{Bar}}, to appear, plead and act for me / us in the above case, and to do all lawful acts in it, including to file and "
            "withdraw documents, compromise, appoint another advocate, receive money and give receipts on my / our behalf.", align="j")
    para(d, "I / We agree to ratify all acts done by the said advocate in the above case. The advocate is not bound to appear "
            "unless the agreed fee is paid. If the case is called in my / our absence, the advocate shall not be held responsible.", align="j")
    para(d, "Dated: {{Date}}", before=10)
    signature_block(d, "Signature of client", "Accepted: Advocate", ("Name: {{Client name}}", "CNIC: {{CNIC number}}"))
    para(d, "Bar printed forms may be required by some courts; check with the bar room.", italic=True, size=9, before=14)
    save(d, folder, "court-vakalatnama", "Vakalatnama (general)", "Appointment of an advocate in a case. Some bars require their own printed form.",
         "legal", tags="vakalatnama court advocate")

    d = new_doc("legal", "Times New Roman", 12.5)
    para(d, "IN THE COURT OF {{Court name}}, {{City}}", bold=True, align="c")
    para(d, "{{Case title}}   versus   {{Opposite party}}   ·   Case No. {{Case number}}", align="c", after=12)
    para(d, "APPLICATION FOR GRANT OF CERTIFIED COPIES", bold=True, align="c", after=10)
    para(d, "Respectfully sheweth:", after=6)
    para(d, "1. That the applicant is {{Applicant status}} in the above case.", align="j")
    para(d, "2. That certified copies of the following are required for {{Purpose}}:", align="j")
    grid(d, ["Document", "Date", "Pages"], 3)
    para(d, "It is therefore prayed that certified copies of the above documents may kindly be issued to the applicant.", align="j")
    signature_block(d, "Applicant", "Through counsel", ("Name: {{Applicant name}}", "Date: {{Date}}"))
    save(d, folder, "court-certified-copies", "Application for certified copies", "Request to the copying branch for certified copies.", "legal",
         tags="court certified copy nakal")

    d = new_doc("legal", "Times New Roman", 12.5)
    para(d, "IN THE COURT OF {{Court name}}, {{City}}", bold=True, align="c")
    para(d, "{{Case title}}   versus   {{Opposite party}}   ·   Case No. {{Case number}}", align="c", after=12)
    para(d, "APPLICATION FOR ADJOURNMENT", bold=True, align="c", after=10)
    para(d, "Respectfully sheweth:", after=6)
    para(d, "1. That the above case is fixed for {{Hearing date}} for {{Stage of case}}.", align="j")
    para(d, "2. That the applicant / counsel cannot appear on that date because {{Reason}}.", align="j")
    para(d, "3. That the adjournment is not sought to delay the proceedings.", align="j")
    para(d, "It is therefore prayed that the case may kindly be adjourned to a date convenient to the Honourable Court.", align="j")
    signature_block(d, "Applicant / Counsel", None, ("Name: {{Applicant name}}", "Date: {{Date}}"))
    save(d, folder, "court-adjournment", "Application for adjournment", "Request for a new hearing date.", "legal", tags="court adjournment")

    for tid, title, desc, body in (
        ("poa-general", "General power of attorney", "Lets a trusted person act for the customer in general matters.",
         ["I, {{Full name}}, son / daughter / wife of {{Father's or husband's name}}, CNIC No. {{CNIC number}}, resident of {{Address}}, "
          "do hereby appoint {{Attorney name}}, son / daughter of {{Attorney father's name}}, CNIC No. {{Attorney CNIC}}, resident of "
          "{{Attorney address}}, as my lawful attorney to do the following acts in my name and on my behalf:",
          "1. To appear before any office, bank, court or authority in connection with {{Matters}}.",
          "2. To sign, file and receive applications, documents and receipts for the above matters.",
          "3. To engage an advocate and to do all lawful acts needed for the above matters.",
          "I shall ratify whatever my attorney lawfully does under this power of attorney. This power of attorney may be revoked by me at any time."]),
        ("poa-special", "Special power of attorney", "For one named matter, such as a property, a vehicle or a bank account.",
         ["I, {{Full name}}, son / daughter / wife of {{Father's or husband's name}}, CNIC No. {{CNIC number}}, resident of {{Address}}, "
          "do hereby appoint {{Attorney name}}, CNIC No. {{Attorney CNIC}}, as my special attorney for the following matter only:",
          "{{Description of the matter, property or vehicle}}",
          "My attorney may sign the documents, appear before the concerned office and complete the formalities for this matter only. "
          "I shall ratify the acts my attorney lawfully does for it."]),
        ("bond-surety", "Surety bond", "Surety for bail or for an employee, student or tenant.",
         ["I, {{Surety name}}, son of {{Surety father's name}}, CNIC No. {{Surety CNIC}}, resident of {{Surety address}}, do hereby stand surety "
          "for {{Person name}}, son / daughter of {{Person father's name}}, in the sum of Rs {{Amount}} ({{Amount in words}}).",
          "I undertake that the said person shall {{Condition}}, and in case of default I shall be liable to pay the above sum.",
          "My property / income for this surety: {{Surety property or income}}."]),
        ("bond-indemnity", "Indemnity bond", "Promise to make good any loss, for duplicate documents or refunds.",
         ["I, {{Full name}}, son / daughter / wife of {{Father's or husband's name}}, CNIC No. {{CNIC number}}, resident of {{Address}}, "
          "do hereby undertake to {{Organisation}} as follows:",
          "1. That I have applied for {{What is applied for}}.",
          "2. That if any loss or claim arises to {{Organisation}} because of this, I shall make it good in full.",
          "3. That I shall return the original {{Document}} if it is found later."]),
    ):
        d = new_doc("stamp", "Times New Roman", 12.5)
        para(d, title.upper(), bold=True, size=14, align="c", after=10)
        for b in body:
            para(d, b, align="j", after=6)
        para(d, "Signed at {{City}} on {{Date}}.", before=8)
        signature_block(d, "Executant", "Witnesses: 1. ________  2. ________")
        save(d, folder, tid, title, desc + " Printed on stamp paper.", "stamp", tags="court stamp poa bond")

    d = new_doc("legal", "Times New Roman", 12.5)
    para(d, "LEGAL NOTICE", bold=True, size=15, align="c", after=8)
    para(d, "Through registered post / courier", italic=True, align="c", after=10)
    para(d, "To: {{Recipient name}}, {{Recipient address}}")
    para(d, "Subject: {{Subject}}", bold=True, before=6)
    para(d, "Under instructions from and on behalf of my client {{Client name}}, resident of {{Client address}}, I serve you with this notice:", align="j", before=6)
    for i in range(1, 4):
        para(d, f"{i}. {{{{Fact {i}}}}}", align="j")
    para(d, "You are hereby called upon to {{Demand}} within {{Days}} days of receiving this notice, failing which my client shall take legal "
            "action against you at your risk and cost.", align="j")
    para(d, "{{Advocate name}}, Advocate · {{Advocate address and phone}} · {{Date}}", before=14)
    save(d, folder, "court-legal-notice", "Legal notice", "Notice from an advocate before a case.", "legal", tags="legal notice")


# ---------------------------------------------------------------- agreements

def build_agreements():
    folder = "Agreements (stamp paper)"
    for tid, title, desc, parties, clauses in (
        ("agr-house-rent", "Rent agreement: house", "Tenancy of a house or flat.",
         ("Owner (landlord)", "Tenant"),
         ["The landlord lets the house at {{Property address}} to the tenant from {{Start date}} for {{Months}} months.",
          "Monthly rent is Rs {{Monthly rent}}, payable in advance by the {{Rent due day}} of each month.",
          "The tenant has paid a security deposit of Rs {{Security deposit}}, refundable at the end after deductions for damage or unpaid bills.",
          "Electricity, gas and water bills during the tenancy shall be paid by the tenant.",
          "The tenant shall not sublet the house or use it for any unlawful purpose.",
          "Either party may end this agreement with {{Notice months}} month(s) written notice.",
          "The rent shall increase by {{Yearly increase}} % on renewal.",
          "The tenant shall get police verification of tenancy done within the required time."]),
        ("agr-shop-rent", "Rent agreement: shop", "Tenancy of a shop or office.",
         ("Owner (landlord)", "Tenant"),
         ["The landlord lets shop / office No. {{Shop number}} at {{Property address}} to the tenant from {{Start date}} for {{Months}} months for the business of {{Business}}.",
          "Monthly rent is Rs {{Monthly rent}}; advance / security of Rs {{Security deposit}} has been paid.",
          "Bills, taxes of the business and minor repairs are the tenant's responsibility; structural repairs are the landlord's.",
          "The tenant shall not change the structure or sublet without the landlord's written permission.",
          "Either party may end this agreement with {{Notice months}} month(s) written notice."]),
        ("agr-vehicle-sale", "Sale agreement: vehicle", "Sale of a car or motorcycle.",
         ("Seller", "Buyer"),
         ["The seller has sold vehicle {{Make and model}}, registration No. {{Registration number}}, engine No. {{Engine number}}, chassis No. {{Chassis number}}, to the buyer.",
          "The price is Rs {{Price}} ({{Price in words}}), received by the seller in full / as follows: {{Payment details}}.",
          "Possession was handed over on {{Date and time of handover}} with the original registration book / card, file and keys.",
          "All challans, taxes and liabilities up to the handover belong to the seller; after it, to the buyer.",
          "The seller shall give the biometric verification and documents needed for transfer within {{Days}} days."]),
        ("agr-bayana", "Agreement to sell (bayana)", "Earnest money for the sale of a property.",
         ("Seller", "Buyer"),
         ["The seller agrees to sell {{Property description}} to the buyer for Rs {{Total price}}.",
          "The buyer has paid Rs {{Earnest money}} as earnest money (bayana); the balance Rs {{Balance}} shall be paid by {{Final date}}.",
          "The seller shall execute the sale deed / transfer on payment of the balance.",
          "If the buyer fails, the earnest money is forfeited; if the seller fails, the seller returns double the earnest money.",
          "The seller confirms the property is free of any loan, dispute or claim."]),
        ("agr-partnership", "Partnership deed (simple)", "Two or more partners in a small business.",
         ("First partner", "Second partner"),
         ["The partners shall carry on the business of {{Business}} under the name {{Firm name}} at {{Business address}} from {{Start date}}.",
          "Capital: first partner Rs {{Capital 1}}, second partner Rs {{Capital 2}}.",
          "Profit and loss shall be shared {{Share 1}} % and {{Share 2}} %.",
          "Accounts shall be kept at the business and closed every {{Accounting period}}.",
          "A partner leaving shall give {{Notice months}} month(s) notice; accounts shall be settled on the date of leaving."]),
    ):
        d = new_doc("stamp", "Times New Roman", 12)
        para(d, title.upper(), bold=True, size=14, align="c", after=8)
        para(d, f"This agreement is made at {{{{City}}}} on {{{{Date}}}} between:", after=6)
        para(d, f"{{{{{parties[0]} name}}}}, son / daughter of {{{{{parties[0]} father's name}}}}, CNIC No. {{{{{parties[0]} CNIC}}}}, "
                f"resident of {{{{{parties[0]} address}}}} (the {parties[0].split(' ')[0].lower()}); and", align="j")
        para(d, f"{{{{{parties[1]} name}}}}, son / daughter of {{{{{parties[1]} father's name}}}}, CNIC No. {{{{{parties[1]} CNIC}}}}, "
                f"resident of {{{{{parties[1]} address}}}} (the {parties[1].split(' ')[0].lower()}).", align="j", after=8)
        para(d, "The parties agree as follows:", bold=True)
        for i, c in enumerate(clauses, 1):
            para(d, f"{i}. {c}", align="j")
        t = d.add_table(rows=2, cols=2)
        borders(t, 0)
        for i, who in enumerate(parties):
            t.rows[0].cells[i].paragraphs[0].add_run(f"\n\n____________________\n{who}").bold = True
        for i in range(2):
            t.rows[1].cells[i].paragraphs[0].add_run(f"\n\nWitness {i + 1}: {{{{Witness {i + 1} name}}}}\nCNIC: {{{{Witness {i + 1} CNIC}}}}")
        save(d, folder, tid, title, desc + " Printed on stamp paper.", "stamp", tags="agreement stamp")


# ---------------------------------------------------------------- applications and letters

def letter(folder, tid, title, desc, to, subject, body, sign=("Yours obediently,", "{{Full name}}"), extra=None, tags=""):
    d = new_doc("letter", "Calibri", 12)
    para(d, "Date: {{Date}}", align="r", after=10)
    para(d, "To,", after=0)
    for line in to:
        para(d, line, after=0)
    para(d, "")
    para(d, f"Subject: {subject}", bold=True, after=8)
    para(d, "Respected Sir / Madam,", after=8)
    for b in body:
        para(d, b, align="j", after=8)
    if extra:
        extra(d)
    para(d, sign[0], before=10, after=24)
    for s in sign[1:]:
        para(d, s, after=0)
    save(d, folder, tid, title, desc, "letter", tags=tags)


def build_letters():
    A = "Applications"
    letter(A, "app-leave-school", "Leave application: school / college", "Student leave for illness or a family matter.",
           ["The Principal / Head Teacher,", "{{School or college name}},", "{{City}}."], "Application for leave",
           ["With due respect, I beg to state that I could not attend school / college from {{From date}} to {{To date}} because {{Reason}}.",
            "Kindly grant me leave for {{Number of days}} days. I shall be very thankful to you."],
           ("Yours obediently,", "{{Student name}}", "Class: {{Class and section}}", "Roll No.: {{Roll number}}"), tags="leave application school darkhwast")
    letter(A, "app-leave-office", "Leave application: office", "Casual, sick or annual leave at work.",
           ["The {{Officer designation}},", "{{Office or company}},", "{{City}}."], "Request for {{Leave type}} leave",
           ["I request {{Leave type}} leave for {{Number of days}} days from {{From date}} to {{To date}} because {{Reason}}.",
            "My work will be looked after by {{Colleague name}} during this time. I shall be grateful for your approval."],
           ("Yours faithfully,", "{{Full name}}", "{{Designation}}", "Employee No.: {{Employee number}}"), tags="leave office")
    letter(A, "app-job", "Job application / cover letter", "Covering letter sent with a CV.",
           ["The {{Hiring officer designation}},", "{{Organisation}},", "{{City}}."], "Application for the post of {{Post}}",
           ["With reference to your advertisement in {{Newspaper or website}} dated {{Advert date}}, I offer myself for the post of {{Post}}.",
            "I have {{Qualification}} and {{Years of experience}} years of experience in {{Field}}. My CV and copies of documents are attached.",
            "I hope you will give me a chance to serve your organisation."],
           ("Yours faithfully,", "{{Full name}}", "{{Mobile}}", "{{Address}}"), tags="job application cover letter")
    letter(A, "app-fee-concession", "Fee concession application", "Request for reduced fee for a student.",
           ["The Principal,", "{{School or college name}},", "{{City}}."], "Application for fee concession",
           ["I am a student of class {{Class}} in your institution. My father / guardian is a {{Guardian occupation}} with a monthly income of Rs {{Monthly income}}.",
            "He cannot pay my full fee. Kindly grant me a fee concession so that I can continue my studies."],
           ("Yours obediently,", "{{Student name}}", "Class: {{Class}}, Roll No. {{Roll number}}"), tags="fee concession")
    letter(A, "app-slc", "School leaving certificate request", "Request for a school leaving / character certificate.",
           ["The Principal / Head Teacher,", "{{School name}},", "{{City}}."], "Issue of school leaving certificate",
           ["I was a student of class {{Class}} in your school, admission No. {{Admission number}}. I have {{Reason for leaving}}.",
            "Kindly issue my school leaving certificate and character certificate. All dues have been cleared."],
           ("Yours obediently,", "{{Student name}}", "Father's name: {{Father's name}}"), tags="slc leaving certificate")
    letter(A, "app-bank-statement", "Bank statement / account request", "Request to a bank branch manager.",
           ["The Branch Manager,", "{{Bank name}},", "{{Branch}}, {{City}}."], "{{Request}}",
           ["I hold account No. {{Account number}} in your branch in the name of {{Account title}}.",
            "Kindly {{Request details}}. I shall be thankful."],
           ("Yours faithfully,", "{{Full name}}", "CNIC: {{CNIC number}}", "{{Mobile}}"), tags="bank")
    letter(A, "app-bill-correction", "Electricity / gas bill correction", "Complaint about a wrong or excessive bill.",
           ["The SDO / Customer Services Officer,", "{{Company: K-Electric, HESCO, SEPCO, MEPCO, SNGPL, SSGC…}},", "{{Sub-division}}, {{City}}."],
           "Correction of bill, reference No. {{Reference number}}",
           ["My bill for {{Month}} shows {{Units or amount charged}}, whereas the meter reading is {{Actual reading}}. The bill appears to be wrong.",
            "Kindly check the meter and correct the bill. A copy of the bill and a photo of the meter are attached."],
           ("Yours faithfully,", "{{Consumer name}}", "{{Address}}", "{{Mobile}}"), tags="bill correction wapda")
    letter(A, "app-sho", "Application to SHO (police)", "Report of an incident to the police station.",
           ["The SHO,", "Police Station {{Police station}},", "{{City}}."], "{{Subject}}",
           ["I, {{Full name}}, resident of {{Address}}, state that on {{Date of incident}} at about {{Time}}, {{What happened}}.",
            "Kindly take legal action. I am ready to cooperate in the inquiry."],
           ("Yours faithfully,", "{{Full name}}", "CNIC: {{CNIC number}}", "{{Mobile}}"), tags="police sho complaint fir")
    letter(A, "app-noc", "NOC request", "Request for a no objection certificate.",
           ["The {{Officer designation}},", "{{Office or company}},", "{{City}}."], "Request for NOC for {{Purpose}}",
           ["I am working as {{Designation}} in your office since {{Since date}}. I want to {{Purpose details}}.",
            "Kindly issue a no objection certificate for this purpose."],
           ("Yours faithfully,", "{{Full name}}", "{{Designation}}"), tags="noc")
    letter(A, "app-character-cert", "Character certificate request", "Request to a gazetted officer or institution.",
           ["The {{Officer designation}},", "{{Office}},", "{{City}}."], "Request for character certificate",
           ["I need a character certificate for {{Purpose}}. I am a resident of {{Address}} and known to you.",
            "Kindly issue the certificate. Copies of my CNIC and documents are attached."],
           ("Yours obediently,", "{{Full name}}", "CNIC: {{CNIC number}}"), tags="character certificate")

    L = "Letters"
    letter(L, "ltr-authority", "Authority letter", "Lets someone collect a document or parcel for the customer.",
           ["The {{Officer designation}},", "{{Office or bank}},", "{{City}}."], "Authority letter",
           ["I, {{Full name}}, CNIC No. {{CNIC number}}, authorise {{Authorised person}}, CNIC No. {{Authorised person CNIC}}, to {{Task}} on my behalf.",
            "Please treat this letter as my authority. Copies of both CNICs are attached."],
           ("Yours faithfully,", "{{Full name}}", "{{Mobile}}"), tags="authority letter")
    letter(L, "ltr-resignation", "Resignation letter", "Resignation from a job with notice.",
           ["The {{Officer designation}},", "{{Company}},", "{{City}}."], "Resignation",
           ["I hereby resign from the post of {{Designation}} with effect from {{Last working day}}, giving {{Notice period}} notice.",
            "I thank you for the support during my service. Kindly settle my dues and issue an experience certificate."],
           ("Yours faithfully,", "{{Full name}}", "Employee No.: {{Employee number}}"), tags="resignation")
    letter(L, "ltr-undertaking", "Undertaking (plain paper)", "A written promise to an office or school.",
           ["The {{Officer designation}},", "{{Office or institution}},", "{{City}}."], "Undertaking",
           ["I, {{Full name}}, CNIC No. {{CNIC number}}, undertake that {{Undertaking}}.",
            "If I fail to do so, {{Consequence}}."], ("", "{{Full name}}", "Signature: ____________", "Date: {{Date}}"), tags="undertaking")


# ---------------------------------------------------------------- certificates (on letterhead)

def build_certificates():
    F = "Certificates"
    for tid, title, desc, body in (
        ("cert-character", "Character certificate", "Issued by a school, office or gazetted officer.",
         "It is certified that {{Full name}}, son / daughter of {{Father's name}}, CNIC / B-Form No. {{CNIC number}}, is known to me for "
         "the last {{Years known}} years. He / she bears a good moral character and, to the best of my knowledge, has not taken part "
         "in any activity against the state. I wish him / her success in life."),
        ("cert-experience", "Experience certificate", "Issued by an employer.",
         "This is to certify that {{Full name}}, son / daughter of {{Father's name}}, worked with {{Organisation}} as {{Designation}} from "
         "{{From date}} to {{To date}}. During this period we found him / her {{Qualities}}. His / her duties included {{Duties}}. "
         "We wish him / her success in future."),
        ("cert-salary", "Salary certificate", "Salary statement for a bank, embassy or school.",
         "This is to certify that {{Full name}}, CNIC No. {{CNIC number}}, is working with {{Organisation}} as {{Designation}} since {{Joining date}}. "
         "His / her gross monthly salary is Rs {{Gross salary}} and net salary is Rs {{Net salary}}. This certificate is issued on his / her request for {{Purpose}}."),
        ("cert-appreciation", "Certificate of appreciation", "For students, staff or event participants.",
         "This certificate is awarded to {{Full name}} in appreciation of {{Achievement}} at {{Event or institution}} on {{Event date}}."),
        ("cert-internship", "Internship certificate", "For interns and trainees.",
         "This is to certify that {{Full name}}, student of {{Degree}} at {{University}}, completed an internship at {{Organisation}} in the "
         "{{Department}} department from {{From date}} to {{To date}}. During the internship he / she worked on {{Work done}}."),
    ):
        landscape = tid == "cert-appreciation"
        d = new_doc("a4", "Cambria", 13)
        if landscape:
            s = d.sections[0]
            s.page_width, s.page_height = s.page_height, s.page_width
        para(d, "{{Organisation}}", bold=True, size=18, align="c", after=0)
        para(d, "{{Organisation address and phone}}", size=10, align="c", after=14)
        para(d, "Ref: {{Reference number}}" + "\t" * 6 + "Date: {{Date}}", size=10, after=16)
        para(d, title.upper(), bold=True, size=16, align="c", after=14)
        para(d, body, align="j", after=30)
        para(d, "____________________", align="r", after=0)
        para(d, "{{Signing officer name}}", bold=True, align="r", after=0)
        para(d, "{{Signing officer designation}}", align="r", after=0)
        para(d, "(Stamp)", italic=True, size=10, align="r")
        save(d, F, tid, title, desc + " Use the certificate header for the institution's name and logos.", "a4", tags="certificate")


# ---------------------------------------------------------------- Excel sheets

THIN = Side(style="thin", color="999999")
BOX = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)


def sheet(tid, title, desc, headers, rows, widths, formula=None, top=None, landscape=False, totals=None):
    wb = Workbook()
    ws = wb.active
    ws.title = "".join(ch for ch in title if ch not in "/\\?*[]:")[:28]
    r = 1
    ws.cell(r, 1, "{{Organisation or shop name}}").font = Font(size=15, bold=True)
    r += 1
    ws.cell(r, 1, title).font = Font(size=12, bold=True, color="1F4E79")
    r += 1
    for k, v in (top or []):
        ws.cell(r, 1, k).font = Font(bold=True)
        ws.cell(r, 2, v)
        r += 1
    r += 1
    head = r
    for i, h in enumerate(headers, 1):
        c = ws.cell(r, i, h)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="1F4E79")
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = BOX
    for n in range(rows):
        r += 1
        for i in range(1, len(headers) + 1):
            ws.cell(r, i).border = BOX
        if formula:
            for col, f in formula.items():
                ws.cell(r, col, "=" + f.format(r=r))
    if totals:
        r += 1
        ws.cell(r, 1, "Total").font = Font(bold=True)
        for col in totals:
            letter_ = ws.cell(head, col).column_letter
            c = ws.cell(r, col, f"=SUM({letter_}{head + 1}:{letter_}{r - 1})")
            c.font = Font(bold=True)
            c.border = BOX
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[ws.cell(1, i).column_letter].width = w
    ws.freeze_panes = ws.cell(head + 1, 1)
    ws.print_options.gridLines = False
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.orientation = "landscape" if landscape else "portrait"
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    path = OUT / "Business and school sheets" / f"{tid}.xlsx"
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    INDEX.append({"id": tid, "folder": "Business and school sheets", "title": title, "description": desc, "kind": "xlsx",
                  "file": f"Business and school sheets/{tid}.xlsx", "paper": "A4", "layout": "a4", "tags": "excel sheet", "version": 1})


def build_sheets():
    sheet("xl-invoice", "Invoice", "Bill with quantity × rate and total.", ["S.No", "Description", "Qty", "Rate (Rs)", "Amount (Rs)"], 15,
          [7, 44, 9, 13, 15], {5: "IF(C{r}*D{r}=0,\"\",C{r}*D{r})"},
          [("Invoice No.", "{{Invoice number}}"), ("Date", "{{Date}}"), ("Bill to", "{{Customer name}}")], totals=[5])
    sheet("xl-quotation", "Quotation", "Price offer for a school, office or client.", ["S.No", "Item / service", "Qty", "Rate (Rs)", "Amount (Rs)"], 15,
          [7, 44, 9, 13, 15], {5: "IF(C{r}*D{r}=0,\"\",C{r}*D{r})"},
          [("Quotation No.", "{{Quotation number}}"), ("Date", "{{Date}}"), ("To", "{{Client name}}"), ("Valid until", "{{Valid until}}")], totals=[5])
    sheet("xl-cash-memo", "Cash memo", "Small receipt for a sale.", ["Item", "Qty", "Rate", "Amount"], 10, [36, 8, 10, 12],
          {4: "IF(B{r}*C{r}=0,\"\",B{r}*C{r})"}, [("Memo No.", "{{Memo number}}"), ("Date", "{{Date}}"), ("Customer", "{{Customer name}}")], totals=[4])
    sheet("xl-expenses", "Monthly expenses", "Household or shop expenses by day.", ["Date", "Expense", "Category", "Paid by", "Amount (Rs)"], 31,
          [12, 34, 16, 14, 14], top=[("Month", "{{Month and year}}")], totals=[5])
    sheet("xl-attendance", "Attendance register", "Monthly attendance for a class or staff (P / A / L).", ["No.", "Name"] + [str(i) for i in range(1, 32)] + ["Present"], 40,
          [5, 24] + [3.4] * 31 + [8], {34: "COUNTIF(C{r}:AG{r},\"P\")"}, [("Class / department", "{{Class or department}}"), ("Month", "{{Month and year}}")], landscape=True)
    sheet("xl-result", "Result / marks sheet", "Marks of each student, total and percentage.",
          ["Roll No.", "Name", "{{Subject 1}}", "{{Subject 2}}", "{{Subject 3}}", "{{Subject 4}}", "{{Subject 5}}", "Total", "%"], 40,
          [9, 24, 10, 10, 10, 10, 10, 9, 8], {8: "IF(COUNT(C{r}:G{r})=0,\"\",SUM(C{r}:G{r}))", 9: "IF(H{r}=\"\",\"\",ROUND(H{r}/{{{{Total marks}}}}*100,1))"},
          [("Class", "{{Class and section}}"), ("Exam", "{{Exam name}}"), ("Total marks", "{{Total marks}}")], landscape=True)
    sheet("xl-fee-register", "Fee register", "Fee received from each student each month.",
          ["Roll No.", "Name", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec", "Total"], 40,
          [9, 22] + [8] * 12 + [10], {15: "IF(COUNT(C{r}:N{r})=0,\"\",SUM(C{r}:N{r}))"}, [("Class", "{{Class}}"), ("Year", "{{Year}}")], landscape=True, totals=list(range(3, 16)))
    sheet("xl-salary", "Salary sheet", "Monthly salaries with deductions.",
          ["No.", "Name", "Designation", "Basic", "Allowances", "Deductions", "Net pay", "Signature"], 20,
          [5, 22, 16, 11, 11, 11, 11, 14], {7: "IF(COUNT(D{r}:F{r})=0,\"\",D{r}+E{r}-F{r})"}, [("Month", "{{Month and year}}")], landscape=True, totals=[4, 5, 6, 7])


def main():
    for s in CV_STYLES:
        build_cv(*s)
    for a in AFFIDAVITS:
        build_affidavit(*a)
    build_court()
    build_agreements()
    build_letters()
    build_certificates()
    build_sheets()
    (OUT / "index.json").write_text(json.dumps({"version": 1, "templates": INDEX}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(len(INDEX), "templates")


if __name__ == "__main__":
    main()
