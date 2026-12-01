# Security

NasCP is an early release of an administrative control panel. A panel administrator has authority to create users, install software and change website configuration. Secure the VPS owner accounts and network access accordingly. This repository's audit is an engineering review with regression tests, not an independent penetration test or a certification.

## Boundaries

- The web service uses an unprivileged `nascp` account. System changes use a root-owned Unix socket helper, peer-UID checks and allowlisted operations. There is no general shell endpoint.
- Website file operations drop to the website UID and reject traversal/symlinks. SSH and applications use ordinary Linux accounts; world-readable OS files and shared network resources remain accessible. This is not a container or tenant kernel sandbox.
- Panel management requires authentication. Optional TOTP/passkeys add factors; session cookies, Host/Origin validation, CSRF, login throttling and bounded requests protect the web boundary.
- Authentication data, root helper state, remote storage credentials and certificate keys must stay out of Git. Never publish `.nascp`, `.env`, database files, private keys, backups or VM login files.
- AI output is untrusted. Review proposed actions; code changes require owner review and CLI deployment. Prompts and authorized observations are sent to the configured AI provider.
- Backup archives and application `.env` files can contain secrets. Protect remote storage, restrict download permissions and maintain independent recovery backups.

## Installer trust

The bootstrap trusts the selected GitHub repository and release publisher. It requires HTTPS, resolves latest once to a tag, verifies the tag-specific archive against its SHA-256 manifest and rejects malformed archives before executing installation code. Archive links, traversal, duplicates, version mismatch and size/count limits are checked. The manifest comes from the same release; it does not protect against a compromised publisher account. Review/pin a tag and verify its release information when appropriate.

Fresh installation modifies system packages, users, SSH policy and services. Existing-stack overwrite/repair defaults to No and requires explicit typed confirmation. Repair creates a private configuration backup, replaces NasCP source/service units, preserves credentials and website/SQL data, and skips existing runtimes. Existing Nginx configuration is retained. Configuration backup does not include websites or SQL data. This is not an automatic database migration or transactional upgrade/rollback mechanism. Installation needs interactive root/sudo access and never accepts a plaintext password through an argument, repository file or unattended environment variable.

## Reporting

Do not include real credentials, API keys, backups, SQL dumps or private keys in public issues. Use GitHub private vulnerability reporting when enabled for this repository. If that channel is unavailable, ask the maintainer for a private reporting channel without publishing exploit details or sensitive data.

Keep the host OS and installed runtimes patched. Deprecated runtimes are opt-in compatibility features, not security-supported versions. Review [security review and limitations](docs/SECURITY-AUDIT.md) and [recovery documentation](docs/CONFIGURATION.md) before public deployment.
