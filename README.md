# mailcow Modern UI

**A clearer view of your mail server.**

A modern, open-source administration and account-management interface for [mailcow: dockerized](https://github.com/mailcow/mailcow-dockerized), powered by a separate REST API v2.

Manage domains, mailboxes, aliases, mail queues, quarantine, system monitoring, and account security through a consistent, responsive interface with light and dark themes.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/mailboxes-dark.jpg">
  <img src="docs/screenshots/mailboxes-light.jpg" alt="Mailbox management in mailcow Modern UI, showing sample accounts and quotas">
</picture>

### Why mailcow Modern UI?

- **Modern experience** — Clean navigation, compact desktop tables, mobile-friendly layouts, and customizable branding.
- **Complete administration** — Domain and mailbox management, mail delivery tools, system monitoring, and more.
- **Account self-service** — Password management, two-factor authentication, passkeys, and application passwords.
- **Install alongside mailcow** — Run at `/ng/` while keeping the classic interface available.
- **REST API v2** — OpenAPI 3.1, role-based access, and API keys for automation.
- **Easy deployment** — Docker images for AMD64 and ARM64, a guided installer, one-command updates, and Ansible support.

**Latest stable release:** [v1.2.0](https://github.com/FELDSAM-INC/mailcow-modern-ui/releases/tag/v1.2.0)

**Compatibility:** mailcow 2026-11 or 2026-12 with the November or December database schema. [Details](docs/compatibility.md)

[Website & Screenshots](https://feldsam-inc.github.io/mailcow-modern-ui/) · [Installation](docs/installation.md) · [Releases](https://github.com/FELDSAM-INC/mailcow-modern-ui/releases) · [Report an Issue](https://github.com/FELDSAM-INC/mailcow-modern-ui/issues)

> **Community project:** Independently developed and maintained. Not an official mailcow release.

<p>
  <img src="docs/screenshots/mobile-mailboxes-light.jpg" width="240" alt="Mailbox management on mobile">
  <img src="docs/screenshots/mobile-domains-dark.jpg" width="240" alt="Domain management on mobile in dark mode">
</p>

Screenshots use sample data, captured on **25 October 2026** from UI revision
`3c0ea10d`; newer builds may look different. The
[website](https://feldsam-inc.github.io/mailcow-modern-ui/) has the full gallery in both
themes, the install command and what each release brought.

## Installation

Install on an **existing, running mailcow server** with HTTPS.
Upgrade upstream mailcow to the latest patch release of 2026-11 or 2026-12 before installing the addon.
The installer checks the mailcow Compose schema declaration and the API checks the live database
before starting. Versions `2026-11`, `2026-11a` and `2026-11b` declare schema `02112026_1600`;
`2026-12` and `2026-12a` declare `16122026_1435`. Both checks compare the schema only, so a later
mailcow release that keeps one of these schemas is accepted as well.

[Compatibility and schema history](docs/compatibility.md) · [November features](https://github.com/FELDSAM-INC/mailcow-rest-v2/blob/v1.2.0/docs/mailcow-2026-11.md) · [December features](https://github.com/FELDSAM-INC/mailcow-rest-v2/blob/v1.2.0/docs/mailcow-2026-12.md)

On the mailcow server, as root, download the installer, check it and make it executable:

```bash
curl -fsSLo install-modern-ui.sh https://github.com/FELDSAM-INC/mailcow-modern-ui/releases/download/v1.2.0/install.sh && echo "43f5fc8d4ce4eae295663b5feecbfc33fe66a962fed4956ca8e926c14f395789  install-modern-ui.sh" | sha256sum -c - && chmod +x install-modern-ui.sh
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
`1.2.0`, matching the `v1.2.0` Git release without its `v` prefix.
The component `latest` tags remain a moving development channel and require an explicit
image override.

## Projects and images

| Component | Source | Public image |
| --- | --- | --- |
| Web interface | [mailcowui-ng](https://github.com/FELDSAM-INC/mailcowui-ng) | `ghcr.io/feldsam-inc/mailcowui-ng` |
| REST API | [mailcow-rest-v2](https://github.com/FELDSAM-INC/mailcow-rest-v2) | `ghcr.io/feldsam-inc/mailcow-rest-v2` |
| Project site and deployment | This repository | Uses the two images above |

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

The [site maintenance guide](docs/showcase.md) explains what to update for a release,
screenshot provenance, and GitHub Pages hosting.

The separate routing integration check starts disposable Docker containers using the
mailcow `2026-11` and `2026-12a` nginx templates. It needs Jinja2 (also installed with Ansible):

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
