# tutor Chatbot v7.3 changes

- PDF upload and per-chat selection limit increased to 3 files / 25 MB combined.
## Subjects
- IGCSE, AS Level and A Level Mathematics, Physics, Chemistry and Biology.
- Biology is a first-class subject with local calculators for magnification, percentage change, rates, cardiac output, capture-recapture, Hardy-Weinberg, chi-squared, water potential, Q10 and surface-area-to-volume ratio.

## Solver repairs
- Physics formula selection distinguishes resultant force, Hooke's law, centripetal force, weight, moments, energy, momentum, waves, electricity, thermal physics and fields.
- Quantity parsing handles common SI units and conversions, including cm to m.
- Results containing unresolved variables are rejected instead of being labelled as final answers.
- Chemistry adds or repairs moles, mass, molar mass, concentration, particles, gas volume at RTP, ideal-gas calculations, percentage yield, pH and calorimetry.
- Calorimetry recognises wording such as temperature rises, falls or changes by a stated amount.

## Context and privacy
- Recent chat turns are stored locally per chat and used for short follow-up questions.
- Selected PDF text is ranked against the current question before use.
- Direct web access to local_data, uploaded PDFs, source files, the practice database and directory listings is blocked.
- Uploaded PDFs and study handbooks are served only through authenticated API routes.

## Search
- Four permission-based searches per chat.
- Configurable fallback order: self-hosted SearXNG, DuckDuckGo HTML and Wikipedia MediaWiki API.
- When system DNS fails, HTTPS requests can resolve through Google Public DNS or Cloudflare DNS-over-HTTPS while preserving TLS hostname verification.
- Qwen hosted web search is not bundled because its official service requires an API key.

## 75 MB study pack
- 290,000 original generated practice questions with worked solutions.
- Four original revision handbooks, four HTML quick-reference pages, topic guides and formula registry.
- Approximately 73.3 MB database / roughly 75 MB total learning pack.
- No third-party textbooks or exam papers are included.

## Laptop calibration
Tuned for a low-power dual-core Intel Celeron N4020-class Windows laptop with 4 GB RAM:
- study database is lazy-loaded and read-only;
- SQLite cache is capped at 4 MB and whole-file memory mapping is disabled;
- indexed random selection avoids sorting all 290,000 rows;
- server concurrency is capped at four request workers;
- PDF text context is capped at 80,000 characters per question;
- launch scripts disable Python bytecode cache generation.
