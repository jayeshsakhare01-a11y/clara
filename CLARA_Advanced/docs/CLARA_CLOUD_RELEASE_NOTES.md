# CLARA v8 Cloud Beta release notes

## Added
- Public HTTPS cloud relay with account registration, login and server-side sessions.
- Per-account device pairing with one-time 10-minute codes and device revocation.
- Account-scoped command queues and result polling.
- Private Windows companion agent using outbound HTTPS only; users do not need router port forwarding.
- PWA account, pairing and device status interface.
- Render Blueprint using a persistent disk for the SQLite beta database.

## Safety and operating boundaries
- The cloud service does not execute Windows actions. Commands are executed only by the Windows agent paired to the signed-in account.
- Keep `.env` and `.clara_device.json` private. Anthropic API keys stay on the paired Windows PC.
- Keep the paired PC awake, online and the agent process running to receive remote actions.
- The current SQLite single-instance service is a private beta, not a multi-instance production SaaS. Add managed PostgreSQL, account recovery, verification, monitoring, backups, quotas and an external security review before public commercial use.
- Mobile browser voice recognition is foreground-only and is not a native always-on wake-word service.

## Verification performed for this package
- Cloud API tests: 6 passed.
- Python compile check: passed.
- PWA manifest JSON check: passed.
- Inline JavaScript syntax check: passed.
- The full project test suite was not runnable in the packaging environment because the environment did not have the desktop dependencies `anthropic` and `SpeechRecognition` installed. Windows automation and voice integration still need testing on a real Windows machine.
