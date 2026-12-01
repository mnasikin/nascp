# NasCP: instructions and project handoff for coding agents

This file applies to the entire repository. Read it before editing code, running
installation commands or continuing a previous task. It documents owner decisions,
the implementation and evidence available on **1 December 2026**. Verify current
code and environment before relying on historical test/deployment details.

## 1. Start here

1. Read this file, `README.md`, `SECURITY.md` and the relevant sections of
   `USAGE.md`. The latter is the comprehensive GUI/CLI manual.
2. Inspect `git status --short`. Preserve existing work. Do not commit, push,
   create release tags or publish automatically.
3. Read the implementation and tests for the requested feature before changing
   behavior. The user's latest explicit request determines scope.
4. Make related code changes together, then validate the complete change. The
   owner prefers this to repeatedly testing after each small edit.
5. Report what changed, what was tested, what was deployed and remaining limits.
   Distinguish source edits, generated archives and live installations.

On the original development machine, also follow
`@/home/nasikin/.codex/RTK.md` if that file is available: **prefix shell commands
with `rtk`**, using `rtk proxy COMMAND ...` for raw output. This path is an
environment-specific instruction, not an installed NasCP dependency. Another
machine without RTK should use its own applicable execution instructions.

### Documentation authority

| Source | Use |
| --- | --- |
| `VERSION` | Actual release version; currently `1.0.1` |
| `CHANGELOG.md` | Public release history, starting at 1.0.0 |
| This file | Persistent owner decisions, implementation map and handoff |
| Current source and regression tests | Actual supported behavior |
| `README.md` | Public product introduction and quick start |
| `SCREENSHOTS.md`, `docs/screenshots/` | Screenshot gallery and original page-named images; README preview |
| `USAGE.md` | Full GUI/CLI use, examples and troubleshooting |
| `docs/CONFIGURATION.md` | Administration, service paths and recovery |
| `docs/RELEASING.md` | Packaging, installer downloads and GitHub workflow |
| `docs/SECURITY-AUDIT.md` | Basic security review and unresolved dependency risk |
| `docs/VM-VALIDATION.md`, `docs/DEVELOPMENT-NOTES.md` | Private, Git-ignored historical notes, when present locally |

Private notes may contain superseded instructions. Current code and public
documentation take precedence. Keep machine-specific material out of public docs.

## 2. Product intent and fixed owner decisions

- NasCP is a lightweight, modular Linux VPS control panel **built with AI**.
  NasCP means **Nas**ikin + **C**ontrol **P**anel. NasAI means Nasikin + AI.
- Exact tagline: **Built with AI. Featuring AI. Owned by you.**
- The current release version is **`1.0.1`**; the initial release was 1.0.0. Routine edits, tests and artifact
  rebuilds must not increment it automatically. Version changes require an explicit
  owner request. Keep `VERSION`, release notes and changelog consistent.
- `CHANGELOG.md` starts with **1.0.0 — Initial release**. Do not describe initial
  development work as fixes or optimizations relative to an earlier public release.
- Target a small **1 core / 1 GB RAM / 20 GB disk** VPS. Prefer native services
  and small, necessary dependencies. Do not add Docker, Redis, a frontend build
  framework, a mail stack or another database just for the panel.
- Isolate website file access using separate Linux UIDs and permissions. CPU,
  RAM, disk capacity and networking are shared. Do not promise containers,
  chroot, kernel isolation, network isolation or per-website resource quotas.
- Default panel UI, documentation, installer messages and panel-generated job
  messages are **English**. Indonesian is an explicit Settings choice. Preserve
  upstream command output verbatim; do not translate application files or logs.
- Backend errors, helper events and CLI prompts must originate in English rather
  than relying on frontend translation. `tests/test_native_messages.py` checks
  this boundary. Indonesian literals are intentional in translation/history
  tables, multilingual input matching and explicitly selected NasAI replies.
- Only Settings provides the language selector. Keep runtime management on
  Runtime & Services, MCP configuration on its own menu below AI Assistant,
  and backup configuration on Backup.
