# tutor Chatbot v7.7

A local, offline-first tutor for **IGCSE, AS Level and A Level Mathematics, Physics, Chemistry and Biology**. It runs in a normal browser while calculations, chat memory and uploaded PDFs stay on the same Windows or macOS computer.

## Included

- Local symbolic mathematics with bundled SymPy
- Physics formula selection and unit parsing, including Hooke's law and centripetal force
- Chemistry calculators for equation balancing, molar mass, moles, concentration, particles, gas calculations, pH, yield and calorimetry
- Biology calculators for magnification, percentage change, rates, cardiac output, capture-recapture, Hardy-Weinberg, chi-squared, water potential, Q10 and surface-area-to-volume ratio
- 290,000 generated practice questions with worked solutions in a local SQLite database
- Four original revision handbooks and four lightweight HTML reference pages
- Local text-based PDF reading with relevant-passage selection
- Up to 8 live chats, each with separate history, selected PDFs, timer and search allowance
- Optional permission-based web search, limited to 4 searches per chat
- No OpenAI API, SMS API or paid search API required
- English and Burmese interface, with local Zawgyi normalisation support
- Three PDFs per upload batch or active chat selection, 25 MB combined, and a 1.5 GB local PDF-library limit

## Start on Windows

1. Copy the `tutor Chatbot` folder from the ISO or ZIP to Documents or Desktop.
2. Install Python 3 and enable **Add Python to PATH**.
3. Double-click `tutor Chatbot.bat` or `start.bat`.
4. Open `http://127.0.0.1:8765` if the browser does not open automatically.
5. Keep the command window open while using the tutor.

## Start on macOS

1. Copy the `tutor Chatbot` folder from the ISO or ZIP to Documents or Applications.
2. Right-click `tutor Chatbot.command` or `start.command`, choose **Open**, and confirm the first launch.
3. Keep Terminal open while using the tutor.

Terminal alternative:

```bash
cd "tutor Chatbot"
chmod +x "tutor Chatbot.command"
./"tutor Chatbot.command"
```


## Laptop performance profile

This build is calibrated for a dual-core Intel Celeron N4020-class Windows laptop with 4 GB RAM:

- the 75 MB study pack stays on disk and is queried in small batches;
- SQLite uses a 4 MB cache and avoids memory mapping the whole database;
- practice selection uses indexed row IDs instead of sorting all 290,000 rows;
- the local web server is capped at four request workers;
- PDF text context is capped at 80,000 characters per question;
- Python bytecode cache files are disabled by the launch scripts.

These defaults can be changed in `.env`, but increasing them is not recommended on this laptop.

## Local sign-in and Chatbot IDs

The first launch binds the installation to the computer and displays a Device ID. Each person who uses that computer can create a separate local profile. The app generates a unique Chatbot ID in the form `TCB-XXXX-XXXX-XXXX-XXXX`, derived from the bound Device ID, the device secret and a random user identity. Signing in requires that Chatbot ID and a 6–12 digit PIN on the same computer. Up to 20 local profiles are supported.

A one-time recovery code is shown when a profile is created. Save it somewhere private; it can reset the PIN locally. Optional email and phone values are normalised and stored only as one-way hashes in `local_data/profiles.json`. Offline mode does not prove ownership of those contacts and cannot send recovery messages. Real email or SMS verification would require a separately configured external provider.

The HTTP server binds to `127.0.0.1` by default. Only the web interface, icon, periodic-table data and original study pages are served as static files. `local_data`, uploaded PDFs, source files, the practice database and directory listings are blocked from direct web access. Uploaded PDFs are available only through authenticated API routes.

## Chat and PDF context

The browser sends recent chat turns and selected PDF IDs to the local server. The server stores up to 24 cleaned messages per chat in `local_data/chat_memory`. Short or referential questions such as “what about the same value?” include recent user turns. Text extracted from selected PDFs is split and ranked against the current question so the closest passages are included in local solving or shown as a grounded PDF answer.

Scanned image-only PDFs may not contain extractable text. Diagrams and complex tables may still require the learner to type the relevant values.

## Free web search and DNS fallback

Web search is off until the user grants permission for that chat and selects **Use 1 search for the next question**. The server enforces four searches per chat.

Provider order is configurable:

1. A self-hosted SearXNG instance, when `TUTOR_SEARXNG_URL` is set
2. DuckDuckGo's HTML results page
3. Wikipedia's no-key MediaWiki API

The app first uses the operating system's DNS. When hostname lookup fails and `TUTOR_DNS_FALLBACK=1`, it can bootstrap DNS-over-HTTPS through Google Public DNS (`8.8.8.8` / `8.8.4.4`) or Cloudflare (`1.1.1.1` / `1.0.0.1`) while keeping TLS hostname verification.

Qwen's official hosted web-search feature requires an Alibaba Cloud API key, so it is not included as a no-key provider. A locally run Qwen model can still be paired with a self-hosted SearXNG service outside this package.

Example `.env`:

```env
TUTOR_CHATBOT_HOST=127.0.0.1
TUTOR_CHATBOT_PORT=8765
TUTOR_DNS_FALLBACK=1
TUTOR_SEARCH_PROVIDERS=searxng,duckduckgo,wikipedia
TUTOR_SEARXNG_URL=http://127.0.0.1:8080
```

Leave `TUTOR_SEARXNG_URL` empty when SearXNG is not installed.

## Offline study pack

The `study_pack` directory is loaded lazily and does not occupy the full 1.5 GB storage limit in RAM. It contains:

- `practice_bank.sqlite3`: 290,000 generated questions and worked solutions (about 73 MB on disk)
- `topic_guides.json`: topic-level concepts, formulas and exam checks
- `formula_registry.json`: calculator relationships and wording aliases
- `pdfs/`: four original printable revision handbooks
- `pages/`: four quick-reference HTML pages

No copyrighted textbooks or exam papers are bundled.

## Limits

- 8 live chats
- 4 web searches per chat
- 3 PDFs per upload batch or active chat selection
- 25 MB combined upload or selection size
- 1.5 GB local uploaded-PDF storage
- 20,000 characters per question
- up to 24 saved chat messages per chat

## Important educational note

The tutor is not tied to one examination board. Formula conventions, constants, permitted methods, significant figures and required content can differ. Learners should compare answers with their current syllabus, teacher guidance and authorised course materials.


## Device binding and users (v7.6)

On first launch, the app securely enrolls itself to the current computer. It stores only one-way hashes of stable hardware identifiers in two local locations. An enrolled copy moved to another computer is locked before sign-in. The displayed Device ID identifies the computer. Each local user receives a separate Chatbot ID signed with the device secret. The server checks both the device binding and the user profile signature; it does not trust a typed identifier by itself.

This is an offline local lock, not tamper-proof digital-rights management. A brand-new, never-launched copy can enroll on the first device that opens it. Strong pre-download licensing requires a known target-device ID or a separate activation service.

## Copyright and licensing

Copyright © 2026 Thant Thu Ri Ya. All rights reserved.

Chatbot 7.7 and its original code, documentation and design are proprietary.
Third-party libraries are governed by their respective open-source licences.
See [LICENSE.md](LICENSE.md) and
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

Contact: [24.thant.thuriya@gmail.com](mailto:24.thant.thuriya@gmail.com).
