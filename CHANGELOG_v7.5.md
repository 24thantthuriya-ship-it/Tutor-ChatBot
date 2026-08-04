# tutor Chatbot v7.5

## Device-bound sign-in

- First launch enrolls the installation to the actual machine.
- Future launches validate hashed hardware identifiers before authentication.
- Device binding is duplicated in the app data directory and the operating-system user-data directory.
- The login form no longer accepts a manually typed Computer ID.
- Random or mismatched IDs sent to the API are rejected.
- Copying an already-enrolled installation to another machine blocks sign-in.
- Raw UUIDs, serials and hardware values are never stored; only one-way hashes are kept.

## Important limitation

A completely unused copy can enroll on the first device that launches it. Preventing that requires pre-binding to a known device ID or an online activation service.