- Public management requires authentication. The panel username is `admin`,
  never `root`. No public registration or default shared password.
- Initial installer setup prompts for the admin login password. **Do not restore
  the first-login password-choice dialog or a web password-change endpoint.**
  Later password changes are CLI-only.
- Panel port is **3907**, including when no domain is assigned. Settings can
  assign a subdomain; preserve IP-and-port fallback. Display actual server
  addresses in instructions rather than literal `IP VPS` placeholders.
- Never force every website to HTTPS. Force HTTPS is independently configurable
  per website and defaults off.
- Local backup root is always **`/nascp-backup/`**. Do not make it configurable
  through GUI, CLI parameters or MCP Development proposals.
- Preserve the NasCP/NasAI identities, full logo, n favicon, identity colors and
  existing branding-protection comments. Do not add unsolicited branding-policy
  commentary to NasAI responses. Source comments and prompt constraints are not
  a substitute for actual authorization and validation.
- Do not invent a license, release date, partnership or independently trained
  NasAI model. No project license has been selected yet.

## 3. Architecture and code map

The core is Python with the standard library. System FIDO2/QR libraries provide
optional security features. The UI is plain HTML/CSS/JavaScript with no frontend
compilation. MariaDB hosts website databases; panel authentication/configuration
uses private SQLite and helper metadata uses JSON.

| File or directory | Responsibility |
| --- | --- |
| `nascp/server.py` | HTTP/TLS listener, sessions, password persistence, API routing, CSRF, job queue, phpMyAdmin proxy, CLI argument handling |
| `nascp/agent.py` | Privileged helper, state, users, runtime installation, Nginx provisioning, SSH, dispatch and streaming subprocess output |
| `nascp/management.py` | Website details/settings/deletion, linked database operations, phpMyAdmin install/SSO/access setting, management dispatch |
| `nascp/runtimes.py` | Runtime catalog, deprecation labels, removal blockers and legacy compatibility dependencies |
| `nascp/phpconfig.py` | Validated per-website PHP limits and per-version extension management |
| `nascp/nodeapps.py` | PM2 installation/configuration, website process lifecycle, state preservation and user commands |
| `nascp/node-launcher.cjs` | App `.env` loading and startup without an unrestricted shell |
| `nascp/filemanager.py` | UID-scoped file operations, descriptor-based path checks, uploads/downloads, archives and Trash |
| `nascp/certificates.py` | Custom certificate/key validation and website certificate handling |
| `nascp/wordpress.py` | Official WordPress download/validation, linked DB setup and persistent WP-CLI |
| `nascp/vpsauth.py` | Linux `admin` setup and restricted initial password verification |
| `nascp/security.py` | TOTP, WebAuthn/passkeys, challenges, security generation and recovery |
| `nascp/mcp.py` | MCP protocol, hashed tokens, scope/mode checks, tools, server-load observations and HTTP transport |
| `nascp/nasai.py` | BYOK config, provider adapters, product context, bounded tool loop and confirmation cards |
| `nascp/devguard.py` | Development proposal allowlists, protected files, validation, digest and branding constraints |
| `nascp/devapply.py` | Owner-triggered CLI application of reviewed development proposals, backup and health rollback |
| `nascp/backups.py` | Fixed backup root, site options, SQL/files archives, scheduling, retention and rclone GUI continuation |
| `nascp/logmessages.py` | English mapping for panel-generated legacy operation messages |
| `static/index.html` | Shell, login and dialogs |
| `static/app.js` | Main state, routing, polling, render caching, Settings and notifications |
| `static/manage.js` | Domain tabs, Node operations, database UI and management form binding |
| `static/files.js`, `php.js`, `backups.js`, `security.js` | Corresponding GUI features |
| `static/mcp.js`, `nasai.js` | MCP configuration and NasAI chat/configuration |
| `static/i18n.js` | English-default translation catalog and Indonesian opt-in |
| `static/style.css` | Responsive layout and shared components |
| `static/nascp-logo-light.svg`, `nascp-logo-dark.svg` | Full README wordmark logos, not the favicon |
| `static/favicon.svg` | n favicon |
| `deploy/` | System installer, terminal UI, systemd units, logrotate and phpMyAdmin PHP glue |
| `bin/` | Installed CLI wrappers |
| `tests/` | Python unit/integration/security/bootstrap tests |
| `tools/` | Publication audit, deterministic packaging, JS checks and optional VM/browser harnesses |

