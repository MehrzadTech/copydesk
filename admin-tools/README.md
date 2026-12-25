# Admin tools (Mehrzad Technologies only)

Never give this folder to a shop and never put `keys/` in the installer.

```
pip install cryptography
python licence_tool.py init-keys --key-id mt-2027          # once; keep keys/ offline and backed up
python licence_tool.py issue --key-id mt-2027 --machine ABCD-EFGH-IJKL-MNOP \
    --shop-id JCB-0001 --shop-name "Shop name" --plan counter --months 12
python licence_tool.py issue ... --plan trial --days 14     # free trial
python licence_tool.py verify licence-JCB-0001-20271225.mzl
python licence_tool.py sign-pack --key-id mt-2027 --catalog catalog.db --version 2027.01
```

`issue` prints a licence code (CDL1-…) that the shop can paste from WhatsApp, writes the
`.mzl` file, and appends a line to `licence-register.csv`. Plans: `id_desk`, `counter`, `pro`,
`trial`. `init-keys` adds the public key to `desktop/app/licence/issuer_keys.json`; rebuild the
app after that so it trusts the key.
