# Configuration and recovery

## Panel access

Settings controls the panel language, optional security factors and panel subdomain. A panel subdomain requires an A record pointing to the VPS and reachable ports 80/443 for ACME. Enter the domain, ACME email and explicit terms agreement. The panel retains HTTPS IP access on port 3907 as a fallback. Domain changes require signing in again on the new hostname.

The initial IP certificate is local, not automatically browser-trusted. Copy only the public `/etc/nascp/panel.crt` through a trusted SSH connection to verify the endpoint. Keep its private key private. Passkeys require a trusted HTTPS hostname; password/TOTP remains available over verified IP HTTPS. Do not configure an AAAA record without configuring IPv6 routing and listeners.

## Passwords and optional factors

Panel login requires username `admin`. A fresh installer creates the Linux admin account with password-protected sudo; it never changes the root password. Login opens the panel directly without a password-choice dialog. Panel password changes are CLI-only:

```bash
sudo nascp_pwd_reset
```

Passwords are salted scrypt hashes in `/var/lib/nascp/auth.sqlite3`, mode 0600 under a private service-owned directory. They cannot be displayed. Resetting the panel password revokes panel sessions and integrations tied to the old password generation; it does not remove optional authentication factors or change the Linux admin password.

Configure optional authenticator 2FA and passkeys in Settings. With both enabled, sign in using the password **or** a passkey, then supply an authenticator code. Factor changes require current credentials and revoke other sessions. Passkeys are tied to the hostname where they were registered; register again for a new panel hostname.

If locked out, use the server owner SSH/root or sudo account:

```bash
sudo nascp_security_reset
sudo nascp_security_reset --2fa
sudo nascp_security_reset --passkeys
```

These commands ask for confirmation, preserve the password and rotate the security generation to revoke existing sessions/challenges. They are intentionally unavailable through MCP or NasAI. `nascp_security_setup` installs missing distribution FIDO2/QR libraries on older deployments. `nascp_admin_setup` creates a missing regular Linux admin account; it does not overwrite an existing usable account's password.

## Websites, runtimes and SSH

Add a website after installing its required runtime in Runtime & Services. Omitting a runtime version selects the newest compatible **installed** version, not an uninstalled catalog entry. WordPress requires installed PHP 8.3+ and MariaDB, creates its own linked database and keeps WP-CLI available as `wp` over SSH.

Node.js uses `public` as its initial document root. Set the working directory, npm script (default `start`) or optional startup file in website details. Dependencies and `npm run build` preserve the stopped/running state; explicitly Start the app when ready. Application environment variables come from its `.env` file. A PM2 config is generated and removed with the app. Removing an app service retains website files.

Website File Manager paths and MCP file arguments are relative to the selected website home. For example, `public/index.html` is valid; `/public/index.html` and VPS absolute paths are not. Read the existing file before a full-content write. File operations run as the website UID and reject traversal and symlinks. Website home directories are separate from the panel's source, credentials and backup root.

Enable website SSH with a public key in website details. Server administrators can use `sudo su -l nas_SITE_ID`. Website SSH is public-key-only with forwarding disabled. It is an ordinary Linux shell with access to world-readable OS files, not a chroot; other website homes and panel credentials remain private. Website processes share server CPU/RAM and network access.

PHP website limits apply to its FPM pool; extension enable/disable/install applies to every website on that PHP version. Database users are scoped to their linked database. MariaDB binds to localhost and uses one shared major version; migrating/downgrading existing data requires an owner backup and manual migration. Disabling or uninstalling a runtime does not purge database data.

## phpMyAdmin access

Settings includes **Enable phpMyAdmin access**, enabled by default. Disabling it
blocks direct requests, already open tabs and auto-login without stopping MariaDB
or disabling database creation, password changes or website connections. The choice
persists across restarts. Database creation requires at least one website because
each database is linked to a website; a disabled Create database button on a new
installation does not mean a reboot is required.

## Certificates

Website creation attempts Let's Encrypt only with valid email and explicit ACME terms consent. Otherwise, or if issuance fails, a replaceable self-signed certificate is used. Website certificate controls can request Let's Encrypt, import a matching certificate/private-key PEM plus optional CA bundle, create self-signed SSL, or remove SSL. Force HTTPS is independent and defaults off. Cloudflare Origin certificates require Cloudflare proxying for normal browser trust.

ACME HTTP-01 needs public DNS and reachable TCP 80; `certbot.timer` renews certificates. Assigning a panel subdomain is separate from website certificates. Certificate private keys are root-managed and never returned by APIs or the File Manager.

