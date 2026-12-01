# NasCP usage guide

**Built with AI. Featuring AI. Owned by you.**

This guide covers the current **1.0.1 release**, using both the web interface and the available terminal tools. UI names below use **English**, the default panel language. Indonesian can be selected in Settings.

For installation prerequisites, see [README.md](README.md). For the trust model and audit limitations, see [SECURITY.md](SECURITY.md) and [docs/SECURITY-AUDIT.md](docs/SECURITY-AUDIT.md).

## Contents

1. [Accounts, paths and example values](#1-accounts-paths-and-example-values)
2. [Installation and first access](#2-installation-and-first-access)
3. [Navigation, jobs and notifications](#3-navigation-jobs-and-notifications)
4. [Create and configure websites](#4-create-and-configure-websites)
5. [Static and PHP websites](#5-static-and-php-websites)
6. [Node.js applications](#6-nodejs-applications)
7. [WordPress](#7-wordpress)
8. [File Manager and Trash](#8-file-manager-and-trash)
9. [Databases and phpMyAdmin](#9-databases-and-phpmyadmin)
10. [Certificates and Force HTTPS](#10-certificates-and-force-https)
11. [Runtimes, PHP extensions and services](#11-runtimes-php-extensions-and-services)
12. [Website SSH access](#12-website-ssh-access)
13. [Backups, remote storage and restore](#13-backups-remote-storage-and-restore)
14. [Settings, 2FA and passkeys](#14-settings-2fa-and-passkeys)
15. [NasAI and BYOK](#15-nasai-and-byok)
16. [MCP clients and development proposals](#16-mcp-clients-and-development-proposals)
17. [CLI command reference](#17-cli-command-reference)
18. [Advanced CLI management through the root helper](#18-advanced-cli-management-through-the-root-helper)
19. [Logs, maintenance and troubleshooting](#19-logs-maintenance-and-troubleshooting)
20. [Limits and unsupported workflows](#20-limits-and-unsupported-workflows)

## 1. Accounts, paths and example values

NasCP manages a shared Linux VPS. Separate website users protect website files from other website users; CPU, RAM, disk capacity and networking remain shared.

| Account | Purpose | How you use it |
| --- | --- | --- |
| `root` / your sudo-capable VPS account | Server ownership, installation and recovery | SSH and administrative CLI commands |
| `admin` | Panel username and dedicated Linux administrator created by the installer | Panel login; Linux sudo if using that OS account |
| `nascp` | Unprivileged panel service | Service-managed; not a website/administrator login |
| `nas_0123456789` | Example website Linux user and website ID | Website SSH, website files and application processes |
| A database user such as `n012345_app` | Access to a particular linked database | Application database configuration and database clients |
| Your WordPress administrator | WordPress application administration | `/wp-admin/`; separate from NasCP login |

The initial panel password is the admin account password selected during installation. After the first successful panel authentication, NasCP keeps its own salted scrypt credential. Changing the Linux account password with `passwd` does not then change the panel password; use `nascp_pwd_reset` for the panel.

Throughout this guide:

- `203.0.113.10` is a documentation-only example server IP.
- `example.com` and `panel.example.com` stand for domains you own.
- `nas_0123456789` is an example ID. Obtain the actual ID from website details or a CLI snapshot.
- Runtime versions such as PHP `8.3`, Node.js `24` and MariaDB `11.8` are examples, not a claim that they are installed or the installer defaults.
- Replace example domains, IDs, database names, paths and addresses before running a command.

A website home normally contains:

```text
/srv/nascp/nas_0123456789/
├── public/      # Initial document root; initial Node working directory
├── private/     # Files not intended for direct HTTP serving
├── tmp/         # Website temporary files and PHP sessions
└── .trash/      # Created when files are moved to Trash
```

**GUI/MCP file paths are relative to that website home.** Use `public/index.html`, not `/public/index.html` or `/srv/nascp/nas_0123456789/public/index.html`. The File Manager may visually show a leading slash as a breadcrumb; that does not grant access to VPS `/`.

## 2. Installation and first access

### 2.1 Install on a fresh VPS

Supported installer targets are fresh Debian 12 or Ubuntu 24.04 LTS, amd64/arm64, with systemd. Use an interactive SSH terminal. If an existing NasCP/Nginx/PHP/MariaDB stack is detected, overwrite/repair defaults to No. Accept and type `OVERWRITE` to continue, or use `--overwrite` to select repair (typed confirmation is still required). A private configuration backup is created in `/var/backups/nascp-installer/`. NasCP source and service units are replaced; credentials, 2FA/passkeys, websites, SQL data, installed runtimes and existing Nginx configuration are retained. Stop panel tasks and independently back up website files and databases first. Configuration backup excludes website files, SQL data and runtime binaries. There is no automatic rollback.

After the repository and a stable GitHub release are published:

```bash
curl -fsSL https://raw.githubusercontent.com/mnasikin/nascp/main/install.sh | sudo bash -s --
```

If you are already root, replace `sudo bash` with `bash`. If curl is absent, install `ca-certificates` and `curl` from your OS packages first.

A minimal installation skips initial PHP, Node.js and MariaDB:

```bash
curl -fsSL https://raw.githubusercontent.com/mnasikin/nascp/main/install.sh | sudo bash -s -- --minimal
```

Useful options include `--overwrite`, `--without-php`, `--without-node`, `--without-mariadb`, `--php-version=8.3`, `--node-version=24`, `--mariadb-version=11.8`, `--with-letsencrypt`, `--version=1.0.1` and `--help`. See the README for the complete bootstrap options and verified download-only mode.

During installation:

1. The terminal opens a NasCP welcome screen.
2. The bootstrap verifies and extracts the selected release.
3. Choose runtime versions. **The value in brackets is the default; press Enter to accept it.**
4. At **NASCP PANEL LOGIN**, enter and confirm the password for `admin`. This also configures the dedicated Linux admin account; the root password is unchanged.
5. Allow package/runtime installation to finish. A failed optional runtime installation can leave the panel available while the installer reports an error.
6. Read the **NASCP ADMIN LOGIN** block. It shows the actual server URLs, username and which password to use. The password itself is not printed again.
7. Press Enter to return to the previous terminal. Login details are printed there as well.

Cancelling restores the original terminal screen. Package/account changes already made are not automatically rolled back; inspect a partial installation before retrying.

### 2.2 Open the panel

Open the URL printed by the installer, for example:

```text
https://203.0.113.10:3907
```

- Username: **admin**.
- Password: the panel login password entered during setup; if a usable Linux admin account already existed, use that account's current password for initial access.
- Successful login enters management directly. There is no first-login password-change dialog.
- Future panel password changes are through the CLI only.

Initial IP HTTPS uses a local certificate. Verify the public certificate `/etc/nascp/panel.crt` through your trusted SSH connection before trusting it in the browser. Never share the private key. A panel subdomain with trusted HTTPS can be assigned later.

Open TCP **3907** from your administration network. Website HTTP/HTTPS normally needs TCP **80/443**. Your VPS provider and OS firewalls are separate; the installer does not configure them for you.

### 2.3 Run a local demo without installing the panel

The local demo is for exploring the interface and simulated management workflows. It does not install a production control panel or serve the websites you create through a real web stack.

1. Use a regular, non-root Linux account with Git and Python 3.11 or later. Check with `id -u` (must not print `0`) and `python3 --version`. Nginx, PHP, Node.js and MariaDB are not required to start this preview.
2. Clone the repository, or open an existing checkout:

   ```bash
   git clone https://github.com/mnasikin/nascp.git
   cd nascp
   ```

3. Start the demo from the checkout root, without `sudo`:

   ```bash
   NASCP_DEMO=1 python3 -m nascp.server
   ```

4. On the first run, choose and confirm a 12–1024-character demo password in the terminal. Password input is hidden. The demo does not read your Linux admin password or create a Linux `admin` user.
5. Keep the process running and open **http://127.0.0.1:3907** in a browser on the same machine. Sign in as **`admin`** with the demo password. Use HTTP for the default local demo; its loopback listener does not require a TLS certificate.
6. The initial demo has no websites or runtimes. In **Runtime & Services**, simulate installation of a runtime before creating a website that requires it. Explore website details, File Manager and other controls through the GUI.
7. Press **Ctrl+C** to stop. Restart with the same command and working directory to keep your saved credentials and demo state.

If port 3907 is already in use, select another local port:

```bash
NASCP_DEMO=1 python3 -m nascp.server --port 3908
```

Then open **http://127.0.0.1:3908**. Do not stop an installed production service merely to free the default demo port.

To reset the demo password, stop the process, run the following from the same checkout, then start it again:

```bash
NASCP_DEMO=1 python3 -m nascp.server --set-password
```

This changes the demo credential only when using the same demo data directory. Installed VPS recovery commands are separate. If you set `NASCP_DATA`, reuse that same value for startup and password reset. Otherwise, data lives in `.nascp/` inside the checkout, including authentication, notifications and website files. Keep this directory private and out of Git. File Manager operations really modify those files; simulated provisioning is not a general-purpose sandbox. Optional configured AI providers still receive requests and may charge for usage. Passkey testing requires the documented trusted HTTPS panel-domain setup rather than the default HTTP preview.

**Running the demo over SSH:** start it as a non-root account on the remote Linux machine using the instructions above. Leave its listener on `127.0.0.1`. In a second terminal on your own computer, replace the SSH account and hostname below and open a tunnel:

```bash
ssh -N -L 3908:127.0.0.1:3907 USER@SERVER
```

Keep both terminals open and visit **http://127.0.0.1:3908** on your computer. Stop the tunnel with Ctrl+C when finished. If the remote demo uses a different port, change the final `3907` accordingly. No public demo port or firewall rule is needed.

## 3. Navigation, jobs and notifications

### 3.1 Main pages

| Page | URL path | Purpose |
| --- | --- | --- |
| Overview | `/overview` | Server metrics, website summary and recent activity |
| Websites | `/websites` | Create websites and open their details |
| Databases | `/databases` | Linked database management and phpMyAdmin sign-on |
| Runtimes & Services | `/runtimes` | Runtime versions, PHP extensions and Let's Encrypt support |
| Backup | `/backups` | Global schedule, retention, remotes and archives |
| AI Assistant | `/ai-assistant` | NasAI chat and external AI provider settings |
| MCP | `/mcp` | Management/Development modes, tokens and proposals |
| Activity | `/activity` | Recent management events |
| Settings | `/settings` | Language, panel subdomain and optional login factors |
| All notifications | `/notifications` | Full notification list, also linked from the bell |

Website detail URLs start with `/website/WEBSITE_ID`. Their tabs include configuration, File Manager, databases, backup, logs and deletion, plus PHP settings or the Node.js application tab when applicable.

Save form changes before leaving a page. If you choose to discard, those edits are not submitted. Changing a database in its dialog does not save a different website/settings form.

### 3.2 Background jobs

Many system operations are queued and processed serially to keep VPS resource use low. A request being accepted means the job was queued, not that installation has finished.

1. Click the notification bell.
2. The modal shows the latest **five** notifications.
3. Click a running job to inspect live output.
4. Choose **Show all notifications** for the full list.
5. Use **Mark as read** for finished items or **Mark all as read** for completed/failed notifications.

Running output updates live. Successful output is not kept as a permanent log; a completed notification retains status/read controls. Error output is retained. If a log is already open when a job completes, it stays visible until you close it. Closing a live-log modal does not cancel the underlying job.

Check a job's final status before creating a website that depends on a newly installed runtime or feature. Controls may be disabled while conflicting work is running.

## 4. Create and configure websites

### 4.1 DNS preparation

Create a DNS A record for your domain pointing at the VPS IPv4 address. Do not add AAAA unless IPv6 routing and listeners are configured. DNS changes happen at your DNS provider; entering a domain in NasCP does not create its DNS records.

A website domain must be unique and cannot be the panel's assigned subdomain. Use a hostname such as `example.com`, not an `https://` URL or a path.

### 4.2 Create a website in the GUI

1. Install any required runtime in **Runtimes & Services** first. Static HTML needs no PHP/Node runtime.
2. Open **Websites → Add website**.
3. Enter the domain and select Static HTML, PHP, Node.js or WordPress.
4. Select an installed runtime version where required.
5. For a non-WordPress website, optionally enable creation of a linked database and enter its name/password. MariaDB must be installed.
6. For WordPress, complete the WordPress fields described below; it creates its own database.
7. For a public Let's Encrypt attempt, enter a valid ACME email and explicitly agree to the ACME terms.
8. Submit and follow its notification until completion.

Provisioning creates a Linux user, a private website home and a managed Nginx configuration. Node.js apps start **stopped**. Automatic certificate handling uses a self-signed fallback if consent/email is absent or issuance fails. Force HTTPS remains a separate option.

A status such as provisioning or error is not a working website. Read the failed job before retrying or deleting a partially created website. The website status is configuration state, not an end-to-end HTTP health check.

### 4.3 Website details

Click a website's domain to open its detail tabs. Record its ID and home path. Configuration can change the installed runtime/version, document root and Force HTTPS. The document root must be `public` or a directory beneath it, such as `public/dist`; create the directory before selecting it.

Saving a runtime change may restart/reload the relevant service. PHP settings remain scoped to that website pool. For Node.js, document root and working directory are separate concepts.

### 4.4 Pause, resume and delete

**Pause** makes the site return HTTP 503 and stops a managed Node app when applicable. It does not remove files or databases. Resume the website before starting its Node app again; use the app's Start control if it remains stopped.

**Delete website** removes its Linux user/home, managed Nginx/PHP configuration, SSH authorization and Node service/PM2 config. Confirm the exact domain. Linked databases require explicit deletion consent; the operation is not the same as moving a file to Trash. Download an independent backup first. Existing backup archives follow their own retention policy and are not a substitute for checking recovery data before deletion.

## 5. Static and PHP websites

### 5.1 Static HTML

1. Create a Static HTML website.
2. Open its **File Manager** tab; it starts in the configured document root.
3. Upload or edit `public/index.html` and related assets.
4. Open the site's HTTP/HTTPS link.

Static websites do not execute PHP. Change to an installed PHP runtime if the application requires it.

### 5.2 PHP deployment

1. Install the required PHP version and extensions under **Runtimes & Services**.
2. Create/select a PHP website and its installed version.
3. Upload the application through File Manager or website SSH.
4. Set its document root to the application's public entry directory. For example, an application may need `public/project/public` rather than its source/configuration directory.
5. Create a linked database if needed and put credentials in the application's configuration.
6. Run application-specific dependency installation/migrations as the website user, not root. NasCP does not install Composer or run arbitrary framework deployment commands for you.
7. Check **Logs** and test an actual page.

### 5.3 Per-website PHP configuration

Open the website's **PHP configuration** tab. It provides:

- Memory limit, maximum uploaded file size and POST size.
- Execution/input timeouts and Nginx/FastCGI timeout.
- Advanced FPM/request limits, maximum input variables/files and session lifetime.
- Timezone and file-upload/error-display/error-log flags.

**Upload limit must be lower than POST size; POST size must not exceed memory limit.** A PHP/FPM timeout value of zero disables the corresponding supported timeout; it is not a resource quota. Displaying errors on a public site can expose application details. Use logs for routine investigation.

Save the settings and wait for the configuration job. These are FPM settings for this website; they do not redefine every PHP CLI invocation. High worker counts and memory limits can exhaust a small VPS.

## 6. Node.js applications

### 6.1 Configuration

Create a Node.js website using an installed version, then open **Configuration**:

| Setting | Meaning |
| --- | --- |
| Document root | Initially `public`; must remain inside that directory tree |
| Working directory | Where `package.json` and `.env` are read; initially `public`; empty means website home |
| Startup mode: npm script | Run the named npm script, normally `start`; no startup filename is required |
| Startup mode: file | Run a selected entry file; paths are relative to website home, e.g. `public/server.js` |
| Empty startup file | Falls back to npm `start` mode |

Upload `package.json`, lockfile and source to the selected working directory. In File mode, entering `server.js` means the file at website-home `server.js`, not automatically `public/server.js`.

The app should listen on the **`PORT` environment variable supplied by NasCP**, normally on loopback. For example, an Express application can use:

```javascript
app.listen(Number(process.env.PORT), '127.0.0.1');
```

Nginx proxies Node website requests to the assigned app port; the application controls static-file serving. A document-root change alone does not change the npm working directory or teach a Node app to serve its build output.

### 6.2 Install, build, start

Use the website's **Node.js app** tab:

1. Choose `npm install` or `npm ci`.
2. Leave additional packages blank to use `package.json`; otherwise enter space-separated npm package names such as `express` or `@scope/package@1.0.0`.
3. Enable **Include devDependencies** if the build needs tools declared there.
4. Click **Install packages** and inspect its notification.
5. If your project has a build step, click **Run build**. It runs `npm run build` from the working directory.
6. After successful install/build, explicitly choose **Start**.
7. Use **Stop** or **Restart** as needed.

`npm ci` needs a compatible lockfile and does not accept additional package names. URL/git dependencies and command-line flags cannot be entered as additional package arguments in the panel. A project without a build script does not need the Run build action.

Installing dependencies and building preserve app state: a stopped app stays stopped; these operations do not by themselves mark it running. Both commands run as the website user and may execute that application's lifecycle/build scripts. They still consume shared VPS resources.

### 6.3 Environment and lifecycle

Manage `.env` in File Manager, in the app's working directory, then restart the app to load changes. There is no separate plaintext environment-variable form. Variables reserved for NasCP's runtime, including its assigned port/path and memory options, are not overridden from the app `.env`.

NasCP generates a single-instance PM2 configuration and a systemd service. An app started through the panel is enabled for reboot; Stop disables it until started again. Use the panel/helper for lifecycle changes so saved running state stays consistent. Do not start a second root-owned PM2 daemon for the same app.

**Remove app** removes its service/PM2 configuration and converts the site to a paused static configuration while retaining website files and databases. This differs from deleting the website.

## 7. WordPress

### 7.1 One-click installation

Before creation, install MariaDB and PHP **8.3 or newer** with the PHP MySQL extension enabled for FPM and CLI.

1. Choose **WordPress** when adding a website.
2. Enter domain, site title, WordPress admin username, admin email and a 12–128 character password.
3. Choose the installed PHP version.
4. Complete optional certificate consent/email fields if requesting Let's Encrypt.
5. Follow the installation notification.
6. Open the WordPress admin link, normally `http://example.com/wp-admin/` or its configured HTTPS equivalent.

WordPress gets its own linked database. Its administrator is separate from `admin` in NasCP. NasCP does not keep a readable copy of the WordPress admin password in website metadata.

### 7.2 WP-CLI over SSH

WP-CLI is installed persistently as `wp`. Switch to the website user before using it:

```bash
sudo su -l nas_0123456789
cd ~/public
wp --info
wp core version
wp plugin list
wp theme list
exit
```

The wrapper selects the PHP CLI version associated with that PHP website user. Run WordPress changes deliberately as that user; do not work around ownership problems by running WP-CLI as root. Replacing a self-signed certificate or enabling Force HTTPS does not automatically rewrite every application URL; update WordPress/application URL settings for an HTTPS migration and check for redirect loops.

## 8. File Manager and Trash

Open **Websites → domain → File Manager**. It is scoped to the current website and initially opens that website's document root; you do not select an unrelated site from a global File Manager page.

### 8.1 Browse, upload and edit

- Click directories or breadcrumbs to navigate.
- Use search and the hidden-files option to find files such as `.env`.
- Use **Upload** or drag files onto the drop zone. Uploads are chunked.
- Select a text file, edit it, then explicitly save.
- Download a file when you need a local copy; binary/large files are not text-editor inputs.
- Confirm discarding unsaved edits before navigating away.

Current limits include a **256 KiB text editor**, **256 MiB file upload/output-archive limit**, and archive expansion limits of **512 MiB / 10,000 entries**. Large transfers or deployments may be more practical over website SSH. Do not assume that a successful upload also ran dependency installation or started an app.

### 8.2 Item actions

Right-click an item or open its three-dot menu. Available actions depend on the item and selection: create file/folder, rename, copy/cut/paste, compress, extract, download, permissions and delete. Multi-selection enables supported batch operations.

Compression supports `.zip` and `.tar.gz`. Extract into a relative destination directory; opt in to overwriting only when intended. The file API rejects traversal, special archive entries and symlinks, including a symlink in the destination chain. Creating/copying/moving a file does not silently overwrite an existing target.

Permissions use ordinary Unix modes such as `640` or `750`; setuid/setgid modes are not allowed. Avoid changing all files to `777`: it breaks the intended file-access model.

### 8.3 Delete and restore from Trash

1. Choose **Delete**.
2. Use the **Yes/No** confirmation.
3. Leave **Completely remove file** unchecked to move the item into `.trash`.
4. Check it only for immediate permanent deletion.

Trash preserves the item for **30 days**; an hourly cleanup timer removes expired recognized items. Hidden-file viewing lets you browse `.trash`. Each operation has a timestamped container with `original-path.json` and `files/`. Move the desired item from `files/` back to a suitable home-relative destination; check the recorded original path and resolve conflicts first. This is a file move, not a one-click restore of an entire deleted website.

Items already in `.trash` require permanent removal if you want to delete them there. Trash and application data share your VPS disk.

## 9. Databases and phpMyAdmin

### 9.1 Create and connect

Use the global **Databases** page or the website's **Databases** tab:

1. Ensure MariaDB is installed.
2. Choose **Create database** and the associated website.
3. Enter a suffix using lowercase letters, numbers and underscores, starting with a letter, up to 24 characters.
4. Choose a 12–128 character database password.
5. After the job completes, copy the actual database/user names shown by NasCP into your application configuration.

NasCP prefixes names to associate them with the website. For example, suffix `app` for the sample ID can become `n012345_app`; do not assume an application should connect to a database literally named `app`.

Typical application values are host `localhost`, port `3306`, the displayed database name/user, and your chosen database password. MariaDB is bound to loopback and database users are scoped to their own database. Do not expose port 3306 merely to use the panel's phpMyAdmin.

### 9.2 Change a password or delete a database

**Change password** updates MariaDB credentials; update the application's configuration as well. The panel cannot reveal the old password.

**Delete database** requires its exact displayed name and permanently drops that database/user. This does not move SQL data to Trash. Back it up before deletion.

### 9.3 phpMyAdmin sign-on

In **Settings → phpMyAdmin**, **Enable phpMyAdmin access** is on by default.
Turn it off to block both auto-login and direct phpMyAdmin requests, including
already open tabs. MariaDB, website database connections and database management
in NasCP continue to work. The setting persists across panel/server restarts;
turn it back on to allow phpMyAdmin access again. Disabling access does not
uninstall phpMyAdmin or stop its PHP runtime.

If not installed, choose **Install phpMyAdmin** and wait for completion. It uses its supported PHP runtime/extensions and can block uninstalling components it needs.

Click **Auto-login phpMyAdmin** for a database. A new tab opens using a one-use, short-lived ticket and a temporary scoped database account. No manual database password entry is required for this panel sign-on. Keep the panel session active, allow the new tab, and request a fresh sign-on if the ticket expires. Avoid bookmarks to the one-use sign-on URL.

## 10. Certificates and Force HTTPS

Website SSL and panel-domain SSL are separate settings.

### 10.1 Website certificates

Open website details → **Website certificate**, or the certificate action in the website list:

| Type/action | What to provide or expect |
| --- | --- |
| Let's Encrypt | Correct public DNS, reachable HTTP port 80, ACME email and explicit terms consent |
| Staging test | Validates against the ACME staging service without replacing the active production certificate |
| Custom SSL | Certificate/full-chain PEM, matching unencrypted private-key PEM and optional intermediate CA bundle |
| Self-signed SSL | Generates a replaceable local website certificate; browsers will warn |
| Remove certificate | Removes active website SSL and disables Force HTTPS |

Custom imports support premium/private/Cloudflare Origin certificates with a matching key and hostname validity. A successful import does not mean a private/Origin CA is browser-trusted. Cloudflare Origin certificates normally require Cloudflare's proxy for public browser access. NasCP does not configure your Cloudflare zone or upload certificates to your provider.

Private keys are root-managed and are not shown again in the File Manager. To replace an expiring custom certificate, import the replacement yourself; automatic renewal applies to managed Let's Encrypt certificates, not arbitrary custom PEM files.

### 10.2 Force HTTPS

In website configuration, enable **Force HTTPS** only after a certificate is active, then save. Disable it to keep HTTP access. HTTPS availability and HTTP-to-HTTPS redirection are independent; issuing/importing a certificate does not force every website to redirect.

If the application also performs redirects, verify its canonical URL and proxy settings. Some applications intentionally remain on HTTP.

### 10.3 Renewal

Let's Encrypt support installs Certbot and its renewal timer when requested. HTTP-01 uses a root-managed challenge directory, including for Node apps and paused websites. Keep DNS and port 80 valid for renewal.

```bash
sudo systemctl status certbot.timer
sudo certbot renew --dry-run
sudo journalctl -u certbot.service -n 100 --no-pager
```

The dry run contacts the ACME staging service; it is not an offline test.

## 11. Runtimes, PHP extensions and services

### 11.1 Add or remove runtime versions

In **Runtimes & Services**, choose the PHP, Node.js or MariaDB version. The action automatically changes between **Install** and **Uninstall** according to whether that version is installed.

- PHP and Node.js versions can coexist. Installing one does not switch every website to it; change each website's configuration separately.
- A version in the catalog is not necessarily installed. Website creation/configuration requires an installed version.
- Deprecated releases remain selectable with a warning where packages are available; they may no longer receive upstream security updates.
- A runtime still used by websites, phpMyAdmin or a compatibility supervisor cannot be removed until those dependencies are changed.
- Very old Node versions can require an additional modern Node runtime for the PM2 supervisor.
- MariaDB is a single shared server. Do not treat uninstall/reinstall as a way to downgrade existing databases. NasCP retains data and blocks unsupported major changes.

Watch the installation notification. On a small VPS, install only the versions you need and avoid several active FPM/Node processes competing for memory.

### 11.2 PHP extensions

The extension table is on **Runtimes & Services**. Select an installed PHP version, inspect FPM/CLI state, then Install, Enable, Disable or Uninstall a listed extension as allowed.

These changes affect all websites on that PHP version. Dependency blockers protect extensions used by linked databases/phpMyAdmin. Built-in runtime components are not arbitrary uninstallable modules. The UI accepts the supported extension catalog, not arbitrary PECL or shell commands.

### 11.3 Service checks from the terminal

Use the actual installed PHP version and website ID:

```bash
sudo systemctl status nascp nascp-agent.socket nginx mariadb
sudo systemctl status php8.3-fpm
sudo systemctl status nascp-nas_0123456789
sudo nginx -t
```

A PHP FPM version with no active pools may be stopped intentionally. An inactive Node service can be normal for an app that has not been started. These are not sufficient by themselves to conclude provisioning failed.

## 12. Website SSH access

### 12.1 Enable a public key in the GUI

1. Generate/use a key on your own computer, for example `ssh-keygen -t ed25519`.
2. Copy the **public** key, normally `~/.ssh/id_ed25519.pub`.
3. Open the website's **SSH** control.
4. Enable SSH and paste the complete public-key line. Multiple keys can be provided as separate lines.
5. Save and wait for the job.
6. Connect from your computer:

```bash
ssh -i ~/.ssh/id_ed25519 nas_0123456789@203.0.113.10
```

Never paste the private key. Website SSH permits public-key authentication and an interactive terminal; password authentication and forwarding/tunnelling are disabled by the website policy. Keys are root-managed under `/etc/ssh/nascp-authorized-keys/`; editing an app's `~/.ssh/authorized_keys` does not replace that policy.

To revoke access, remove the key or disable website SSH in the same control. Disabling direct SSH does not remove the server administrator's ability to switch user.

### 12.2 Administrator user switch and file transfer

From your server owner/sudo shell:

```bash
sudo su -l nas_0123456789
pwd
cd ~/public
ls -lah
exit
```

For an enabled website SSH account, you can also upload from your computer:

```bash
scp -i ~/.ssh/id_ed25519 ./index.html nas_0123456789@203.0.113.10:public/index.html
```

Website SSH is an ordinary Linux user session. Seeing directory names under `/`, or reading world-readable OS files, is expected. Other website homes and NasCP credentials remain protected by permissions. Do not add website users to `sudo`, `nascp` or `www-data`, or make their homes world-readable.

## 13. Backups, remote storage and restore

### 13.1 Global schedule and retention

Open **Backup**:

1. Select whether automatic backups are enabled.
2. Set retention in days, daily time and timezone.
3. Configure a remote if desired, then enable remote copying.
4. Save the configuration.

The scheduler only processes websites with backups enabled individually. Enabling a global schedule alone does not select all websites. Times use the configured timezone; inspect the timer when changing schedules.

Local backups are fixed at **`/nascp-backup/`**. There is no GUI/CLI/MCP option to relocate that root. Retention runs with backup processing, with the most recent local archive retained for a live site. Remote retention applies to tracked uploaded archives, not unrelated files in your remote account.

### 13.2 Per-website backup selection

Open **Websites → domain → Backup**:

1. Enable website backups.
2. Select website files, linked databases, or both.
3. Select folder names to skip: `node_modules`, `.next`, `.nuxt`, `.output`, `dist`, `build`, `.cache`, `coverage` and `.trash` are available choices.
4. Enter any custom home-relative exclusions, one per line, such as `public/cache`.
5. Save, then use **Backup now** for a manual run.

A selected folder name is excluded wherever it occurs in the backed-up tree. Excluding build output means it must be rebuilt after restore; excluding uploaded user content can make the backup incomplete for recovery. Select at least files or an available linked database.

### 13.3 Remote storage wizard

Install rclone from the Backup page when needed. Add a remote name, backend and destination path, then answer the provider-specific fields in the GUI:

| Backend | Preparation |
| --- | --- |
| Google Drive | Your own Google authorization; follow the wizard's browser/headless authorization instructions |
| S3 | Provider/endpoint, region, bucket/path and your access credentials as requested |
| FTP / FTPS | Server, port, account and TLS settings; choose encryption when supported |
| WebDAV | Endpoint, provider-specific options and credentials |

Secrets are masked and retained server-side. Complete the wizard, run its connection test and confirm the remote is ready before enabling remote backups. Remote folders/buckets and provider permissions must be suitable for creating, listing and deleting the backup objects NasCP manages.

A failed upload retains the local archive and reports an error. Check both the job result and the remote destination. Remote storage is not guaranteed merely because a local archive exists. Removing a remote configuration does not automatically delete all files previously uploaded there.

### 13.4 Download and understand archives

Use the local archive table in Backup or the website Backup tab to download an archive. A downloaded website backup contains selected data in this layout:

```text
manifest.json
files/public/...
files/private/...
databases/DATABASE_NAME.sql.gz
```

Contents depend on the selected file/database options and exclusions. Archives can contain `.env`, application configuration, private website files and database data. Store downloads privately, outside any public document root. They are not a full-server image or a replacement for backing up NasCP's own state/certificates.

### 13.5 Restore workflow

There is currently **no one-click GUI/CLI restore command**. A manual recovery should:

1. Keep an independent copy of the archive and read `manifest.json`.
2. Put the affected app in maintenance mode or stop/pause it as appropriate. Take a current backup before overwriting anything.
3. Confirm whether you are restoring the same existing website or migrating to a new website/ID. A new website may have different database names, ports and ownership.
4. Inspect the archive, then extract trusted data into a new staging directory as the website user, not root. Backups may preserve symlinks; inspect them rather than blindly following/restoring paths outside the website home. File Manager extraction rejects archives with links.
5. Copy only the intended application files into their correct website-relative destinations, retaining appropriate permissions and Nginx access. Do not move `manifest.json` or SQL dumps into public web content.
6. Import the selected SQL dump into the correct database. NasCP dumps include database-selection statements; a dump for an old database name is not automatically redirected by passing a different database on the command line.
7. Update `.env`/`wp-config.php` or equivalent configuration for any changed database/user/URL values.
8. Reinstall excluded dependencies and rebuild excluded output as the website user.
9. Start the app, test HTTP/HTTPS and database access, then resume traffic.

For a reviewed dump restoring its **original database name on the same server**, a server owner can import it through the local administrative socket:

```bash
gzip -dc /secure/staging/databases/DATABASE_NAME.sql.gz | sudo mariadb --protocol=socket
```

That command executes the SQL in the dump and can replace existing data. Review names/content first. If migrating to different database names, adapt/import the dump deliberately; there is no automatic panel metadata remapping.

### 13.6 Scheduler inspection

```bash
sudo systemctl status nascp-backup.timer
sudo systemctl list-timers --all nascp-backup.timer
sudo journalctl -u nascp-backup.service -n 100 --no-pager
```

For an immediate run of the configured scheduled-backup process:

```bash
sudo systemctl start nascp-backup.service
```

This processes the configured enabled sites when the global schedule is enabled. To back up a particular site manually, use its GUI action or the `backup_run` helper operation below. Scheduler locking serializes work with other administrative operations.

## 14. Settings, 2FA and passkeys

### 14.1 Language

Change the panel language only in **Settings**. The preference is stored in that browser. It changes panel UI wording, not package output, your file contents or application logs. NasAI receives the selected panel language.

### 14.2 Assign a panel subdomain

1. Create an A record for `panel.example.com` pointing to the VPS.
2. Make ports 80/443 reachable.
3. In **Settings → Control panel address**, choose the subdomain action.
4. Enter the hostname, ACME email, request type and explicit terms consent.
5. Submit and inspect its notification.
6. Use `https://panel.example.com` after successful production configuration. Sign in again on that hostname.

IP HTTPS on port 3907 remains available. The panel subdomain must not already be a website domain. A staging test does not publish a staging certificate as your active panel address. Replacing/removing a panel domain leaves the fallback IP access; a new hostname requires new passkey registrations for that hostname.

### 14.3 Authenticator 2FA

In **Settings → Security Settings**:

1. Choose **Enable 2FA**.
2. Reauthenticate with the current panel password, and a fresh authenticator code if already required for a security operation.
3. Scan the QR code or enter the displayed secret into your authenticator.
4. Enter the current six-digit code to finish activation.
5. Confirm that subsequent login requires the second factor.

An unfinished setup is not enabled. Keep a way to access the VPS owner CLI in case the authenticator is lost. Use the disable action with current credentials when intentionally removing 2FA. Codes are short-lived and replay-protected; verify the device/server clock if codes fail.

### 14.4 Passkeys

Use a browser-trusted HTTPS **hostname**, not IP-only or plain HTTP access. The browser/device must support WebAuthn and user verification.

1. Choose **Add passkey**, enter a name and reauthenticate.
2. Complete the browser/device enrollment dialog.
3. Use **Sign in with a passkey** on the same panel hostname.
4. Delete a passkey from Settings if it is lost or no longer trusted.

The private key remains with your authenticator; NasCP stores the public credential. Up to ten named passkeys are supported. With both 2FA and passkeys enabled, password **or** passkey is the primary factor, followed by the authenticator code. Adding a passkey does not bypass enabled TOTP.

### 14.5 CLI recovery

From an interactive root/sudo server terminal:

```bash
sudo nascp_pwd_reset
sudo nascp_security_reset
sudo nascp_security_reset --2fa
sudo nascp_security_reset --passkeys
```

- Password reset asks for a new panel password twice and restarts the panel. It leaves optional factors configured and does not change Linux account passwords.
- Security reset asks for confirmation, preserves the panel password and removes all or the selected optional factors.
- These operations revoke affected panel sessions/challenges. A password-generation change also invalidates existing MCP tokens/NasAI activation tied to the old generation; recreate/reconfigure them after signing in.
- Recovery is not exposed through MCP or NasAI. Do not delete the authentication SQLite file to bypass login.

## 15. NasAI and BYOK

NasAI is NasCP's optional AI Assistant. It uses external models configured by you, not an independently trained model. **BYOK means Bring Your Own Key**: provider access and any provider charges belong to your selected account.

### 15.1 Enable and configure

1. Open **MCP** and enable **Management**.
2. Open **AI Assistant** and enable external AI.
3. Select OpenAI-compatible, Anthropic or Gemini.
4. Enter the compatible API base URL, provider model ID and your own API key.
5. Decide whether to allow website file operations and destructive actions.
6. Save the configuration and send a simple request.

The adapter defaults are:

| Provider | Default API base URL |
| --- | --- |
| OpenAI-compatible | `https://api.openai.com/v1` |
| Anthropic | `https://api.anthropic.com/v1` |
| Gemini | `https://generativelanguage.googleapis.com/v1beta` |

Use the base URL expected by your provider/adapter, not an individual completion endpoint. Choose an available model that supports the relevant function-calling protocol.

NasAI's panel bridge does not require pasting a separately created external-client MCP token into chat. Management mode must remain enabled. Disabling it prevents NasAI operation.

API keys are configured in the form, not chat. A blank key field can preserve the existing key for the same provider/base URL. Changing provider/endpoint requires a suitable key for that endpoint; use the key-removal control when intentionally clearing it. Public providers should use HTTPS. The special loopback-HTTP allowance is for owner-configured local services, not an HTTP URL on a public host.

### 15.2 Chat and review cards

Examples:

```text
What is the current server load?
List my websites and their installed runtime versions.
Create a static website for example.com.
Read public/index.html for example.com and propose an updated heading.
Run the build for my Node.js website.
```

The assistant may ask for missing settings, such as a domain or database choice. Current-load requests collect a real timestamped `top` observation. A proposed website should use an installed runtime unless you explicitly request installing another version.

**Apply** executes the exact reviewed arguments; **Reject** discards that proposal. Check domain/ID, file path, full replacement file content, database selection and destructive effects before applying. Being proposed or queued is not proof of successful completion; inspect the resulting job. Files require the file-permission option and website-relative paths.

Chat Markdown is rendered safely; it is not executable HTML. **Chat history is not saved and clears on reload.** Prompts and authorized tool observations are sent to your selected external provider. The panel still works if AI is disabled or unavailable.

## 16. MCP clients and development proposals

### 16.1 Modes and tokens

Use the separate **MCP** page:

| Mode | Endpoint | Access model |
| --- | --- | --- |
| Management | `/mcp/management` | Website/runtime/feature operations within token scope and destructive permission |
| Development | `/mcp/development` | Read permitted panel source and stage proposals; no direct live deployment |

1. Enable the required mode.
2. Create a token with a descriptive name and expiry, 1–90 days.
3. For Management, choose all websites or specific allowed websites. Global operations require all-websites scope.
4. Enable destructive permission only where required.
5. Copy the token immediately; it is displayed once. Store it in your client's private configuration.
6. Use the generated client configuration as a starting point. Revoke the token when no longer needed.

Mode, token expiry, scope and password generation are enforced by the server. Development tokens do not inherit website-management access. A request for server load uses the fixed read-only load tool; Management needs all-websites scope for that server-wide view.

### 16.2 Remote HTTP client configuration

For a compatible client, adapt the generated configuration to its expected format, for example:

```json
{
  "mcpServers": {
    "nascp_management": {
      "url": "https://panel.example.com/mcp/management",
      "headers": {
        "Authorization": "Bearer YOUR_MCP_TOKEN"
      }
    }
  }
}
```

Use a verified TLS endpoint. IP access needs the trusted panel public certificate in a client that supports custom CA trust. Do not disable certificate verification to solve a name/CA mismatch. Different clients have different configuration schemas; the server endpoint and bearer token remain the essential values.

### 16.3 Optional stdio bridge

`nascp_mcp_stdio` is a Python standard-library bridge for clients that start an MCP process over stdio. On an installed server it is in `/usr/local/bin`; on another client machine, obtain the reviewed `bin/nascp_mcp_stdio` script and run it with Python 3.

Its environment variables are:

| Variable | Value |
| --- | --- |
| `NASCP_MCP_URL` | Full HTTPS Management or Development endpoint |
| `NASCP_MCP_TOKEN` | The token for that mode |
| `NASCP_MCP_CA` | Optional path to a trusted panel public certificate |

For a terminal session, read the token without putting it literally into shell history:

```bash
export NASCP_MCP_URL='https://panel.example.com/mcp/management'
read -r -s -p 'MCP token: ' NASCP_MCP_TOKEN
printf '\n'
export NASCP_MCP_TOKEN
nascp_mcp_stdio
```

The bridge then expects JSON-RPC messages on stdin; it is normally launched by an MCP client, not used as an interactive chat command. For local panel-CA access, set `NASCP_MCP_CA` to your verified public certificate file. Keep tokens/environment/client files private; clear the session variable with `unset NASCP_MCP_TOKEN` when done.

### 16.4 Development review and application

1. Let the Development client read permitted source and create a proposal.
2. Open the proposal/diff in the MCP page.
3. Inspect the entire code change and the exact digest shown by NasCP.
4. Use the displayed commands from the server owner terminal:

```bash
sudo nascp_dev_apply PROPOSAL_ID SHA256 --check
sudo nascp_dev_apply PROPOSAL_ID SHA256 --apply
```

Replace both placeholders with the actual proposal ID and 64-character digest. `--check` verifies the reviewed proposal and syntax without applying it. `--apply` applies that exact content, restarts services and performs its health check; its rollback covers the managed source operation, not arbitrary application data migration. Finish active jobs and maintain an independent backup before live code changes. There is no browser or MCP tool that directly deploys a proposal without the owner CLI.

## 17. CLI command reference

These are the installed NasCP administration commands:

| Command | Purpose |
| --- | --- |
| `sudo nascp_pwd_reset` | Set a new panel password interactively, then restart the panel |
| `sudo nascp_security_reset [--all\|--2fa\|--passkeys]` | Reset optional factors while preserving the password |
| `sudo nascp_admin_setup` | Create a missing regular Linux admin account and ensure sudo membership; does not reset an existing usable account |
| `sudo nascp_security_setup` | Install distribution FIDO2/QR support for deployments missing it |
| `sudo nascp_dev_apply ID DIGEST --check` | Review/validate a staged Development proposal |
| `sudo nascp_dev_apply ID DIGEST --apply` | Apply the exact owner-reviewed source proposal |
| `nascp_mcp_stdio` | Optional environment-configured verified-TLS stdio bridge |

There is no installed all-purpose `nascp create`, `nascp restore` or `nascp upgrade` command. Use the GUI/MCP or the advanced root-helper interface below for supported administrative operations.

Useful Linux/service inspection commands:

```bash
sudo systemctl status nascp nascp-agent.socket nginx mariadb
sudo systemctl is-enabled nascp nascp-agent.socket
sudo journalctl -u nascp.service -n 100 --no-pager
sudo journalctl -u nascp-agent.service -n 100 --no-pager
sudo systemctl restart nascp.service
sudo systemctl list-timers --all
free -m
df -h
top -b -n 1
sudo ss -ltnp
```

### Checking the NasCP agent

The agent is socket-activated. Check the listening socket and worker separately:

```bash
sudo systemctl status nascp-agent.socket nascp-agent.service --no-pager
sudo systemctl is-active nascp-agent.socket
sudo systemctl is-enabled nascp-agent.socket
```

- `nascp-agent.socket`: expect **active (listening)** and **enabled** for automatic startup after reboot.
- `nascp-agent.service`: expect **active (running)** after a panel request activates it. **Inactive (dead)** before the first request can be normal if the socket is listening; **failed** requires investigation.
- The agent uses `/run/nascp-agent.sock`, a private Unix socket, rather than TCP port 3907. Port 3907 belongs to the web panel.

To start the worker explicitly and inspect its logs:

```bash
sudo systemctl start nascp-agent.service
sudo systemctl status nascp-agent.service --no-pager
sudo journalctl -u nascp-agent.service -u nascp-agent.socket -n 100 --no-pager
# Follow new agent messages; Ctrl+C stops viewing the logs.
sudo journalctl -u nascp-agent.service -f
```

If the socket is disabled or stopped, enable and start it:

```bash
sudo systemctl enable --now nascp-agent.socket
```

Do not restart the agent while installation, build or backup jobs are running. If it fails, inspect the journal before restarting it or changing permissions.

Do not start the public production panel by running a second `server.py` process as root. The installed systemd service supplies its unprivileged user, production state directory and hardening.

## 18. Advanced CLI management through the root helper

### 18.1 Interface and permissions

The installed administrative helper is:

```text
/usr/bin/python3 -I /opt/nascp/nascp/agent.py
```

It reads **one JSON request** from stdin and returns an object containing `result` or `error`. Direct CLI execution is synchronous and exits unsuccessfully on an error. It does not create the same browser notification/job stream as a GUI request. It uses the administrative lock; allow active panel/scheduled work to finish rather than starting competing changes.

This is an advanced owner interface, not a website-user shell command. It does not bypass input validation or make arbitrary shell commands available. Do not edit `/var/lib/nascp-agent/state.json` by hand to simulate an operation.

For the examples below, define this **temporary convenience function in your administrative shell**:

```bash
nascp_action() {
  sudo /usr/bin/python3 -I /opt/nascp/nascp/agent.py
}
```

The function is not an installed NasCP command. If already root, its inner `sudo` can be omitted. Each example sends one JSON object. Run only the operations you intend, with your actual IDs and domains.

### 18.2 Inspect state and choose actual IDs

```bash
nascp_action <<'JSON'
{"op":"snapshot"}
JSON
```

Inspect `result.sites`, `result.runtimes`, `result.databases`, `result.catalog` and the panel policy in that response. Website IDs are generated, not chosen by the domain. Use the returned ID in subsequent operations. A detailed site/log query is:

```bash
nascp_action <<'JSON'
{"op":"website_detail","id":"nas_0123456789"}
JSON
```

### 18.3 Runtime installation and removal

These are separate operations; choose the versions needed for your application:

```bash
nascp_action <<'JSON'
{"op":"install","kind":"php","version":"8.3"}
JSON
```

```bash
nascp_action <<'JSON'
{"op":"install","kind":"node","version":"24"}
JSON
```

```bash
nascp_action <<'JSON'
{"op":"install","kind":"mariadb","version":"11.8"}
JSON
```

Remove an unused version only after reading its dependency blockers:

```bash
nascp_action <<'JSON'
{"op":"uninstall","kind":"node","version":"24"}
JSON
```

An uninstall is not a request to delete application/database files or downgrade a different MariaDB major. A version must be in the allowed catalog.

### 18.4 Create and configure a website

Static website:

```bash
nascp_action <<'JSON'
{"op":"create","domain":"example.com","runtime":"static"}
JSON
```

PHP website using an installed version:

```bash
nascp_action <<'JSON'
{"op":"create","domain":"php.example.com","runtime":"php","version":"8.3"}
JSON
```

Node.js website, initially stopped:

```bash
nascp_action <<'JSON'
{"op":"create","domain":"app.example.com","runtime":"node","version":"24"}
JSON
```

For PHP/Node creation, omitting `version` selects the newest compatible installed version. Missing ACME consent/email produces the replaceable self-signed fallback. Obtain the generated ID with a fresh snapshot before continuing.

Change a website document root after creating the target directory:

```bash
nascp_action <<'JSON'
{"op":"website_update","id":"nas_0123456789","document_root":"public/dist"}
JSON
```

Switch a website to an installed PHP version:

```bash
nascp_action <<'JSON'
{"op":"website_update","id":"nas_0123456789","runtime":"php","version":"8.3"}
JSON
```

Pause/resume is a **toggle**, not an idempotent set-state request. Inspect current state before running it:

```bash
nascp_action <<'JSON'
{"op":"toggle","id":"nas_0123456789"}
JSON
```

### 18.5 Node.js configuration and commands

Set npm startup and working directory for an existing Node website:

```bash
nascp_action <<'JSON'
{"op":"website_update","id":"nas_0123456789","node":{"mode":"npm","script":"start","cwd":"public","entry":""}}
JSON
```

Install dependencies, including build-time development dependencies:

```bash
nascp_action <<'JSON'
{"op":"node_install","id":"nas_0123456789","mode":"install","packages":[],"development":true}
JSON
```

For a reproducible lockfile install, change `mode` to `ci` and leave `packages` empty. To add a package with install mode, use an array such as `["express"]`.

Build and lifecycle actions:

```bash
nascp_action <<'JSON'
{"op":"node_build","id":"nas_0123456789"}
JSON
```

```bash
nascp_action <<'JSON'
{"op":"node_control","id":"nas_0123456789","command":"start"}
JSON
```

`command` also accepts `stop` or `restart`. Build/install do not themselves start the app. `node_remove` removes the app service/config while retaining site files; `website_delete` is the separate destructive operation.

Inspect the generated service without changing its saved state:

```bash
sudo systemctl status nascp-nas_0123456789
sudo journalctl -u nascp-nas_0123456789 -n 100 --no-pager
```

### 18.6 PHP configuration and extensions

Apply a partial settings update to a PHP website; unspecified values retain the current/default configuration:

```bash
nascp_action <<'JSON'
{"op":"php_settings","id":"nas_0123456789","settings":{"memory_limit_mb":128,"upload_max_filesize_mb":16,"post_max_size_mb":20,"max_execution_time":60,"fastcgi_read_timeout":60,"timezone":"UTC"}}
JSON
```

Supported integer settings include `memory_limit_mb`, `upload_max_filesize_mb`, `post_max_size_mb`, `max_execution_time`, `max_input_time`, `max_input_vars`, `max_file_uploads`, `request_terminate_timeout`, `fastcgi_read_timeout`, `pm_max_children`, `pm_max_requests`, `pm_process_idle_timeout` and `session_gc_maxlifetime`. Boolean settings are `display_errors`, `log_errors` and `file_uploads`; `timezone` is a recognized timezone string. Consult the snapshot's PHP field bounds and the GUI validation for allowed ranges.

Read extension inventory or manage a catalog extension:

```bash
nascp_action <<'JSON'
{"op":"php_extensions","version":"8.3"}
JSON
```

```bash
nascp_action <<'JSON'
{"op":"php_extension","version":"8.3","extension":"mbstring","command":"install"}
JSON
```

`command` accepts `install`, `enable`, `disable` or `uninstall`, subject to the same blockers as the GUI. Inspect PHP CLI state with `/usr/bin/php8.3 --version` and `/usr/bin/php8.3 -m`; this does not prove a website FPM setting is identical.

### 18.7 File operations

The helper drops to the website UID for file access. Even though you invoke the administrative helper, its file paths are **website-home-relative**:

```bash
nascp_action <<'JSON'
{"op":"files","id":"nas_0123456789","path":"public"}
JSON
```

```bash
nascp_action <<'JSON'
{"op":"read","id":"nas_0123456789","path":"public/index.html"}
JSON
```

Create a new file with explicit content; use `write` instead to replace the complete contents of an existing file after reading it:

```bash
nascp_action <<'JSON'
{"op":"create_file","id":"nas_0123456789","path":"public/hello.html","content":"<h1>Hello</h1>\n"}
JSON
```

Archive examples:

```bash
nascp_action <<'JSON'
{"op":"compress","id":"nas_0123456789","paths":["public"],"destination":"private/site-export.tar.gz"}
JSON
```

```bash
nascp_action <<'JSON'
{"op":"extract","id":"nas_0123456789","path":"private/site-export.tar.gz","destination":"private/review","overwrite":false}
JSON
```

A default Trash deletion requires explicit confirmation:

```bash
nascp_action <<'JSON'
{"op":"delete","id":"nas_0123456789","path":"public/hello.html","confirm":true,"permanent":false}
JSON
```

Set `permanent` to true only for intentional immediate removal. Other supported operations include `mkdir`, `rename`, `copy`, `move` and `chmod`. Rename/copy/move use `path` and a full home-relative `destination`; chmod uses `mode`, such as `"640"`. For binary transfers use website SCP or the GUI rather than encoding binary data as a text write.

### 18.8 Database and WordPress requests with hidden password input

Avoid putting real passwords inside shell-history JSON commands or plaintext temporary request files. The following pattern prompts through the terminal and sends JSON over the child process's stdin.

Create a linked database:

```bash
sudo /usr/bin/python3 - <<'PY'
import getpass,json,subprocess
request={"op":"database_create","id":"nas_0123456789","name":"app",
         "password":getpass.getpass("Database password: ")}
result=subprocess.run(["/usr/bin/python3","-I","/opt/nascp/nascp/agent.py"],
                      input=json.dumps(request),text=True)
raise SystemExit(result.returncode)
PY
```

For a database password change, the request is `{"op":"database_password","database":"ACTUAL_DATABASE_ID","password":...}`. Use the same interactive pattern, replacing the request. The actual displayed database name/ID is required, not its unprefixed suffix. Update the application's configuration after the change.

One-click WordPress creation from the CLI uses the same provisioning path as the GUI:

```bash
sudo /usr/bin/python3 - <<'PY'
import getpass,json,subprocess
request={"op":"create","domain":"wp.example.com","runtime":"php","version":"8.3",
         "wordpress":{"title":"Example website","admin":"siteowner",
                      "email":"owner@example.com",
                      "password":getpass.getpass("WordPress admin password: ")}}
result=subprocess.run(["/usr/bin/python3","-I","/opt/nascp/nascp/agent.py"],
                      input=json.dumps(request),text=True)
raise SystemExit(result.returncode)
PY
```

The non-WordPress `create` operation can also take `"database":{"name":"app","password":...}` when MariaDB is installed. WordPress already creates its own database; do not supply both options. Use terminal-prompted input for that password as well.

Install phpMyAdmin with `{"op":"pma_setup"}` if needed; GUI sign-on is still performed through the authenticated panel, not a reusable root-helper password export.

### 18.9 Certificates and panel subdomain

The following Let's Encrypt request records **terms agreement**. Only send `agree_tos: true` after you have read and accepted the terms; otherwise use self-signed/custom SSL. This example is a staging test:

```bash
nascp_action <<'JSON'
{"op":"tls_issue","id":"nas_0123456789","email":"owner@example.com","agree_tos":true,"dry_run":true}
JSON
```

After a successful test, use `dry_run: false` to request/activate production HTTPS. A failed explicit issuance request reports an error; the automatic self-signed fallback is part of website creation, not a promise that every later issuance action replaces your certificate.

Self-signed SSL and independent redirection configuration:

```bash
nascp_action <<'JSON'
{"op":"tls_self_signed","id":"nas_0123456789"}
JSON
```

```bash
nascp_action <<'JSON'
{"op":"website_update","id":"nas_0123456789","force_https":true}
JSON
```

Use `force_https: false` to disable the redirect. The separate `tls_remove` operation removes active website SSL and disables Force HTTPS.

For a custom PEM certificate, read the existing private files inside a root process instead of pasting the private key into a command argument:

```bash
sudo /usr/bin/python3 - <<'PY'
import json,subprocess
from pathlib import Path
request={"op":"tls_custom","id":"nas_0123456789",
         "certificate":Path("/root/certificates/fullchain.pem").read_text(),
         "private_key":Path("/root/certificates/privkey.pem").read_text()}
result=subprocess.run(["/usr/bin/python3","-I","/opt/nascp/nascp/agent.py"],
                      input=json.dumps(request),text=True)
raise SystemExit(result.returncode)
PY
```

Add `chain` with the optional CA bundle contents if it is not already in `certificate`.

Assign a panel subdomain using its separate operation, again only after actual ACME terms consent:

```bash
nascp_action <<'JSON'
{"op":"panel_assign","domain":"panel.example.com","email":"owner@example.com","agree_tos":true,"dry_run":false}
JSON
```

`panel_remove` removes the assigned panel domain while retaining IP access. `acme_setup` installs Let's Encrypt support; it does not itself issue a certificate or invent consent. `panel_setup` refreshes panel IP policy/local certificate when server addresses change; review any change to a certificate trusted by your clients.

### 18.10 SSH public keys

Enable a website public key by supplying its actual full public-key line:

```bash
nascp_action <<'JSON'
{"op":"ssh_update","id":"nas_0123456789","enabled":true,"keys":"ssh-ed25519 REPLACE_WITH_ACTUAL_PUBLIC_KEY_DATA owner@computer"}
JSON
```

The placeholder is intentionally not a valid key; replace the full line with your public key. For several keys, separate lines using JSON `\n`. To disable direct website SSH, use `enabled: false` and the intended key configuration. There is no password-based website SSH option in this request.

### 18.11 Backup settings and a manual run

Enable backup contents for one website:

```bash
nascp_action <<'JSON'
{"op":"backup_site_settings","id":"nas_0123456789","enabled":true,"files":true,"databases":true,"exclude":["node_modules",".next","build",".trash"],"custom_exclude":["public/cache"]}
JSON
```

Run its manual backup using those saved choices:

```bash
nascp_action <<'JSON'
{"op":"backup_run","id":"nas_0123456789"}
JSON
```

Configure global scheduling, with the time interpreted in the chosen timezone:

```bash
nascp_action <<'JSON'
{"op":"backup_settings","enabled":true,"retention_days":7,"time":"03:00","timezone":"Asia/Makassar","remote_enabled":false}
JSON
```

Use `backup_status` to inspect settings/archives. `backup_rclone_setup` installs rclone. Complete remote creation/authorization through the GUI wizard; do not bypass its server-side continuation state by hand-editing rclone/config files. Enable `remote_enabled` only after a ready destination exists. A `path` override is not accepted by backup settings.

### 18.12 Destructive operations

Deletion examples below are **not routine maintenance commands**. Confirm backups and exact names before using them.

Drop a linked database/user:

```bash
nascp_action <<'JSON'
{"op":"database_delete","database":"n012345_app","confirm":"n012345_app"}
JSON
```

Delete a whole website and its linked databases:

```bash
nascp_action <<'JSON'
{"op":"website_delete","id":"nas_0123456789","confirm":"example.com","delete_databases":true}
JSON
```

The domain confirmation must match the selected site's actual domain. If linked databases exist, omission of database-deletion consent is rejected; there is no automatic unlink-and-keep migration. Website deletion is permanent and does not use the file Trash mechanism.

## 19. Logs, maintenance and troubleshooting

### 19.1 Useful paths

| Path | Contents / handling |
| --- | --- |
| `/opt/nascp/` | Root-owned installed source, UI assets and VERSION; do not give write access to website users |
| `/opt/nascp/runtimes/node-VERSION/` | Side-by-side Node binaries/npm |
| `/srv/nascp/nas_ID/` | A website's home and application data |
| `/var/lib/nascp/` | Private panel authentication/security/MCP/NasAI settings and job metadata |
| `/var/lib/nascp-agent/` | Root helper website/runtime/backup state and private configuration |
| `/etc/nascp/panel.json` | Exported panel policy and server addresses |
| `/etc/nascp/panel.crt` | Public local panel certificate; obtain through trusted SSH for verification |
| `/etc/nascp/panel.key` | Private panel key; never publish |
| `/etc/nascp/sites/nas_ID.pm2.json` | Generated Node supervisor configuration |
| `/etc/nginx/conf.d/nascp-nas_ID.conf` | Generated website Nginx configuration |
| `/etc/php/VERSION/fpm/pool.d/nas_ID.conf` | Website PHP pool |
| `/var/log/nginx/nascp-nas_ID.error.log` | Non-Node website error log |
| `/nascp-backup/` | Fixed private backup root |

Do not edit the authoritative JSON/SQLite files while services run. Prefer supported GUI/helper operations; they validate and regenerate service configuration. A whole-server recovery requires coherent copies of website data, SQL dumps, panel/helper state, certificates and service configuration.

### 19.2 Common problems

| Symptom | Check |
| --- | --- |
| Panel unreachable | Correct `https://` URL/3907 port, `systemctl status nascp nascp-agent.socket`, provider/OS firewall and current server address |
| Browser certificate warning | Whether this is the expected initial local certificate; verify its public certificate through SSH or assign trusted panel-domain HTTPS |
| Login rejected | Username must be `admin`; use the panel password rather than an unrelated root/WordPress/DB password; respect throttling or use CLI recovery |
| 2FA code rejected | Correct authenticator entry and synchronized device/server time; a failed/expired attempt may require starting login again |
| Passkey unavailable | Trusted HTTPS hostname, browser support, correct original hostname and installed FIDO2 support; enabled TOTP is still required |
| Runtime not installed error | Select an installed runtime from a snapshot/the UI; installation must finish before assigning it |
| Install/build fails | Open its error notification; check disk/RAM, package/registry connectivity, supported runtime and app's actual scripts/lockfile |
| Node website returns 502 | App started, correct working directory/script, inherited PORT, `.env`, app log and no hardcoded conflicting port |
| App stopped after reboot | Whether it was intentionally stopped/disabled; start it via the panel/helper and inspect `nascp-nas_ID` |
| Website returns 503 | It may be paused or provisioning; check status and its job before resuming |
| PHP upload rejected | `upload_max_filesize < post_max_size <= memory_limit`, Nginx limits and the correct website PHP pool |
| PHP extension cannot be removed | Other sites or phpMyAdmin still require it; change/remove those dependencies first |
| File copy/extract fails | Existing target, wrong relative path, symlinks, unsupported archive entry, expansion limits, permissions or free disk space |
| Database connection rejected | Full prefixed database/user names, current app password and local host/socket configuration |
| phpMyAdmin sign-on fails | Installed dependencies, current panel session, popup/new-tab allowance and a fresh sign-on ticket |
| Let's Encrypt fails | DNS A/AAAA, reachable port 80, ACME consent/email, upstream response/rate limits; use staging for diagnosis |
| SSH key rejected | Public key saved for the correct website, SSH enabled, actual website username, correct private key on the client; inspect SSH logs/config |
| Backup missing | Global schedule plus per-site enablement/content, timezone/timer, linked DB availability, disk space and completed job |
| Remote backup fails | Remote ready/test result, provider credentials/permissions, destination and connectivity; local archive is retained on upload failure |
| NasAI disabled/fails | MCP Management enabled, provider URL/model/key, compatible function calling, rate/concurrency limits and selected permissions |
| MCP token rejected | Correct mode/endpoint, expiry, scope, mode enabled, TLS trust and whether the panel password generation changed |
| Change still visible after navigating | Save or explicitly discard the correct form; do not use another page's Save as a substitute |

Additional inspection commands:

```bash
sudo journalctl -u nascp.service -u nascp-agent.service -n 100 --no-pager
sudo journalctl -u nascp-nas_0123456789 -n 100 --no-pager
sudo tail -n 100 /var/log/nginx/nascp-nas_0123456789.error.log
sudo nginx -t
sudo /usr/sbin/sshd -t
sudo journalctl -u ssh.service -n 100 --no-pager
sudo systemctl status logrotate.timer nascp-trash-cleanup.timer
sudo systemctl list-timers --all nascp-backup.timer
```

Logs can contain application data. Redact credentials/private paths before sharing diagnostics publicly. Completed installation output is not a permanent successful-job log; use current service state and persistent error logs for later investigation.

### 19.3 Routine maintenance

- Keep the OS and needed runtimes patched through the appropriate package/update process. A completed original installation is not ongoing patch management.
- Keep only needed active PHP versions/Node apps on a low-memory server. Builds and database/archive work can need more memory than idle serving.
- Monitor `df -h`, database growth, uploads, Trash, backup archives and system journal usage. Nginx rotation runs through logrotate; its size threshold is checked on rotation, not enforced as a disk quota.
- Check backup results and perform a recovery rehearsal on a disposable target.
- Review token expiry, revoke unused SSH/MCP access and retain a working server-owner recovery path.
- Verify actual websites after changing a runtime, certificate, database password or app environment.

## 20. Limits and unsupported workflows

- NasCP does not manage DNS zones, email mailboxes or a public FTP hosting service. FTP/FTPS here is an optional **remote backup destination**.
- Fresh servers are recommended. Explicitly confirmed overwrite/repair can recover interrupted installs or replace panel files while retaining state and installed runtimes. It is not a transactional upgrade, database migration, uninstall or full-server restore command. Back up existing deployments before repair.
- Panel password changes are CLI-only. Factor enrollment and browser passkey ceremonies use the GUI; there are no general CLI enrollment/password-change web forms.
- MCP token creation and NasAI provider settings are managed through the authenticated GUI; the CLI tools described here do not invent separate `nascp token`/`nascp ai` commands.
- Website filesystem separation is not container/chroot/kernel/network isolation. There are no per-site CPU/RAM/disk guarantees.
- MariaDB runs as a shared server; existing-data major migrations/downgrades require deliberate owner procedures.
- ACME support here is HTTP-01 for hostnames, not a general wildcard/DNS-01 or public-IP certificate workflow.
- Not every catalog/legacy runtime or external provider flow is guaranteed on every distro/architecture. See the current [audit report](docs/SECURITY-AUDIT.md) for actual testing scope, including the outstanding fresh-install/arm64/1 GB load validations.
- Release history is documented in [CHANGELOG.md](CHANGELOG.md).
