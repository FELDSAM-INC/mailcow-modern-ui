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

The updater is available on the installer's `main` branch after Preview 7. If your
manual checkout or Ansible controller is still on the Preview 7 tag, get the new
tools in a separate directory once:

```bash
git clone --branch main --depth 1 https://github.com/FELDSAM-INC/mailcow-modern-ui.git /opt/mailcow-modern-ui-tools
```

On the mailcow host, refresh both images already selected in Compose:

```bash
/opt/mailcow-modern-ui-tools/update.sh --mailcow-dir "$MAILCOW_DIR"
```

A moving tag such as `:latest` picks up a new image. A digest stays pinned.
To move to the release pair in the selected installer's `deploy/release.json`,
run the updater from that checkout with `--release-images`. Check the release
and schema requirements first.

```bash
/opt/mailcow-modern-ui-tools/update.sh --mailcow-dir "$MAILCOW_DIR" --release-images
```

For custom images, pass `--api-image REF` and/or `--ui-image REF`. The host command
pulls both images, starts the two services, waits for readiness, refreshes the saved
routes on managed installations and restarts Ofelia. Custom installations keep
their existing routing and branding. Verify the public URLs as in the
[installation guide](installation.md#9-verify-and-sign-in).

On an Ansible controller, use the same inventory as for installation. Its explicit
image settings take precedence over the release manifest. Ansible checks both URLs
over HTTPS and installs the host command in `modern_ui_tools_dir`.

```bash
/opt/mailcow-modern-ui-tools/update.sh --inventory /path/to/inventory.yml --limit mail.example.org
```

The [Ansible update playbook](ansible.md#updates-and-pinned-versions) accepts the usual
Ansible options. Keep persistent changes to image pins in the inventory.

## Rspamd UI password

To change the Rspamd web interface password from Modern UI, the API verifies
the Docker API certificate before sending the password. Stock mailcow generates
a self-signed certificate for `dockerapi` when that container starts.

From the mailcow directory, copy its **public certificate** through the local
Docker daemon into the existing read-only templates mount of the REST API.

```bash
docker compose cp dockerapi-mailcow:/app/dockerapi_cert.pem ./data/assets/templates/dockerapi-cert.pem
chmod 0644 ./data/assets/templates/dockerapi-cert.pem
```

Set `RESTV2_DOCKERAPI_CA_FILE=/mailcow/tpls/dockerapi-cert.pem` in `mailcow.conf`
and use the default endpoint `https://dockerapi:443`. Run the usual add-on update
to apply this setting. For a custom Compose installation, pass the same variable
to the `restv2-mailcow` service. Repeat the copy and chmod when dockerapi restarts
and rotates the certificate. For a custom endpoint, use its CA bundle or a
certificate trusted by the API image's system trust store.

## Roll back images

Use the previously recorded API and UI registry digests with `configure`:

```bash
python3 /opt/mailcow-modern-ui/scripts/manage.py configure --mailcow-dir "$MAILCOW_DIR" --api-image ghcr.io/feldsam-inc/mailcow-rest-v2@sha256:PREVIOUS_API_DIGEST --ui-image ghcr.io/feldsam-inc/mailcowui-ng@sha256:PREVIOUS_UI_DIGEST
```

Replace the placeholders, then run the host updater with the configured image pair. Check compatibility notes before downgrading: changing images does not reverse
database migrations. If a release needs a database rollback, restore its matching backup.
Before reverting to a UI image without root-routing support, switch back to `/ng/` using
`activate --ui-path /ng/ --mailcow-dir "$MAILCOW_DIR"`.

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

The managed Compose include is removed; other overrides remain. The classic interface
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
