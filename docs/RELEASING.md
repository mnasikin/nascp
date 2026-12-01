# Publishing and releasing NasCP

The configured repository is `mnasikin/nascp`; fork owners can change the documented URL and use `--repo=OWNER/REPO`. The bootstrap defaults to stable GitHub Releases, not unreviewed branch archives. **Uploading source alone is insufficient: publish the first release assets before announcing the curl installer.**

## Before publishing

1. Review `git status --short` and `python3 tools/repository_audit.py`. The audit scans the candidate Git publication set without printing credential values. It is heuristic, not a guarantee that every secret is detected.
2. Keep `.nascp`, `.env`, keys, database files, `dist` and private VM notes excluded. Review any files you force-add. Do not upload an archive of the whole working directory.
3. Choose the project license and add the corresponding LICENSE file. No license is invented by the installer or release workflow.
4. Enable GitHub Actions, repository/branch protection, push protection and private vulnerability reporting as appropriate for the repository. Restrict tag/release publishing to trusted maintainers. Workflow write permission is limited to the publishing job.
5. Review [security review](SECURITY-AUDIT.md), including the fresh-install and 1 GB validation gaps. Do not advertise those as completed tests.

## Check and build

Run as an ordinary Linux user, with the system FIDO2/QR packages, Node.js 22+ and npm, OpenSSL and OpenSSH client available:

```bash
python3 -m unittest discover -s tests -v
node tools/ui_test.cjs
node tools/i18n_audit.cjs
python3 tools/repository_audit.py
bash -n install.sh deploy/install-system.sh deploy/installer-ui.sh
shellcheck install.sh deploy/install-system.sh deploy/installer-ui.sh
python3 tools/build_release.py
```

`VERSION` is the single release-version source. The initial release is **1.0.0**.
Change the version only when preparing an explicitly requested release, and keep
`CHANGELOG.md` and `docs/RELEASE-NOTES.md` consistent. The 1.0.0 entry is simply
**Initial release**; it does not describe fixes against a previous public version.
For later releases, describe changes relative to the preceding release. The release
workflow uses `docs/RELEASE-NOTES.md` as the GitHub release body.

Builds create deterministic `dist/nascp-X.Y.Z.tar.gz` and `.sha256` files. They
exclude runtime state, Git metadata and private VM notes. Never hand-edit a
checksum or upload a differently named archive.

## Publish a release

After committing the reviewed source and pushing it to `main`, create and push a tag matching VERSION:

```bash
git tag -a "v$(cat VERSION)" -m "NasCP v$(cat VERSION)"
git push origin "v$(cat VERSION)"
```

The Release workflow checks the tag, runs audit/tests with read-only repository permissions, then a separate publishing job rebuilds deterministic assets and uploads them using the built-in GitHub token. No personal access token or third-party publishing action is required. The checkout action is pinned to an upstream commit, and checkout credentials are not persisted.

The workflow currently publishes stable `vX.Y.Z` releases only. Update VERSION before a new release. Do not move/reuse an existing release tag or replace its archive. A failed publication should be investigated; the workflow intentionally refuses silently overwriting an existing release.

## Verify the public path

From a different machine, before installing:

```bash
curl -fsSL https://raw.githubusercontent.com/mnasikin/nascp/main/install.sh \
  -o nascp-install.sh
bash nascp-install.sh --help
bash nascp-install.sh --version=1.0.1 --download-only=./verified-release
```

The download-only command does not install packages or services and does not need root. Inspect the verified source path printed by the bootstrap. Test the normal installer through an interactive SSH terminal on disposable **fresh** Debian 12 and Ubuntu 24.04 LTS VMs; verify login, chosen runtimes, website traffic, reboot startup and CLI recovery. Validate both supported architectures before claiming parity.

Once release assets exist, users can run:

```bash
curl -fsSL https://raw.githubusercontent.com/mnasikin/nascp/main/install.sh | sudo bash -s --
```

The bootstrap reports a clear download error if there is no stable release, metadata is invalid or an asset is unavailable. It never falls back to executing unverified branch source. Root installation prompts use `/dev/tty`, not the curl pipe. The bootstrap never auto-detects an adjacent checkout. To intentionally install reviewed local source, run `sudo bash deploy/install-system.sh` from that source directory.

GitHub reference: [linking to releases](https://docs.github.com/en/repositories/releasing-projects-on-github/linking-to-releases) and [secure workflow use](https://docs.github.com/en/actions/reference/security/secure-use).
