<h1>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="static/nascp-logo-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="static/nascp-logo-light.svg">
    <img src="static/nascp-logo-light.svg" alt="NasCP" width="260">
  </picture>
</h1>

**Built with AI. Featuring AI. Owned by you.**

NasCP is a lightweight, modular Linux VPS control panel **built with AI**.

> **Built with AI, with AI capabilities built in.**
>
> - **MCP integration:** connect AI clients to manage websites and propose control panel changes.
> - **AI Assistant (NasAI) with BYOK — Bring Your Own Key:** use your own API key and preferred OpenAI-compatible, Anthropic or Gemini provider to manage your server through chat.
>
> AI features are optional. NasCP remains fully functional without an AI provider.

The name combines **Nas** (Nasikin) and **CP** (Control Panel).

Manage websites with separate Linux users and isolated website file access. CPU, RAM, disk capacity and networking remain shared on one VPS. NasCP uses native Linux services, without requiring containers.

For complete GUI and CLI instructions, see the **[Usage guide](USAGE.md)**.
See [CHANGELOG.md](CHANGELOG.md) for release history.

## Screenshots

Explore the panel before installing: **[View the screenshot gallery](SCREENSHOTS.md)**.

[![NasCP overview with server metrics, websites and runtime status](docs/screenshots/overview.png)](SCREENSHOTS.md)

## Install

Use a **fresh Debian 12 or Ubuntu 24.04 LTS VPS**, **amd64/arm64**, running systemd. Open an interactive SSH terminal and run:

```bash
curl -fsSL https://raw.githubusercontent.com/mnasikin/nascp/main/install.sh | sudo bash -s --
```

If already logged in as root, replace `sudo bash` with `bash`. If `curl` is missing, install `ca-certificates` and `curl` from the OS packages first.

The bootstrap downloads the latest **published stable GitHub Release**, verifies its SHA-256 checksum, validates the archive, and runs the system installer. You do not need to clone or copy the project manually. This command becomes available after the repository and its first release are published.

Interactive installation opens a dedicated terminal screen with a NasCP welcome. At completion or failure, press Enter to return to your previous terminal; Ctrl+C restores it immediately. Terminals without screen support use plain text.

A fresh VPS is recommended. If NasCP, Nginx, PHP or MariaDB already exists, the installer offers an overwrite/repair option (default: No). Continuing requires typing `OVERWRITE`. It backs up configuration privately under `/var/backups/nascp-installer/`, replaces NasCP source/service files, and preserves website files, SQL data, panel credentials, installed runtimes and existing Nginx configuration. This backup excludes website files, SQL data and runtime binaries; make independent backups first. Repair is useful after an interrupted installation, not a general migration or automatic rollback mechanism. It creates a regular Linux `admin` account with password-protected sudo and asks you to choose its password. Password input reads from the terminal, including when installation starts through a pipe. No unattended password or public registration endpoint is provided.

Choose the initial PHP, Node.js and MariaDB versions at the prompts. Install only the panel and Nginx, then add runtimes later:

```bash
curl -fsSL https://raw.githubusercontent.com/mnasikin/nascp/main/install.sh | sudo bash -s -- --minimal
```

Other options:

```text
--overwrite                Select repair mode; still requires confirmation
--without-php              Skip initial PHP
--without-node             Skip initial Node.js
--without-mariadb          Skip initial MariaDB
--php-version=8.6          Select initial PHP version
--node-version=26          Select initial Node.js version
--mariadb-version=13.1     Select initial MariaDB version
--with-letsencrypt         Install Certbot and renewal timer immediately
--version=1.0.1           Select a specific published release
--repo=OWNER/REPO          Download releases from your fork
--download-only=DIRECTORY  Verify and extract source without installing
--help                    Display all options without installing
```

A reviewed checkout or verified extracted release can be installed directly from its source directory with `sudo bash deploy/install-system.sh` (system packages/runtime downloads still need network access). The bootstrap never selects adjacent or current-directory source automatically. The bootstrap verifies downloads using HTTPS and the checksum supplied by the same release. This detects corruption or mismatched assets; it is **not an independent publisher signature**. For a pinned installation, fetch the bootstrap from a reviewed tag instead of `main` and pass the same `--version`.

## First login

Open `https://YOUR_SERVER_ADDRESS:3907`. Allow TCP **3907** from your administrator network; websites use **80/443**. NasCP does not change your VPS/provider firewall. The initial local TLS certificate causes a browser trust warning; verify `/etc/nascp/panel.crt` through SSH before trusting it, or assign a trusted panel subdomain in Settings.

Sign in with username **`admin`** and the Linux admin password entered during installation. Login opens the panel directly. Password changes are available only through the CLI. Root is never a panel username or initial password source.

The panel and privileged helper socket start automatically after reboot. IP access on port **3907** remains available after assigning a panel subdomain.

## Features

- Static, PHP, Node.js and one-click WordPress websites; optional linked databases.
- Per-website Linux user, PHP-FPM pool and Node.js service. PHP settings and extensions per installed version.
- PM2-backed Node.js apps, dependency installation, build, start/stop/restart and `.env` files.
- Website-scoped File Manager: upload, edit, archives, copy/move, permissions and right-click actions. Deleted files go to `.trash` for 30 days unless removed permanently.
- Database creation, password management and phpMyAdmin one-use sign-on in a new tab. Settings can disable phpMyAdmin access while databases keep running.
- Website Let's Encrypt, replaceable self-signed fallback and custom PEM certificates. Force HTTPS is optional per website.
- Public-key SSH for website users and `sudo su -l WEBSITE_USER` for server administrators.
- Scheduled file/database backups, retention, selectable build-folder exclusions and rclone remote storage: Google Drive, S3, FTP/FTPS and WebDAV. Local backups stay in `/nascp-backup/`.
- Notifications with live job progress, completed status and read controls.
- Optional authenticator 2FA and passkeys, with CLI recovery.
- English by default; Indonesian selectable in Settings.
- Separate MCP Management and Development endpoints. Development proposals require owner review and CLI application.
- Optional NasAI chat using your own OpenAI-compatible, Anthropic or Gemini provider. NasAI requires MCP Management, and mutations require confirmation. Chat history is cleared on page reload.

