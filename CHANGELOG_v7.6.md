# tutor Chatbot v7.6

## Device-bound local users

- Added separate Device ID and Chatbot ID concepts.
- Each person on one enrolled computer can create a unique `TCB-XXXX-XXXX-XXXX-XXXX` Chatbot ID.
- Chatbot IDs are derived from the bound Device ID, a random profile UUID and the private device secret.
- Added 6–12 digit PIN sign-in with PBKDF2-HMAC-SHA256 hashing and constant-time comparison.
- Added a one-time recovery code for local PIN reset.
- Added support for up to 20 local users on one computer.
- Added signed profile records so edited or copied profiles are rejected.
- Optional email and phone values remain local one-way hashes and are clearly marked as unverified offline contacts.
- No OpenAI API, paid SMS service or paid email API is required.
