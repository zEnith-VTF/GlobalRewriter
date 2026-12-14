## Summary / Motivation

<!-- What problem does this solve? What changes for users or contributors? -->

## Linked issue

Closes #...

## Verification

<!-- Fill in the results. If a check does not apply, write N/A and explain why. -->

- `pytest -v -W error` — pass, fail and skip counts
- DPI and UI — Windows display scales, languages and screens checked
- Local packaging — PyInstaller build result and any impact on EXE size or dependencies

## Security & Privacy Checklist

- [ ] No plaintext credentials appear in code, configuration or examples.
- [ ] Logs and attached evidence redact secrets, selected text and model output.
- [ ] Temporary clipboard operations preserve the `Win+V` history exclusion.
- [ ] The change adds no unnecessary runtime dependencies.
- [ ] New UI strings have matching English and Simplified Chinese entries in `i18n.py`.
