# mailcow Modern UI

A modern web interface for mailcow, with compact desktop tables, mobile layouts,
light and dark themes, and a shared design across administration and account settings.

**[mailcow Modern UI 1.1.0 — v1.1.0](https://github.com/FELDSAM-INC/mailcow-modern-ui/releases/tag/v1.1.0)**
is the current release. See its [release notes](docs/releases/1.1.0.md)
for the fixed component builds, requirements, and validation scope.

**[Install](docs/installation.md) · [Install with Ansible](docs/ansible.md) ·
[Update or uninstall](docs/maintenance.md) · [View the screenshot tour](https://feldsam-inc.github.io/mailcow-modern-ui/)**

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/mailboxes-dark.jpg">
  <img src="docs/screenshots/mailboxes-light.jpg" alt="Mailbox management in mailcow Modern UI, showing sample accounts and quotas">
</picture>

## What you get

- **Email administration:** domains, mailboxes, aliases, resources, filters, sync jobs, and routing.
- **Operations:** quarantine, queue management, containers, logs, and audit history.
- **Account access:** administrator, domain administrator, and mailbox user views; password reset, two-factor authentication, and passkeys.
- **Consistent controls:** search, filters, column selection, row actions, and expandable details.
- **Your branding:** configurable logos and colours in **System configuration → Options → Customize**, with light and dark themes. [See Customize in the tour](https://feldsam-inc.github.io/mailcow-modern-ui/#customize).

<p>
  <img src="docs/screenshots/mobile-mailboxes-light.jpg" width="240" alt="Mailbox management on mobile">
  <img src="docs/screenshots/mobile-domains-dark.jpg" width="240" alt="Domain management on mobile in dark mode">
</p>

Screenshots use sample data, captured on **25 October 2026** from UI revision
`3c0ea10d`. They illustrate that preview; newer builds may look different.
The [full gallery](https://feldsam-inc.github.io/mailcow-modern-ui/) opens directly in your
browser and includes both themes. Use its **Download this showcase** button for an
offline `.html` copy.

Version 1.1.0 adds an installer that you download and run, an update command that
moves to the newest release by itself, and a command that moves the Modern UI between
`/ng/` and `/`.

Version 1.0.1 shows the spam score and the filter's action of a quarantined message
first and folds the filter's symbols into "Score details". It also fixes pages that
jumped to their end on the first click.

Version 1.0.0 opens the release and delete links of quarantine notification emails on a
confirmation page, so that opening a link no longer changes anything by itself. It adds
sync source presets for Czech and Slovak providers, opens SOGo on behalf of eligible
mailboxes, and ships update commands for existing installations. Both images include
dependency and security updates.

Version 1.1.0 requires mailcow 2026-11 and its November database schema. [Compatibility details](docs/compatibility.md).

## Installation

Install on an **existing, running mailcow server** with HTTPS.
Upgrade upstream mailcow to the latest November patch release before installing the addon.
The installer checks the mailcow Compose schema declaration and the API checks the live database
before starting. Versions `2026-11`, `2026-11a` and `2026-11b` declare schema `02112026_1600`.

[Compatibility and schema history](docs/compatibility.md) · [November features](https://github.com/FELDSAM-INC/mailcow-rest-v2/blob/v1.1.0/docs/mailcow-2026-11.md)

This is a community project, maintained independently of the mailcow project.

On the mailcow server, as root, download the installer, check it and make it executable:

```bash
curl -fsSLo install-modern-ui.sh https://github.com/FELDSAM-INC/mailcow-modern-ui/releases/download/v1.1.0/install.sh && echo "952f35d8ee0339ffed4b2e61fb5e8def0a0d28c17af9b25b2105a257dbe7e380  install-modern-ui.sh" | sha256sum -c - && chmod +x install-modern-ui.sh
```

Then run it:

```bash
./install-modern-ui.sh
```

It asks where mailcow is installed and whether the Modern UI should open at `/ng/` or
at `/`, then installs and starts everything. Later, `./update-modern-ui.sh` in the
mailcow directory updates to the newest release.

Every installation path pulls public images for **Linux AMD64 and ARM64**.
No application build or registry login is needed.

| Method | Start here |
| --- | --- |
| Installer | [Download, check and run one script](docs/installation.md#quick-install) |
| Manual | [Copy the commands one at a time](docs/installation.md#manual-installation) |
| Ansible | [Edit an inventory and run one playbook](docs/ansible.md) |

The new UI is served at **`https://mail.example.org/ng/`** and the API at **`/api/v2/`**.
Sign in with existing mailcow accounts. The classic interface remains at `/`.
The installer asks whether to [serve the new UI at `/`](docs/installation.md#optional-use--instead-of-ng) instead;
the classic interface then stays available at `/index.php`, with existing mailcow endpoints preserved.
Installation adds two containers to the existing mailcow Compose project, keeps its
custom overrides, and stores the application key privately. The API creates its own
`restv2_` tables; it does not migrate mailcow's tables.

All of them default to the fixed UI/API image digests in
[deploy/release.json](deploy/release.json). Both images also have the version tag
`1.1.0`, matching the `v1.1.0` Git release without its `v` prefix.
The component `latest` tags remain a moving development channel and require an explicit
image override.

## Projects and images

| Component | Source | Public image |
| --- | --- | --- |
| Web interface | [mailcowui-ng](https://github.com/FELDSAM-INC/mailcowui-ng) | `ghcr.io/feldsam-inc/mailcowui-ng` |
| REST API | [mailcow-rest-v2](https://github.com/FELDSAM-INC/mailcow-rest-v2) | `ghcr.io/feldsam-inc/mailcow-rest-v2` |
| Showcase and deployment | This repository | Uses the two images above |

Application development stays in the component repositories. This repository owns
the installation guide, Ansible playbook, shared deployment configuration, and screenshots.
Configuration source revisions are recorded in [deploy/sources.json](deploy/sources.json).

## Contributing

Report installation/documentation issues here. Report UI and API issues in their source
repositories. Include versions and steps to reproduce; remove passwords and tokens from logs.
For a private security report, see [SECURITY.md](SECURITY.md).

Run the installation checks locally with Docker Compose available; they use temporary
fixtures and do not start containers or contact a mail server:

```bash
python3 -m unittest discover -s tests -v
```

```bash
ansible-playbook -i ansible/inventory.example.yml ansible/install.yml --syntax-check
```

The [gallery maintenance guide](docs/showcase.md) explains screenshot provenance,
offline packaging, and GitHub Pages hosting.

The separate routing integration check starts disposable Docker containers using the
mailcow `2026-11` nginx templates. It needs Jinja2 (also installed with Ansible):

```bash
python3 scripts/test-nginx.py
```

`scripts/test-ansible.py` also runs the real playbook against temporary local fixtures,
checking inventory overrides, HTTPS verification, idempotence, and switching URL modes.
Run it with root privileges using a Python environment containing Ansible; Docker mutations
are simulated, while Compose validation is real. CI runs both integration scripts.

It compares legacy routes and internal listeners before and after root activation,
checks credential redaction during a UI outage, and switches back to `/ng/`. It also opens
quarantine notification links in both URL modes: `GET` and `HEAD` reach only the UI, the
classic form post still reaches `qhandler.php`, the secret stays out of the logs, and an
older UI image leaves the links with mailcow.

With a production build and Playwright installed in a neighbouring UI checkout, it can
also verify the browser's router base, old bookmarks, sign-in and credential callbacks:

```bash
npm --prefix ../mailcowui-ng run build
python3 scripts/test-nginx.py --ui-source ../mailcowui-ng --ui-dist ../mailcowui-ng/dist --browser-script ../mailcowui-ng/scripts/deploy/check-root.mjs
```

## License

[GPL-3.0](LICENSE), consistent with the two application repositories.
The interface uses TailAdmin Free; see [third-party notices](NOTICE.md).

## Security checks

See [automated security checks](docs/security-checks.md) for scanners, release gates, isolated runtime testing and repository settings.