### Web/helper boundary

Production web requests run as service user `nascp`. Privileged mutations go over
`/run/nascp-agent.sock`. The helper runs as root, checks socket peer UIDs and
accepts allowlisted operations, not arbitrary shell commands. JSON messages and
progress frames are bounded. The helper serializes operations using a process
lock; website file operations drop supplementary groups, GID and UID before I/O.

Keep route authorization, CSRF checks, helper validation and website ownership
checks even when the GUI already validates inputs. Never turn a UI disable into
the only security control. New operations require explicit consideration of API,
helper, MCP scopes, job handling, tests and documentation.

### Storage and service map

| Production location | Purpose |
| --- | --- |
| `/opt/nascp/` | Root-owned application source, assets and installed VERSION |
| `/opt/nascp/runtimes/` | Downloaded Node.js versions and PM2/phpMyAdmin components |
| `/srv/nascp/nas_<id>/` | Website Linux-user home; initial document root `public/` |
| `/var/lib/nascp/` | Private web-service state, `auth.sqlite3`, MCP/NasAI settings and jobs |
| `/var/lib/nascp-agent/state.json` | Root-owned website/runtime/database metadata |
| `/etc/nascp/` | Root-managed TLS, policy and app configuration |
| `/etc/nginx/conf.d/` | Generated website, panel-domain and phpMyAdmin configuration |
| `/etc/php/<version>/fpm/pool.d/` | Website-specific FPM pools |
| `/etc/ssh/nascp-authorized-keys/` | Managed website public keys |
| `/nascp-backup/` | Fixed private local backup root |
| `/var/lib/nascp-backup-notifications/` | Restricted bridge for backup job notifications |

`nascp.service` and `nascp-agent.socket` are enabled at boot. Additional services
include Nginx, installed PHP-FPM versions, MariaDB and Node app units named
`nascp-nas_<id>.service`. Timers cover backup scheduling, hourly 30-day Trash
expiration, temporary phpMyAdmin account cleanup, log rotation and optional
Certbot renewal. Consult actual unit files before changing service behavior.

## 4. Authentication and security invariants

- Fresh installation creates a regular Linux `admin` account with
  password-protected sudo. It does not change the root password.
- Initial panel login verifies the chosen Linux-admin password through the
  restricted helper once, then stores an independent salted scrypt credential in
  `/var/lib/nascp/auth.sqlite3` (0600). Do not expose password hashes or Linux
  shadow data to the browser.
- Subsequent panel password resets do not change the Linux admin password.
  Credential/security generations revoke stale sessions, challenges and relevant
  integrations. Retain migration behavior for older pending-login metadata.
- Sessions live in memory, expire after eight hours and are lost on panel restart.
  Cookies use HttpOnly/SameSite and Secure over TLS. Validate Host, Origin and
  CSRF for mutations. A partial 2FA login must never become a management session.
- With both factors configured, password **or** passkey is followed by TOTP.
  Passkeys require a trusted HTTPS domain; verified IP HTTPS supports password
  and TOTP. Preserve signed-response, challenge/origin and replay checks.
- No password or security-factor reset via public routes, MCP or NasAI. Keep
  recovery instructions in docs, not in the login/2FA modal.
- The public listener bounds concurrency to 16 requests. Absolute ingress
  deadlines cover TLS/headers and bounded body reads; normal long operations
  must not be terminated by the ingress timer. Reject duplicate Content-Length
  and Transfer-Encoding framing. Inactivity timeouts alone are insufficient.
- Downloads from the root helper require HTTPS, including redirects, reject
  URL-embedded credentials and fail above the size bound. Preserve upstream
  checksums and safe extraction checks.
- Website SSH is key-only with forwarding disabled. `sudo su -l WEBSITE_USER`
  remains available to administrators. Listing world-readable root-owned OS
  files is normal Unix permission behavior, not proof of access to root secrets.
