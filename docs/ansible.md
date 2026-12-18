# Install with Ansible

Run Ansible on your workstation or automation host. It connects over SSH to an
**existing, running mailcow server**. The deployment helper in Preview 6 and newer supports Python 3.6+
(Preview 5 and earlier require Python 3.9+). The server's Python version must also be supported
by your controller's Ansible release. The server needs Docker Compose 2.20.3+, mailcow
**2026-11** or **2026-12** with its latest upstream patches, and a working HTTPS URL.
Upgrade mailcow before running the playbook.
See [compatibility and the database schema check](compatibility.md).

The playbook uses only `ansible-core` built-in modules; no Galaxy collections or
application build tools are required. Use a supported Ansible release on the controller.
The target Python version must also be supported by that Ansible release.

## 1. Download

```bash
git clone --branch v1.2.0 --depth 1 https://github.com/FELDSAM-INC/mailcow-modern-ui.git
```

```bash
cd mailcow-modern-ui
```

## 2. Copy the inventory

```bash
cp ansible/inventory.example.yml ansible/inventory.yml
```

## 3. Edit your server settings

```bash
nano ansible/inventory.yml
```

Set the SSH hostname, `ansible_user`, `mailcow_dir`, and `mailcow_url`.
Use the server's real HTTPS hostname, without a trailing slash.
SSH keys are recommended; leave host key checking enabled.
The inventory is ignored by Git.

To serve the interface at `https://mail.example.org/`, set `modern_ui_path: /`.
The default is `/ng/`. Keep this setting in your inventory for later runs; changing it
back to `/ng/` restores the classic root page. See the
[root URL behaviour](installation.md#optional-use--instead-of-ng) for endpoint compatibility.

## 4. Install

```bash
ansible-playbook -i ansible/inventory.yml ansible/install.yml
```

If your SSH user needs a sudo password, add `--ask-become-pass`.

The playbook copies only deployment files, preserves the API key, validates Compose,
pulls both public images, waits for the two services to become healthy, safely reloads
nginx, refreshes Ofelia when needed, and checks both URLs over HTTPS from the server.
It uses the same configuration helper and template as manual installation.

## Updates and pinned versions

The original `ansible/install.yml` handles both initial installation and updates.
Since version 1.0.0 the tools also include an update-only playbook. Run it from
the controller with your existing inventory:

```bash
ansible-playbook -i ansible/inventory.yml ansible/update.yml
```

The shell entry point runs the same playbook and forwards options such as `--limit`:

```bash
./update.sh --inventory ansible/inventory.yml --limit mail.example.org
```

It verifies both add-on services are already configured before applying changes.
Explicit inventory image settings take precedence. With those settings omitted,
the controller uses the fixed pair in its [release manifest](../deploy/release.json).
Use the checkout for the release you want. Older release tags use `ansible/install.yml`.
To move the controller's checkout to a newer release, fetch and check out its tag:

```bash
git fetch --depth 1 origin tag v1.2.0 && git checkout v1.2.0
```

The host's own `update.sh` is for installations made on the host. On a host that
Ansible manages, keep the image settings and the UI path in the inventory.

| Inventory variable | Default | Purpose |
| --- | --- | --- |
| `mailcow_dir` | Required | Existing mailcow directory |
| `mailcow_url` | Required | Public HTTPS origin |
| `modern_ui_path` | `/ng/` | Browser URL path: `/ng/` or `/` |
| `modern_ui_existing_installation` | `false` | Update only the images in an existing custom API/UI deployment |
| `modern_ui_api_image` | Release manifest API digest | Override the API image tag or digest |
| `modern_ui_web_image` | Release manifest UI digest | Override the UI image tag or digest |
| `modern_ui_tools_dir` | `/opt/mailcow-modern-ui` | Remote deployment helper directory |
| `modern_ui_pull` | `true` | Pull images before starting; set false for already loaded images |

Release defaults already use fixed digests. Explicit inventory image settings override
them; remove those settings to follow the selected release's image pair. The `:latest`
tags select the moving development channel.

## Existing custom installations

This mode is available from Preview 6 onwards. Check out the desired release on your controller.

If the API and UI already live in your own `docker-compose.override.yml`, add this to
that host's inventory entry:

```yaml
modern_ui_existing_installation: true
modern_ui_api_image: ghcr.io/feldsam-inc/mailcow-rest-v2:1.2.0
modern_ui_web_image: ghcr.io/feldsam-inc/mailcowui-ng:1.2.0
```

Use published version tags or digests for fixed builds. The playbook changes only the
two service images, pulls them explicitly (including installations with `pull_policy:
never`), starts the two services, refreshes Ofelia when needed, and checks HTTPS health.
It preserves your application key, environment files, branding, mounts and nginx
configuration. Set `modern_ui_path` to the already configured UI path; this mode does
not change routing. It does not create a managed installation or replace custom settings.

Both services must have block-style definitions with literal image references in
`docker-compose.override.yml`. Other Compose layouts require manual integration. The
helper backs up the override and rolls back if validation detects any other effective
configuration change. Leave this option disabled for installations created by this
repository's managed installer.

This playbook follows the same
[existing-installation restrictions](installation.md#existing-installations-and-custom-compose-layouts)
as the manual helper. It does not install or upgrade mailcow itself.

The playbook applies changes and does not implement Ansible `--check` mode. Validate
its syntax without connecting to a server:

```bash
ansible-playbook -i ansible/inventory.yml ansible/install.yml --syntax-check
```

See [maintenance](maintenance.md) for backups, rollback, and removal.
