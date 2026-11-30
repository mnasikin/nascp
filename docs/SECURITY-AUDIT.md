# Security review and validation limits

Review date: **30 November 2026**. Release: **1.0.0**.

This engineering review covers source, regression tests, installer downloads,
privileged boundaries and selected disposable-VM checks. It is not an independent
penetration test, certification or complete assessment of every deployed package.

## Security controls

| Area | Controls |
| --- | --- |
| Authentication | Required admin username/password, salted scrypt credentials, session expiry, CLI recovery and generation-based revocation |
| Optional factors | TOTP replay protection, signed origin-bound WebAuthn ceremonies and denial of management access before all configured factors succeed |
| Web boundary | HTTPS, Secure/HttpOnly/SameSite cookies, Host/Origin validation, CSRF, bounded request bodies, concurrency and absolute ingress deadlines |
| HTTP framing | Duplicate Content-Length and Transfer-Encoding requests are rejected before dispatch |
| Privileged operations | Unprivileged web service, root-owned helper socket, peer-UID checks and operation/argument allowlists |
| Website files | Separate Linux UIDs, UID-scoped file operations, traversal/symlink checks, safe archive extraction and private application environment files |
| Databases | Validated identifiers, database-scoped SQL users and temporary phpMyAdmin accounts with session-bound single-use sign-on tickets |
| phpMyAdmin access | Enabled-by-default Settings toggle blocks proxy requests and sign-on without stopping MariaDB or normal database management |
| MCP and NasAI | Hashed scoped tokens, expiry/revocation, destructive-operation permissions, reviewed mutations and owner-applied development proposals |
| Backups | Fixed private storage root, restricted downloads, bounded archives, retention, exclusion rules and masked remote-storage secrets |
| Downloads and releases | HTTPS-only transfers/redirects, checksums, archive path/type/count/size validation, deterministic packaging and SHA-pinned CI actions |
| Publication | Git ignore rules and a heuristic scanner exclude recognized credentials, local state, private notes and generated artifacts |

Website isolation is filesystem permission separation. CPU, RAM, disk capacity,
networking and the kernel remain shared. Root, sudo administrators, the panel
administrator and owner-approved source changes are trusted.

Ingress deadlines limit slow connection occupancy; they do not prevent sustained
connection floods. Login throttling uses the connected peer address. Clients
behind the panel-domain reverse proxy can share a throttle bucket, allowing
repeated failed attempts to cause temporary shared lockout.

## Validation evidence

- The local backend/bootstrap/release suite passed **236 tests**, including signed
  passkey verification, with no skipped tests.
- Frontend state tests, the **1,415-string** English-default audit, all 14 JS/CJS
  syntax checks, installer shell syntax and ShellCheck passed.
- Publication checks and deterministic archive tests passed. Secret-pattern
  scanning is heuristic, not a full entropy, history or dependency audit.
- Debian amd64 VM checks exercised real services and VM-address HTTPS, login/CSRF,
  website UID separation, selected file/database/runtime operations and optional
  factors. The phpMyAdmin access check confirmed database creation and password
  changes while access was disabled, successful sign-on after enabling and an
  unchanged MariaDB process ID. Disposable resources were removed afterward.
- A temporary PM2 **7.1.2** production dependency snapshot returned zero npm
  advisories. This applies only to that snapshot, not older installed PM2 or
  individual website packages.

These are dated results for the reviewed source and selected environments. They
do not establish that every future change or deployment has the same properties.

## Open dependency risk

The source pins phpMyAdmin **5.2.3**. The
[Debian security tracker](https://security-tracker.debian.org/tracker/source-package/phpmyadmin)
records open security reports, including
[CVE-2026-119563](https://security-tracker.debian.org/tracker/CVE-2026-119563),
a stored XSS report involving table names in Designer. phpMyAdmin shares the
panel's browser origin, so successful script injection could affect panel access
as well as the database interface. Outer authentication and scoped SQL accounts
do not by themselves resolve stored XSS.

Operators can disable phpMyAdmin in Settings. This blocks access but does not
patch the upstream application. No exploit validation or upstream patch for this
report is claimed. Recheck official releases and actual package contents before
upgrading; a newer version number alone is not proof of remediation.

Other CVEs require exact installed versions, enabled features and distribution
backport status. An upstream version-range match alone does not prove that a
particular deployment is vulnerable. Keep the OS and supported runtimes patched;
deprecated runtimes remain compatibility options rather than supported security
baselines.

## Validation and operational limits

- The complete fresh-install Debian 12 / Ubuntu 24.04 LTS and amd64 / arm64 matrix
  has not been independently completed. Do not infer platform parity from fixtures.
- A 1 core / 1 GB / 20 GB target is a configuration goal, not a workload benchmark
  or a capacity guarantee for arbitrary builds, plugins or concurrent websites.
- Public ACME, custom certificate chains, Drive OAuth, remote storage and external
  AI integrations require testing with actual owner accounts and domains.
- Automated in-place panel upgrade/uninstall and full-server restore are not
  implemented. Website backup archives do not replace server-level recovery copies.
- Release checksums share the publisher's trust origin; an independent publisher
  signature is not configured. Protect repository, tag and release permissions.
- Local workflow checks do not establish that GitHub-hosted CI or publication has
  run. The public installer requires published matching release assets.

See [SECURITY.md](../SECURITY.md), [configuration and recovery](CONFIGURATION.md)
and [release instructions](RELEASING.md).