- Do not weaken restrictive permissions to solve provisioning problems. File
  operations reject traversal, symlink escapes, unsafe archives and setuid/setgid
  bits; `.env`, key files, DB state and backup archives require careful handling.

The administrator and accepted development source are trusted with VPS control.
Branding/AST checks do not sandbox arbitrary code after owner-approved deployment.

## 5. Feature behavior that must be preserved

### Websites, databases and phpMyAdmin

- Static, PHP and Node websites use separate Linux accounts. Website details use
  compact tabs, with File Manager scoped to that website and its document root.
- **Every database currently requires a website.** An empty website list disables
  Create database even when MariaDB is active. The GUI now explains this. Do not
  diagnose that condition as requiring a reboot or silently add standalone DBs.
- Database names/users use validated website-derived prefixes, localhost access
  and grants restricted to that database. Passwords are not stored for display.
- One-click WordPress is available during website creation; it requires installed
  PHP 8.3+ and MariaDB and creates a linked database. WP-CLI remains installed as
  `wp`, including for SSH use.
- phpMyAdmin uses a dedicated unprivileged PHP pool and private Unix HTTP socket.
  The panel proxies it only after panel authentication. Sign-on tickets are
  short-lived, single-use and session-bound; temporary SQL users are scoped.
  Auto-login opens a new tab synchronously before awaiting the ticket.
- **Settings → phpMyAdmin → Enable phpMyAdmin access** defaults to enabled,
  including legacy state with no setting. Persisted helper key: `pma_enabled`.
  Snapshot field: `phpmyadmin.enabled`. Root operations: `pma_settings` (strict
  boolean), `pma_status` (read-only). Authenticated CSRF-protected route:
  `POST /api/pma/settings` with `{"enabled": false}` or `true`.
- Disabling blocks proxy requests, assets, existing open tabs and new SSO; clears
  queued web tickets. It does not stop MariaDB, uninstall phpMyAdmin, remove PHP
  or disable DB create/password/delete. The proxy and helper must both enforce
  access; hiding buttons alone is insufficient. Toggle must work with SQL down.
- phpMyAdmin is currently pinned to **5.2.3**. Open security reports exist; see
  `docs/SECURITY-AUDIT.md`. Do not claim the access toggle patches upstream CVEs.
  Check current official releases before suggesting an upgrade. Existing install
  logic skips the download when its root already exists; changing only a version
  constant is not a complete upgrade mechanism.

### Runtime and Node.js lifecycle

- The initial installer prompts for PHP, Node.js and MariaDB versions, shows
  available choices and explains that bracketed values are defaults. Current
  defaults are PHP 8.6, Node 26 and MariaDB 13.1; verify repository availability
  before changing the catalog. PHP has no separate LTS designation.
- Retain selectable deprecated/legacy versions with warnings. Installed runtime
  selections change the action to Uninstall; dependencies can block removal.
- MariaDB is one shared server. Do not downgrade or silently migrate existing
  data, remove databases to install another version or purge data on removal.
- Node document root initially is `public/`. The working directory can differ.
  Startup can be an npm script, default `npm run start`, without a startup file.
- Install packages and Run build are separate from Start. They preserve app
  running/stopped state. Do not mark an app running after dependency installation.
- PM2 is configured automatically, runs the app as the website UID, persists
  startup via systemd and is cleaned up with the app. App removal preserves files
  unless the website itself is explicitly deleted.
- Environment comes from the app's `.env` in File Manager, not an exposed GUI
  key-value form. Preserve no-follow, size and reserved-environment checks.
- PHP resource limits are per website/FPM pool. Extensions are managed per PHP
  version and affect all sites using it; retain dependency blockers.

### Certificates, files, jobs and frontend

- Website SSL supports Let's Encrypt, self-signed and custom matching PEM/key
  with optional intermediate chain. Explicit ACME terms consent and email are
  required before issuance; otherwise use self-signed, including issuance failure.
- SSL can be removed/replaced independently from the per-site Force HTTPS option.
  Panel-domain assignment is separate from website SSL.