NasAI is an integration with externally configured models, not an independently trained language model. NasCP works without AI credentials.

## Small VPS profile

Designed for a starting profile of **1 core / 1 GB RAM / 20 GB disk**:

- Python standard-library panel; system FIDO2/QR packages; static UI without a frontend build toolchain.
- One Nginx worker, one serial installation worker and daily compressed Nginx log rotation.
- PHP-FPM ondemand, conservative worker counts and small OPcache settings.
- MariaDB 128 MiB buffer pool and 20 connections, bound to localhost.
- Node.js processes run only for configured apps. V8 old-space defaults are not a total process-memory limit.

These are defaults, not a benchmark or a capacity guarantee. Active runtime versions, WordPress plugins, application builds and backups can exceed a small VPS's resources. MariaDB is one shared installation: no automatic major-version downgrade with existing data. Deprecated runtime versions remain available with warnings where upstream packages can still be obtained.

File isolation uses Linux permissions and separate UIDs; it is not a chroot, container, network sandbox or per-website resource quota. Website users can see ordinary world-readable system files. Protect the root/admin accounts and do not grant website users sudo or shared privileged groups.

## Administration and recovery

```bash
sudo systemctl status nascp nascp-agent.socket nascp-agent.service
sudo journalctl -u nascp -n 100
sudo nascp_pwd_reset                  # reset panel password, revoke sessions
sudo nascp_security_reset            # reset optional panel factors
sudo nascp_security_reset --2fa       # reset only authenticator 2FA
sudo nascp_security_reset --passkeys  # reset only passkeys
```

The agent socket should be **active (listening)**; its service becomes **active (running)** when activated. See [Checking the NasCP agent](USAGE.md#checking-the-nascp-agent) for status checks and logs.

Recovery prompts are interactive and remain in documentation, not on the login screen. Resetting the password preserves 2FA/passkeys. See [configuration and recovery](docs/CONFIGURATION.md) for details and [security](SECURITY.md) for the trust model.

## Development and checks

Use an unprivileged Linux account with Python 3.11+, Node.js 22+ and npm, OpenSSL and `ssh-keygen`. Signed WebAuthn tests additionally use the distribution `python3-fido2` package; QR rendering uses `python3-qrcode`.

### Run a local demo

Use Linux with Python 3.11+ and Git, logged in as a regular user. Do not use `sudo` or run the VPS installer for this preview. Node.js, Nginx, PHP and MariaDB are not required just to start the demo.

```bash
git clone https://github.com/mnasikin/nascp.git
cd nascp
NASCP_DEMO=1 python3 -m nascp.server
```

If you already have a checkout, open its directory and run only the last command. Keep the terminal open. On the first run, enter and confirm a demo password of 12–1024 characters; input is hidden. This is a separate demo credential, not your Linux/VPS password.

Open **http://127.0.0.1:3907** on the same computer and sign in with username **`admin`** and the password you just chose. Start with Overview, then simulate a runtime installation in Runtime & Services before adding a PHP or Node.js website. The demo starts empty; it does not preload the sample websites in the screenshots.

Press **Ctrl+C** in the terminal to stop it. Run the same command again to resume with the saved state. If port 3907 is occupied, use `NASCP_DEMO=1 python3 -m nascp.server --port 3908` and open `http://127.0.0.1:3908` instead.

To reset only the demo password, stop the demo and run this from the same checkout, then restart it:

```bash
NASCP_DEMO=1 python3 -m nascp.server --set-password
```

Demo management APIs still require login. Credentials and state stay in the checkout’s private `.nascp/` directory. Service/user/runtime provisioning is simulated; website files edited or deleted in File Manager are real files inside the demo state. Simulated websites are not served by a real Nginx/PHP/Node stack. Do not commit `.nascp/`. Optional AI calls use the provider you configure and can incur provider charges.

For an SSH tunnel when running the demo on another machine, see the [full demo instructions](USAGE.md#23-run-a-local-demo-without-installing-the-panel).

### Run development checks

```bash
python3 -m unittest discover -s tests -v
node tools/ui_test.cjs
node tools/i18n_audit.cjs
python3 tools/repository_audit.py
bash -n install.sh deploy/install-system.sh deploy/installer-ui.sh
shellcheck install.sh deploy/install-system.sh deploy/installer-ui.sh
python3 tools/build_release.py
```

Run tests as a regular user, never root. Builds use `VERSION` and generate `dist/nascp-VERSION.tar.gz` plus its checksum from an allowlist. Secrets, runtime state, `.git` and internal VM notes are excluded.

GitHub Actions runs checks on pushes/PRs. A matching `vX.Y.Z` tag runs checks and publishes the downloadable release assets. See [release instructions](docs/RELEASING.md) and the [audit report](docs/SECURITY-AUDIT.md), including remaining validation limits. No license has been selected for this repository yet; choose and add one before describing distribution terms.
