# Changelog

## 1.0.1 — 2026-12-01

### Fixed

- Correct the startup message syntax for Python 3.11, allowing installation on Debian 12 to complete.

### Added

- Interactive overwrite/repair for existing or interrupted installations, with a default-No prompt and typed confirmation, including when `--overwrite` is supplied.
- Private configuration backups before repair, preservation of credentials and existing website/database data, and reuse of installed runtimes and Nginx configuration.
- Installer Python syntax checks before system changes, panel HTTPS checks before completion, and resumption of previously active agent/panel services and timers after repair.
- A 12-image screenshot gallery, with page-based filenames and an Overview preview in the README.
- Detailed local demo instructions covering setup, login, alternate ports, password reset and SSH tunnels.
- Agent socket/service status checks, boot enablement guidance and journal commands in the administration documentation.
- Regression coverage for repair confirmation, preserved credentials/configuration, private backup contents and service resumption after failure.

## 1.0.0

Initial release.

**Your server. Your websites. Your AI.**

NasCP brings native website management and optional AI assistance to a lightweight
Linux VPS control panel—without requiring containers or a frontend build stack.

- **A home for every website:** manage static sites, PHP, Node.js and one-click
  WordPress installations, with a separate Linux user for each website's files.
- **From dependencies to deployment:** install Node.js packages, run builds and
  start, stop or restart PM2-backed applications. Manage PHP versions, extensions
  and per-website configuration from the panel.
- **Files and databases within reach:** upload, edit, copy, move and archive files
  through the website File Manager, with right-click actions and 30-day Trash.
  Create linked databases and open phpMyAdmin with one-use sign-on in a new tab.
- **HTTPS on your terms:** use Let's Encrypt, self-signed or custom certificates,
  with an independent Force HTTPS switch for each website.
- **Backups beyond the VPS:** schedule website file/database backups, configure
  retention and exclusions, and connect Google Drive, S3, FTP/FTPS or WebDAV through
  rclone. Local backups stay in `/nascp-backup/`.
- **Bring your own AI:** NasAI supports OpenAI-compatible, Anthropic and Gemini
  providers using your own credentials. Manage websites through chat and review
  proposed changes before applying them. AI integration is entirely optional.
- **Connect your tools:** use scoped MCP Management access or propose panel
  development changes for owner review and CLI application.
- **Built for everyday administration:** admin authentication, optional 2FA and
  passkeys, CLI recovery, website SSH keys and live job notifications.
- **Start small:** conservative service defaults target a 1 core / 1 GB RAM /
  20 GB VPS. Website resources remain shared; actual capacity depends on workload.
- **Choose your language:** English by default, with Indonesian available in
  Settings. Access the panel through HTTPS port `3907` or your panel subdomain.

**Built with AI. Featuring AI. Owned by you.**

See [USAGE.md](USAGE.md) for the full GUI and CLI guide, and the
[security review](docs/SECURITY-AUDIT.md) for validation scope and known limitations.