- File Manager supports upload, edit, copy/move, delete, ZIP/tar.gz extraction and
  compression, permissions, right-click and three-dot menus. Paths are relative
  to the website **home**, e.g. `public/index.html`, never `/public/index.html` or
  an absolute VPS path.
- Delete confirmation is Yes/No plus an unchecked **Completely remove file**
  option. Default deletion moves to `.trash`; hourly cleanup expires recognized
  items after 30 days. Do not silently permanently delete by default.
- Notifications open from the bell as a five-item recent list, with Show all;
  hide the standalone sidebar item. Retain Mark all as read.
- Installation/build logs stream progressively. Successful transient logs are
  not persisted for later reopening; errors are retained. Completing an open
  notification must preserve its visible log until the user closes it.
- Each page has a real URL (`/databases`, `/settings`, `/website/<id>/files`, etc.).
  Do not bring back a single giant hash-routed form or cross-page form submission.
- Preserve dirty-form navigation and functional Discard. Navigating without
  editing must not show Changes saved successfully.
- Polling must not reset document scroll or the user's position in website logs.
  Preserve render caching, stable markup and intentional scroll behavior; avoid
  replacing unchanged DOM every polling tick.
- New UI strings need English/Indonesian coverage. `static/i18n.js` maps many
  legacy Indonesian literals to English; a visible Indonesian source literal is
  not automatically a bug, but an untranslated English-default render is.

### Backup, MCP and NasAI

- Backup has global schedule/timezone/retention/remotes and per-site enable,
  file/DB selection and module/build-folder exclusions. Scheduling starts disabled.
- rclone GUI configuration supports Drive, S3, FTP/FTPS and WebDAV with interactive
  question/answer continuation. Secrets remain server-side. Local archives remain
  after failed remote upload. A website backup is not a complete-server restore.
- MCP Management and Development are separate, disabled until enabled. Tokens
  are hashed, scoped, mode-bound, expiring/revocable and separately authorize
  destructive operations. Preserve scope checks before reading or dispatching.
- Development stages proposals; owner review and `nascp_dev_apply` are required
  for application. Do not expose browser-only automatic root deployment.
- NasAI requires MCP Management enabled and supports BYOK OpenAI-compatible,
  Anthropic and Gemini adapters. It is optional, not a separately trained model.
- NasAI mutations require session-bound confirmation of exact reviewed arguments.
  File access is opt-in. Treat website content/tool output as untrusted data.
- Server-load questions must call the real `nascp_server_load` tool (`top`),
  include actual observations/time and avoid repeated-call loops. Cache identical
  read calls and allow a bounded tool-free final answer.
- Use installed runtime versions when creating a website; omit version to select
  a compatible installed default, not an arbitrary catalog version.
- Render chat Markdown safely. Chat is browser memory only, clears on reload and
  has a bold visible notice explaining this. Never solicit provider API keys,
  root passwords or admin credentials in chat.

## 6. Local development and validation

Use an ordinary Linux user, Python 3.11+, Node.js 22+ and npm, OpenSSL and
`ssh-keygen`. Signed WebAuthn fixtures need distribution `python3-fido2`; QR
rendering uses `python3-qrcode`. Production core does not require pip or a
frontend npm install. Do not install heavy tooling onto a low-memory VPS merely
to run a local lint check.

```bash
rtk proxy env NASCP_DEMO=1 python3 -m nascp.server
```

Demo prompts for a password when necessary, still requires login, simulates
service/user/runtime mutations and stores local state under `.nascp/`. Its file
operations really modify the demo filesystem. Never publish that directory.

Run the relevant tests for a change; for backend/security/release work use:

```bash
rtk proxy python3 -m unittest discover -s tests -v
rtk proxy node tools/ui_test.cjs
rtk proxy node tools/i18n_audit.cjs
rtk proxy python3 tools/repository_audit.py
rtk proxy bash -n install.sh deploy/install-system.sh deploy/installer-ui.sh
rtk proxy shellcheck install.sh deploy/install-system.sh deploy/installer-ui.sh
rtk proxy python3 tools/build_release.py
```