## Backups

The Backup page controls schedule, timezone, retention and rclone destinations. Enable file/database selection and exclusions per website; database backup applies to linked databases. Node modules/build/cache folders can be excluded with checkboxes. Local archives are always under `/nascp-backup/`; that path is not configurable. Remote copying retains the local backup if upload fails.

The native rclone wizard asks for provider-specific parameters through the GUI. Google Drive may require completing authorization in your browser. Real remote access requires your own provider account. Remote storage credentials stay server-side. Protect backups as credentials: archives may contain `.env`, private website files and SQL dumps. Keep separate server-level backups for panel authentication, configuration and disaster recovery. A website archive is not a complete VPS restore mechanism.

Automatic backup scheduling stays disabled until configured. Trash cleanup runs hourly and deletes recognized `.trash` items older than 30 days. Completely remove file bypasses Trash.

## MCP and NasAI

Enable MCP Management before enabling NasAI. Supply external provider URL, model and API key in AI Assistant settings, not chat. OpenAI-compatible endpoints must implement the expected chat/function-calling protocol. Anthropic and Gemini use their native adapters. Current load questions collect a real timestamped `top` snapshot. Review cards bind the proposed arguments to the session; they do not execute until approved.

Management tokens have mode, scope, expiry and destructive permissions. File access for NasAI is opt-in. Development can stage source proposals but cannot deploy them; the owner inspects the diff and applies the reviewed digest through `nascp_dev_apply`. Treat code changes as privileged work, including AI proposals. NasAI conversations are held in the browser and clear on reload; prompts and allowed tool observations are sent to the configured provider.

## Services and filesystem

| Location/service | Purpose |
| --- | --- |
| `/opt/nascp/` | Root-owned panel source, assets and installed VERSION |
| `/opt/nascp/runtimes/` | Side-by-side Node.js runtimes |
| `/srv/nascp/nas_ID/` | Website Linux user homes |
| `/var/lib/nascp/` | Private unprivileged panel credentials/settings |
| `/var/lib/nascp-agent/` | Private root helper metadata |
| `/etc/nascp/` | Root-managed panel TLS/policy |
| `/nascp-backup/` | Fixed private website backup storage |
| `nascp.service` | Unprivileged panel, enabled at boot |
| `nascp-agent.socket` | Restricted privileged helper socket, enabled at boot |
| `nascp-agent.service` | Root helper worker, activated by the socket |
| `nascp-trash-cleanup.timer` | Hourly Trash expiration |
| `nascp-backup.timer` | Optional scheduled website backups |

```bash
sudo systemctl status nascp nascp-agent.socket nascp-agent.service nginx --no-pager
sudo journalctl -u nascp.service -u nascp-agent.service -u nascp-agent.socket -n 100 --no-pager
sudo systemctl restart nascp
```

The agent socket should show **active (listening)**. Its service shows **active (running)** once activated; **inactive (dead)** before the first request can be normal while the socket is listening. A **failed** unit needs investigation. The agent listens on `/run/nascp-agent.sock`; HTTPS port 3907 belongs to the panel.

```bash
sudo systemctl is-enabled nascp-agent.socket
sudo systemctl enable --now nascp-agent.socket  # if stopped or disabled
sudo systemctl start nascp-agent.service       # explicitly activate the worker
sudo journalctl -u nascp-agent.service -f      # follow logs; Ctrl+C to stop viewing
```

Avoid restarting the agent during active installation/build/backup jobs. See the [usage guide](../USAGE.md#checking-the-nascp-agent) for the full status-check procedure.

The public bootstrap recommends a fresh VPS. Existing installations offer overwrite/repair, defaulting to No and requiring typed `OVERWRITE` confirmation; `--overwrite` still requires that confirmation. Repair backs up configuration to a private directory under `/var/backups/nascp-installer/`, replaces panel source/service files and preserves credentials, SQL/website data, runtimes and existing Nginx configuration. The configuration backup excludes website files, SQL data and runtime binaries. Repair is not an automatic migration, transactional upgrade/rollback or uninstall command. Back up website files, consistent SQL dumps, panel/helper metadata, certificates and service configuration before manually upgrading. There is currently no one-command full-server restore or rollback.

## Disk usage and logs

Fresh installers include logrotate with daily Nginx log rotation, a 10 MiB maxsize trigger and seven compressed rotations. The standard logrotate timer is enabled; the threshold is evaluated when rotation runs and is not a hard disk quota. Application uploads, database growth, backups, system journal and high-volume logs still require disk monitoring.
