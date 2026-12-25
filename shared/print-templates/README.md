# Print templates

`forms/*.json` is the starter forms library (25 templates in English, Urdu and Sindhi), loaded
into catalog.db on first run and shipped in signed update packs afterwards.

Rules for adding a template:
* Plain, neutral layout written by Mehrzad Technologies. No official crests, logos,
  letterheads or certificate look-alikes.
* Affidavits are text only and say that the deponent signs before an oath commissioner.
* Official forms (boards, universities, government) are not redrawn: keep the issuer's own
  file with its source address and check date, as the plan describes.
* Body syntax: `# ` starts a centred heading, `{key}` is a blank from `fields`.