Also run `node --check` for modified JS/CJS files. Tests use temporary files and
local sockets. A sandbox refusing sockets is an environment failure: obtain the
required local permission instead of deleting socket/security assertions. Run
tests as a regular user, not root. Do not count skipped WebAuthn tests as tested
signed passkeys. `tools/browser_scroll_test.cjs` and VM/browser harnesses have
specific environment/fixture requirements; read them before executing.

### Validation baseline

The latest local suite passed **243 tests** with signed passkey fixtures available
and no skips. On 1 December 2026, 18 installer/bootstrap tests also passed using
the actual Debian Python 3.11.2 interpreter; all production Python sources parsed
there. This verifies syntax/fixtures, not a full fresh-OS or live repair install. Frontend state tests, the **1,415-string** English-default audit,
JS/CJS syntax, installer shell checks and deterministic packaging also passed.
Read `docs/SECURITY-AUDIT.md` for reviewed controls and limits.

Selected VM checks covered real HTTPS authentication/CSRF, website and database
operations, phpMyAdmin access control and one-use sign-on. Disposable resources
were removed and existing administrator credentials were preserved. These checks
do not establish a complete platform matrix or a workload capacity guarantee.

These are dated results, not permanent expectations. Run appropriate checks for
new edits and ensure the FIDO2/QR test dependencies are available. A temporary
`PYTHONPATH` can support local tests, but production Python `-I` wrappers ignore
it; use the documented distribution packages for installed services.

## 7. Installation, packaging and publishing

Supported installer targets: Debian 12 or Ubuntu 24.04 LTS, amd64/arm64,
systemd, interactive root/sudo terminal. Fresh systems are recommended. Existing
stacks offer overwrite/repair, default No, requiring typed `OVERWRITE` even with
`--overwrite`. Before replacing files, back up configuration privately under
`/var/backups/nascp-installer/`; preserve auth, website/SQL data, runtimes and
existing Nginx configuration. Skip already present runtimes and never migrate
MariaDB data during repair. Configuration backup excludes website/SQL data and
runtime binaries. This is **not a transactional upgrade or automatic rollback**.
Check Python syntax with the actual OS interpreter before modifying the system;
production sources must parse on Python 3.11 (including pre-PEP-701 f-strings).

- Root `install.sh` is a standalone HTTPS GitHub-release bootstrap. It resolves
  latest once, fetches version-specific tar/checksum, validates bounds and archive
  members and invokes `deploy/install-system.sh` from the verified source.
- Never restore automatic execution of adjacent/current-directory source. To
  install an intentionally reviewed checkout, explicitly run
  `sudo bash deploy/install-system.sh` from its root.
- `deploy/installer-ui.sh` is the canonical zero-dependency terminal welcome.
  Root bootstrap embeds it verbatim; keep them synchronized and run PTY tests.
- Preserve large NasCP ASCII branding, alternate-screen restoration, Ctrl+C/error
  handling, explanatory defaults, phase separators and separated password prompt.
- Prompt for **panel login** password clearly, without implying root password
  replacement. Completion prints the actual login URL and username `admin`;
  password text says it is the password entered during setup, never echoes it.
- `tools/build_release.py` creates deterministic `dist/nascp-1.0.1.tar.gz` and
  `.sha256` from an explicit allowlist. Do not tar the whole workspace or edit a
  checksum by hand. Update the allowlist for new required source/assets/docs.
- The SHA file shares the publisher's trust origin. Do not call it an independent
  release signature. Keep HTTPS, validation and CI action SHA pinning.
- `.github/workflows/ci.yml` checks pushes/PRs; a matching `vX.Y.Z` tag triggers
  `.github/workflows/release.yml`, tests and a separate release publishing job.
  Passing normal CI alone does not create a release. Source push alone does not
  supply downloadable installer archives. Do not publish without owner instruction.
- Root `install.sh` downloads the archive and checksum published as GitHub
  Release assets.

## 8. Working on a live VM

