# NasCP 1.0.1

This patch release fixes the Python 3.11 startup syntax error that prevented installation from completing on Debian 12, and adds an explicitly confirmed installer repair path.

## Installer

- Existing installations now offer overwrite/repair, defaulting to No. Continuing requires typing `OVERWRITE`; the `--overwrite` flag does not bypass confirmation.
- Repair creates a private configuration backup and retains panel credentials, 2FA/passkeys, website files, SQL data, existing runtimes and Nginx configuration.
- Python source is checked with the OS interpreter before installation changes, and panel HTTPS is checked before reporting completion.
- Previously active NasCP services/timers are resumed after repair, including on failure. Ubuntu PHP repository key replacement also supports reruns.

Configuration backups exclude website files, database contents and runtime binaries. Make independent backups first. Repair is not a transactional upgrade, database migration or automatic rollback mechanism.

## Documentation and preview

- A gallery of 12 screenshots, named after their corresponding pages, and a README overview preview.
- Step-by-step local demo setup, login, password reset, alternate-port and SSH-tunnel instructions.
- NasCP agent socket/service status checks and troubleshooting commands.

## Validation

- 243 local regression tests passed, including signed passkey fixtures.
- 18 installer/bootstrap tests passed with Debian Python 3.11.2; all production Python sources parsed with that interpreter.
- Frontend, English-default translation, installer shell, publication and deterministic packaging checks passed.

These results do not establish a full fresh-install or repair matrix across supported OS versions and architectures. Existing security review limitations still apply.

[Usage guide](https://github.com/mnasikin/nascp/blob/v1.0.1/USAGE.md) · [Screenshots](https://github.com/mnasikin/nascp/blob/v1.0.1/SCREENSHOTS.md) · [Security review](https://github.com/mnasikin/nascp/blob/v1.0.1/docs/SECURITY-AUDIT.md)
