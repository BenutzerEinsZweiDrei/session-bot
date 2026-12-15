## Summary

<!-- What does this change do, and why? -->

## Verification

- [ ] `python -m unittest discover -s tests` passes
- [ ] `python -m ruff check --select E9,F .` passes
- [ ] `python scripts/check_repo_hygiene.py` passes
- [ ] `npm run check` passes in `session-sidecar/` (if the sidecar changed)
- [ ] Documentation updated (README / `docs/` / `CHANGELOG.md`) if behaviour changed

**How was this verified?** Offline tests only / manual on Termux / live test (attach log, redact secrets)

## Security and privacy

- [ ] No secrets, recovery phrases, tokens, session IDs of real accounts, databases or logs are included
- [ ] No new logging of message text or full session IDs
- [ ] No new network access in tests

## Notes for reviewers