Do not assume an old VM address is still current. Keep addresses, deployment
backup locations and environment-specific history in private ignored notes, not
public instructions or source defaults. Test real VM access through its actual
IP/hostname, not only `127.0.0.1`; ephemeral local unit sockets are fine.

1. Confirm the intended host and SSH authorization from the active task/context.
   Start with read-only service status, package versions and sanitized metadata.
2. Prefer targeted deployment for live feature changes. Explicitly confirmed
   installer overwrite/repair is available for recovery; back up independently
   and do not treat it as a transactional migration or automatic rollback.
3. Back up only the files being replaced to a private root-owned directory.
   Preserve authentication DB, helper state, provider config, SSH keys and sites.
4. Stage reviewed files, preserve root ownership/restrictive modes and restart
   only relevant services. Keep a rollback path and verify HTTPS health afterward.
5. Do not reset a real admin password, disable real factors or export credentials
   to make tests convenient. Use disposable independent fixtures when needed.
6. Remove only the disposable resources created by the test; restore temporary
   feature settings. Do not delete arbitrary existing websites/databases.
7. Report a reachability failure as such. Do not infer package versions or service
   failures from a screenshot or claim deployment when SSH failed.

Fresh installation should start the panel/helper, Nginx and selected runtimes
without requiring a reboot. Diagnose disabled actions, dependencies, queued jobs
and service failures before advising a reboot. Verify automatic boot enablement
separately when changing systemd units.

### Installed recovery commands

| Command | Purpose |
| --- | --- |
| `sudo nascp_pwd_reset` | Interactive panel password reset/session revocation; preserves optional factors |
| `sudo nascp_admin_setup` | Create missing regular Linux admin account without replacing an existing usable password |
| `sudo nascp_security_setup` | Install missing distribution security libraries |
| `sudo nascp_security_reset` | Reset optional factors, with confirmation |
| `sudo nascp_security_reset --2fa` / `--passkeys` | Reset only that factor type |
| `sudo nascp_dev_apply --help` | Inspect current reviewed-proposal apply CLI |
| `nascp_mcp_stdio` | Optional verified-HTTPS MCP bridge configured through documented environment variables |

There is no generic installed `nascp` command exposing every management action.
Advanced root-helper JSON operations are documented in `USAGE.md`; they bypass
GUI job notifications and are administrative operations, not harmless examples
to run against arbitrary real data. Never invent CLI options.

## 9. Remaining work and honest limitations

- Upstream phpMyAdmin 5.2.3 security reports remain under review, particularly
  stored XSS in Designer; the panel shares its browser origin. Disabling access
  is an operator option, not proof the installed dependency is patched. Verify
  current official releases, actual packaged code and applicability before action.
- Exact deployed OS/runtime CVEs require current version inventory and distro
  patch/backport status. Do not label every upstream version match exploitable
  or claim zero vulnerabilities from a single scanner. A temporary PM2 7.1.2
  production dependency snapshot returned zero npm advisories; that says nothing
  about older installed PM2 or website packages.
- Login throttling uses peer addresses. Panel-domain proxy clients can share a
  loopback throttle bucket; avoid trusting arbitrary forwarded headers as a fix.
- The full fresh-install Debian/Ubuntu and amd64/arm64 matrix, external Drive/S3
  OAuth/account flows and public certificate issuance are not all proven by
  local fixtures. State the exact platform/accounts used for any new evidence.
- A 1 GB target is not a blanket capacity promise or proof all builds/plugins fit.
- Automated in-place panel upgrade/uninstall and complete-server restore are not
  implemented. Do not advertise them or silently approximate them destructively.
- Repository secret scanning is heuristic. Keep `.env`, `.nascp`, SQLite state,
  keys, SQL dumps, archives, credentials and private VM notes excluded. Never
  force-add sensitive files or print real secrets in test output.
- Public GitHub publication, first release and license selection require owner
  decisions; historical local workflow checks are not hosted CI execution.

When completing future work, update relevant docs/tests and this handoff if an
owner decision or architectural boundary changes. Keep public documentation free
of credentials and private host details. Do not treat this historical handoff as
permission to deploy, publish or perform destructive operations unrelated to the
current task.
