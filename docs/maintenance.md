# Updates, rollback, and removal

These commands are for an installation created with this repository's helper.
Set `MAILCOW_DIR` to the existing mailcow directory and run as root.

```bash
MAILCOW_DIR=/opt/mailcow-dockerized
```

```bash
cd "$MAILCOW_DIR"
```

## Backups

Keep your normal mailcow database/data backups and a secure copy of
`modern-ui/secrets.env`. The API's `restv2_` tables are in the mailcow database.
The application key must survive upgrades and reinstalls; changing it invalidates
encrypted application state. Do not put that file in a public repository or issue.

Before an upgrade, record the currently running image digests:

```bash
docker inspect --format '{{.Name}} {{.Image}}' "$(docker compose ps -q restv2-mailcow)" "$(docker compose ps -q ng-mailcow)"
```

The output identifies local image IDs. Get their registry digests (keep both lines):

```bash
docker image inspect --format '{{json .RepoDigests}}' "$(docker inspect --format '{{.Image}}' "$(docker compose ps -q restv2-mailcow)")" "$(docker inspect --format '{{.Image}}' "$(docker compose ps -q ng-mailcow)")"
```

## Update

On the mailcow host, run the update command in the mailcow directory:

```bash
./update-modern-ui.sh
```

It is the same command as `/opt/mailcow-modern-ui/update.sh`. It moves the tools in
`/opt/mailcow-modern-ui` to the newest release, pulls that release's two images, starts
the API and the UI, waits for readiness, refreshes the saved routes and restarts Ofelia.
The [releases page](https://github.com/FELDSAM-INC/mailcow-modern-ui/releases) lists the
versions; check the release notes and schema requirements first. Verify the public URLs
as in the [installation guide](installation.md#9-verify-and-sign-in).

Which images the update selects depends on how they are configured:

| Configured image | What the update does |
| --- | --- |
| A digest, as the installer pins it | Moves it to the new release's image |
| A tag you chose, such as `:latest` | Pulls the tag again and keeps it |

Options change this for one run:

| Option | Effect |
| --- | --- |
| `--no-self-update` | Keep the tools at their version, for example to stay on a release |
| `--keep-images` | Pull the configured images again, also those pinned by digest |
| `--release-images` | Set both images to the release's pair, also those with a tag |
| `--api-image REF`, `--ui-image REF` | Use the named image |

The command finds the mailcow directory by itself when you run it there. From another
directory, add `--mailcow-dir "$MAILCOW_DIR"`. Custom installations, whose two services
live in your own Compose override, keep their routing and branding. Tools that are not a
Git checkout or are not at a release tag stay as they are.

### From version 1.0.x or a preview

The update command of these versions does not fetch newer tools, and the commands are
not linked into the mailcow directory yet. Move the tools to the new release once by hand:

```bash
MODERN_UI_RELEASE=v1.1.1
```

```bash
git -C /opt/mailcow-modern-ui fetch --depth 1 origin tag "$MODERN_UI_RELEASE"
```

```bash
git -C /opt/mailcow-modern-ui checkout "$MODERN_UI_RELEASE"
```

If that directory is not a Git checkout, clone the release into a new directory
instead and use its path in the next command:

```bash
git clone --branch "$MODERN_UI_RELEASE" --depth 1 https://github.com/FELDSAM-INC/mailcow-modern-ui.git /opt/mailcow-modern-ui-tools
```

Then update. This also links `update-modern-ui.sh` and `switch-modern-ui.sh` into the
mailcow directory, so later updates are the single command above:

```bash
/opt/mailcow-modern-ui/update.sh --mailcow-dir "$MAILCOW_DIR"
```

### With Ansible

Move the controller's checkout to the release tag with the two `git` commands above
and use the same inventory as for installation. Its explicit image settings take
precedence over the release manifest. Ansible checks both URLs over HTTPS and
installs the host command in `modern_ui_tools_dir`. Run this from the controller's
checkout:

```bash
./update.sh --inventory /path/to/inventory.yml --limit mail.example.org
```

The [Ansible update playbook](ansible.md#updates-and-pinned-versions) accepts the usual
Ansible options. Keep persistent changes to image pins in the inventory.

## Switch between `/ng/` and `/`

Run the switch command in the mailcow directory. Without a path it shows where the
Modern UI opens now and asks before changing it:

```bash
./switch-modern-ui.sh
```

Name the path to switch without a question:

```bash
./switch-modern-ui.sh /
```

```bash
./switch-modern-ui.sh /ng/
```

At `/` the classic interface stays available at `/index.php`; at `/ng/` it stays at `/`.
nginx is tested and reloaded, and a failed change restores the previous routes.
[What the `/` mode forwards](installation.md#optional-use--instead-of-ng). With Ansible,
set `modern_ui_path` in the inventory instead, so that the next playbook run keeps it.

## Rspamd UI password

On stock mailcow, `dockerapi-mailcow` generates a new TLS certificate on every
start, including a plain `docker compose restart`. Since version 1.0.0 the managed
installer reads its public certificate through the local Docker daemon and mounts
the trust directory read-only in the API. It uses this pin for the default
`https://dockerapi:443` endpoint. Custom endpoints and explicit CA settings keep
their existing trust configuration.

If changing the Rspamd password returns HTTP 502 after a restart, refresh the
stock pin from the mailcow directory using the tools from version 1.0.0 or later:

```bash
/opt/mailcow-modern-ui/update.sh --refresh-dockerapi-ca --mailcow-dir "$MAILCOW_DIR"
```

Retry the password change. This command works with the new managed path and
with the documented Preview 7 path below. The API reads the refreshed file
through its directory mount. The command only reads the public certificate
and does not change the Rspamd password.

**Existing Preview 7 installations.** If the API has no CA setting yet, run the
new managed installer or update playbook once. For a custom deployment, copy
the public certificate from the local container:

```bash
docker compose cp dockerapi-mailcow:/app/dockerapi_cert.pem ./data/assets/templates/dockerapi-cert.pem
chmod 0644 ./data/assets/templates/dockerapi-cert.pem
```

Pass `RESTV2_DOCKERAPI_CA_FILE=/mailcow/tpls/dockerapi-cert.pem` to the
`restv2-mailcow` service and use `https://dockerapi:443`. Apply environment changes
with `docker compose up -d --no-deps restv2-mailcow`. Use the CA supplied by the
operator for a custom endpoint. If the certificate already matches, check that
`docker compose ps dockerapi-mailcow rspamd-mailcow` lists both services as
running and the API's `COMPOSE_PROJECT_NAME` matches the Rspamd container's Compose project label.

## Roll back images

Use the previously recorded API and UI registry digests with `configure`:

```bash
python3 /opt/mailcow-modern-ui/scripts/manage.py configure --mailcow-dir "$MAILCOW_DIR" --api-image ghcr.io/feldsam-inc/mailcow-rest-v2@sha256:PREVIOUS_API_DIGEST --ui-image ghcr.io/feldsam-inc/mailcowui-ng@sha256:PREVIOUS_UI_DIGEST
```

Replace the placeholders, then run the host updater with the configured image pair. Check compatibility notes before downgrading: changing images does not reverse
database migrations. If a release needs a database rollback, restore its matching backup.
Before reverting to a UI image without root-routing support, switch back to `/ng/` with
`./switch-modern-ui.sh /ng/`.
The updater also returns the quarantine notification links to mailcow's classic page when
the reverted UI image has no confirmation page for them. After changing the UI image by
any other means, run `activate --mailcow-dir "$MAILCOW_DIR"` so that the link routing
matches the running image.

## Uninstall the addon

Remove the routes first, while the containers still exist:

```bash
python3 /opt/mailcow-modern-ui/scripts/manage.py deactivate --mailcow-dir "$MAILCOW_DIR"
```

```bash
docker compose stop restv2-mailcow ng-mailcow
```

```bash
docker compose rm -f restv2-mailcow ng-mailcow
```

```bash
python3 /opt/mailcow-modern-ui/scripts/manage.py detach --mailcow-dir "$MAILCOW_DIR"
```

```bash
docker compose restart ofelia-mailcow
```

The managed Compose include and the two linked commands are removed; other overrides
remain. The classic interface
continues to work. The application key, local configuration backups, and API database
tables remain for a later reinstall. Mail, mailboxes, and mailcow volumes are retained.
Deactivation removes all managed nginx routes, including the optional root snippets.
The saved URL preference remains for a later reinstall.
Do not use `docker compose down -v` to remove this addon: it targets the entire mailcow project.

## Troubleshooting

Check service status and recent logs:

```bash
docker compose ps restv2-mailcow ng-mailcow
```

```bash
docker compose logs --tail 100 restv2-mailcow ng-mailcow
```

```bash
docker compose logs --tail 100 nginx-mailcow
```

- **Unsupported schema:** upgrade mailcow to the November release and verify that its database
  migration completed before restarting the API. [Compatibility](compatibility.md).
- **Images denied:** these images are public. Check the image spelling, registry reachability,
  and any stale local Docker credentials.
- **Compose validation fails:** run `docker compose config --quiet` on the server. Avoid sharing
  full `docker compose config` output: it includes resolved database passwords and the API key.
- **nginx activation fails:** the helper restores the previous file. Run
  `docker compose exec -T nginx-mailcow nginx -t` to inspect the error, resolve it, and retry activation.
- **New UI returns 502:** verify both addon services are healthy and the nginx snippet is active.
- **Ansible HTTPS checks fail:** verify the server can reach its public hostname and trusts the
  certificate chain. TLS verification is enabled.
- **Key missing:** restore `modern-ui/secrets.env` from backup. The helper refuses to silently
  generate a replacement key for an existing managed installation.
