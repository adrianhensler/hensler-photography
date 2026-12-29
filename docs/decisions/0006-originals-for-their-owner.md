# 0006 — Originals are kept untouched and only their owner can download them

- **Date:** 2026-12-29
- **Status:** accepted
- **PR:** #104

## Context
The site should feel like a safe and secure backup for the photographers using it. Originals were downloadable by anyone, including whatever the camera embedded, regardless of the EXIF sharing setting.

## Decision
Stored originals are never modified: no stripping, re-encoding or rewriting. Only the signed-in photographer who uploaded a photo can download its original; other accounts, admins included, cannot. Visitors get the WebP variants, up to full resolution, which carry no camera metadata.

## Consequences
- What a photographer downloads is byte-for-byte what they uploaded. Stored names hold the start of the upload's SHA-256, so this can be checked.
- Privacy measures belong in what is served, never in the stored file.
- Links to an original's address stop working for visitors. No page uses them.
- A photo without any variants would show no image to visitors. None exist today.
