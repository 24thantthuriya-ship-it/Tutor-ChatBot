# tutor Chatbot v7.7 storage validation

## Requested change

- Hard local PDF/library storage increased from 1 GiB to **1.5 GiB**.
- Exact enforced maximum: **1,610,612,736 bytes** (1,536 MiB).
- Early cleanup reminder remains at **629,145,600 bytes** (600 MiB).
- Per-chat PDF limit remains 3 PDFs / 25 MiB combined.

## Updated components

- `server.py`: authoritative upload and storage API limit.
- `app.js`: browser fallback storage maximum.
- `index.html`: Library and Settings labels.
- `SELF_TEST.py`: regression assertion for the new maximum.
- `README.md`, `START_HERE.txt`, and `CHANGELOG_v7.7.md`.

## Validation completed

- Offline application self-test: PASS.
- Python AST syntax checks: PASS.
- JavaScript syntax (`node --check`): PASS.
- SQLite integrity: PASS (`ok`).
- Practice bank row count: 290,000.
- Storage API maximum: 1,610,612,736 bytes.
- Storage warning threshold: 629,145,600 bytes.
- ZIP integrity: tested after packaging.

The storage capacity refers to uploaded/stored local PDFs and library files. It does not reserve 1.5 GiB of RAM or disk space in advance.

- ISO 9660 volume label: `TUTOR_CHATBOT_77`.
- ISO root entries verified: `TUTOR77.ZIP`, `START.TXT`, `SHA256.TXT`, and `VALIDATE.MD`.
- Embedded ZIP byte-for-byte comparison: PASS.
- Embedded ZIP integrity and 1,106 archive entries: PASS.
