#!/usr/bin/env python3
"""Prepare the shared Compose files and safely activate mailcow's nginx routes.

Python standard library only. Never source mailcow.conf or print resolved Compose
configuration: both can contain secrets.
"""

import argparse
import base64
import copy
import json
import os
import re
import secrets
import ssl
import subprocess
import sys
import tempfile
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1]
SERVICES = ("restv2-mailcow", "ng-mailcow")
STOCK_CA = "/run/mailcow-dockerapi-trust/dockerapi.pem"
DOCUMENTED_CA = "/mailcow/tpls/dockerapi-cert.pem"
BLOCK = """# BEGIN mailcow-modern-ui
include:
  - path: ./modern-ui/compose.yml
    project_directory: .
    env_file: ./mailcow.conf
# END mailcow-modern-ui
"""
OWNER = "mailcow-modern-ui\n"
ROOT_FILES = ("site.modern-ui-root.custom", "modern-ui-root-proxy.custom")
# Commands linked into the mailcow directory, where operators run mailcow's own update.sh.
COMMANDS = {"update-modern-ui.sh": "update.sh", "switch-modern-ui.sh": "switch.sh"}
# The quarantine link routes of site.restv2.custom, installed only for a UI that serves them.
LINK_ROUTES = re.compile(
    r"^# BEGIN quarantine-notification-links\n.*?^# END quarantine-notification-links\n\n?",
    re.M | re.S,
)
RESERVED_ROOTS = {
    "api",
    "ng",
    "sogo",
    "sogo-auth",
    "sogo-auth-verify",
    "oauth",
    "principals",
    "microsoft-server-activesync",
    "autodiscover",
    "autoconfig",
    "mail",
    "mta-sts",
    "inc",
    "lang",
    "css",
    "js",
    "img",
    "fonts",
    "cache",
    "edit",
    "qhandler",
    "mobileconfig",
    "json_api",
    "resource",
    "admin",
    "domainadmin",
    "user",
    "index",
}


class InstallError(Exception):
    pass


def run(args, cwd, input_text=None):
    # Python 3.6 is still the system interpreter on some existing mailcow hosts.
    result = subprocess.run(
        args, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        universal_newlines=True, check=False, input=input_text,
    )
    if result.returncode:
        # Docker errors can echo interpolated passwords. Keep them out of CI logs.
        raise InstallError("Command failed: " + " ".join(args) + ". Inspect it on the server.")
    return result.stdout


def compose(root, *args, include_override=True):
    command = [
        "docker",
        "compose",
        "--env-file",
        "mailcow.conf",
        "-f",
        "docker-compose.yml",
    ]
    if include_override and (root / "docker-compose.override.yml").exists():
        command += ["-f", "docker-compose.override.yml"]
    return run(command + list(args), root)


def snapshot(path):
    if path.is_symlink():
        raise InstallError("Refusing to replace a symlink: " + str(path))
    if path.exists():
        if not path.is_file():
            raise InstallError("Expected a regular file: " + str(path))
        return path.read_bytes(), path.stat().st_mode & 0o777
    return None


def write(path, content, mode=0o600):
    data = content.encode() if isinstance(content, str) else content
    previous = snapshot(path)
    if previous == (data, mode):
        return False
    # Atomic replacement also prevents a partly written secret/config on failure.
    fd, name = tempfile.mkstemp(prefix=".modern-ui-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            os.fchmod(stream.fileno(), mode)
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)
    return True


def restore(path, previous):
    if previous is None:
        try:
            path.unlink()
        except FileNotFoundError:
            pass
    else:
        write(path, *previous)


def private_directory(root):
    directory = root / "modern-ui"
    if directory.is_symlink():
        raise InstallError("modern-ui must be a real directory, not a symlink.")
    directory.mkdir(mode=0o700, exist_ok=True)
    directory.chmod(0o700)
    write(directory / ".gitignore", "*\n")
    return directory


def preflight(root):
    for name in [
        "docker-compose.yml",
        "mailcow.conf",
        "data/conf/dovecot/global_sieve_before",
        "data/conf/dovecot/global_sieve_after",
    ]:
        if not (root / name).is_file():
            raise InstallError("Missing mailcow file: " + str(root / name))
    for name in [
        "data/conf/nginx",
        "data/web/inc",
        "data/web/lang",
        "data/conf/rspamd/custom",
        "data/assets/templates",
    ]:
        if not (root / name).is_dir():
            raise InstallError("Missing mailcow directory: " + str(root / name))
    if not (root / ".env").exists() or not (root / ".env").samefile(root / "mailcow.conf"):
        raise InstallError("Expected mailcow's standard .env symlink to mailcow.conf.")
    for name in [
        "compose.yml",
        "compose.yaml",
        "compose.override.yml",
        "compose.override.yaml",
        "docker-compose.override.yaml",
    ]:
        if (root / name).exists():
            raise InstallError(
                "Ambiguous Compose file: " + name + ". Use the documented manual integration."
            )
    if os.environ.get("COMPOSE_FILE") or re.search(
        r"^\s*(?:export\s+)?COMPOSE_FILE\s*=", (root / "mailcow.conf").read_text(), re.M
    ):
        raise InstallError(
            "Custom COMPOSE_FILE requires manual integration; no configuration was changed."
        )
    version = run(["docker", "compose", "version", "--short"], root).strip().lstrip("v")
    match = re.match(r"(\d+)\.(\d+)\.(\d+)", version)
    if not match or tuple(map(int, match.groups())) < (2, 20, 3):
        raise InstallError("Docker Compose 2.20.3 or newer is required.")


def owned(root):
    if (root / "modern-ui").is_symlink():
        raise InstallError("modern-ui must be a real directory, not a symlink.")
    marker = root / "modern-ui/.managed-by"
    snapshot(marker)
    return marker.exists() and marker.read_text() == OWNER


def key_value(root, directory):
    path = directory / "secrets.env"
    snapshot(path)
    if path.exists():
        text = path.read_text()
        match = re.fullmatch(r"APP_KEY=(base64:[A-Za-z0-9+/]+={0,2})\n?", text)
    elif owned(root):
        raise InstallError(
            "The existing application key is missing. Restore modern-ui/secrets.env from backup."
        )
    else:
        # Retain a key an operator already placed in mailcow.conf.
        matches = re.findall(r"^RESTV2_APP_KEY=(.*)$", (root / "mailcow.conf").read_text(), re.M)
        if len(matches) > 1:
            raise InstallError("Duplicate RESTV2_APP_KEY entries in mailcow.conf.")
        value = (
            matches[0].strip().strip("\"'")
            if matches
            else "base64:" + base64.b64encode(secrets.token_bytes(32)).decode()
        )
        match = re.fullmatch(r"(base64:[A-Za-z0-9+/]+={0,2})", value)
    try:
        if not match or len(base64.b64decode(match[1][7:], validate=True)) != 32:
            raise ValueError()
    except ValueError:
        raise InstallError(
            "Invalid application key. Restore a valid 32-byte base64 key; it will not be regenerated."
        ) from None
    return "APP_KEY=" + match[1] + "\n"


def image_reference(value):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/:@+-]*", value):
        raise argparse.ArgumentTypeError("Use a container image tag or digest, without whitespace.")
    return value


def replace_service_images(text, images):
    """Edit ordinary block-style service image lines without rewriting operator YAML."""
    in_services = False
    service = None
    counts = {name: 0 for name in images}
    output = []
    for line in text.splitlines(keepends=True):
        content = line.rstrip("\r\n")
        if content.strip() and not content.lstrip().startswith("#"):
            if not content[0].isspace():
                in_services = bool(re.fullmatch(r"services:[ \t]*(?:#.*)?", content))
                service = None
            elif in_services and re.match(r"^  \S", content):
                match = re.fullmatch(r"  ([A-Za-z0-9_.-]+):[ \t]*(?:#.*)?", content)
                service = match[1] if match else None
            elif in_services and service in images and re.match(r"^    image\s*:", content):
                match = re.fullmatch(
                    r"    image:[ \t]*(['\"]?)([A-Za-z0-9][A-Za-z0-9._/:@+-]*)\1"
                    r"([ \t]*(?:#.*)?)", content,
                )
                if not match:
                    raise InstallError("Update requires a literal image tag or digest in each addon service.")
                counts[service] += 1
                line = "    image: " + json.dumps(images[service]) + match[3] + line[len(content):]
        output.append(line)
    if any(count != 1 for count in counts.values()):
        raise InstallError(
            "Expected both addon services with one image each in docker-compose.override.yml. "
            "Other Compose layouts require manual integration."
        )
    return "".join(output)


def compose_model(root, include_override=True):
    try:
        model = json.loads(compose(root, "config", "--format", "json", include_override=include_override))
        if not isinstance(model, dict) or not isinstance(model.get("services"), dict):
            raise ValueError()
        return model
    except (ValueError, TypeError):
        raise InstallError("Cannot validate the existing Compose configuration.") from None


def require_supported_schema(model):
    release = json.loads((SOURCE / "deploy/release.json").read_text())["mailcow"]
    environment = model["services"].get("php-fpm-mailcow", {}).get("environment") or {}
    if environment.get("DB_VERSION") not in release["supportedSchemas"]:
        raise InstallError("Update mailcow to " + release["release"] + " or a supported patch release before installing this addon.")


def copy_dockerapi_ca(root, path):
    # Read the public certificate through the local Docker daemon, never from the
    # unauthenticated HTTPS peer. Reject bundles, private keys and malformed PEMs.
    pem = compose(root, "exec", "-T", "dockerapi-mailcow", "cat", "/app/dockerapi_cert.pem").strip()
    if not re.fullmatch(r"-----BEGIN CERTIFICATE-----\s+[A-Za-z0-9+/=\s]+-----END CERTIFICATE-----", pem):
        raise InstallError("dockerapi did not provide a single public certificate.")
    try:
        ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT).load_verify_locations(cadata=pem)
    except (ValueError, ssl.SSLError):
        raise InstallError("dockerapi provided an invalid public certificate.") from None
    return write(path, pem + "\n", 0o644)


def managed_dockerapi_ca(root, base, directory):
    trust = directory / "dockerapi-trust"
    if trust.is_symlink():
        raise InstallError("The dockerapi trust directory must not be a symlink.")
    trust.mkdir(mode=0o755, exist_ok=True)
    trust.chmod(0o755)
    if "dockerapi-mailcow" not in base["services"]:
        return ""
    # Ask Compose to resolve exactly these two variables with the same env-file and shell
    # precedence as the addon. A custom endpoint keeps its own CA or the system trust store.
    probe = {"services": {"settings": {"image": "scratch", "environment": {
        "endpoint": "${RESTV2_DOCKERAPI_URL:-https://dockerapi:443}",
        "ca": "${RESTV2_DOCKERAPI_CA_FILE:-}",
    }}}}
    settings = json.loads(run(["docker", "compose", "--env-file", "mailcow.conf", "-f", "-",
                               "config", "--format", "json"], root, json.dumps(probe)))["services"]["settings"]["environment"]
    if settings["endpoint"].rstrip("/").lower() not in ("https://dockerapi", "https://dockerapi:443"):
        return ""
    if settings.get("ca") not in (None, "", STOCK_CA):
        # Operator-provided CA files and chains belong to the operator.
        return ""
    path = trust / "dockerapi.pem"
    try:
        copy_dockerapi_ca(root, path)
    except InstallError as error:
        print("Could not refresh the dockerapi public certificate: " + str(error), file=sys.stderr)
        if snapshot(path) is None:
            return ""
    return STOCK_CA


def refresh_dockerapi_ca(root):
    preflight(root)
    service = compose_model(root)["services"].get(SERVICES[0], {})
    env = service.get("environment") or {}
    endpoint = (env.get("RESTV2_DOCKERAPI_URL") or "https://dockerapi:443").rstrip("/").lower()
    if endpoint not in ("https://dockerapi", "https://dockerapi:443"):
        raise InstallError("The configured Docker API endpoint uses operator-managed trust.")
    ca = env.get("RESTV2_DOCKERAPI_CA_FILE")
    if ca == STOCK_CA and owned(root):
        directory = root / "modern-ui/dockerapi-trust"
    elif ca == DOCUMENTED_CA:
        directory = root / "data/assets/templates"
    else:
        raise InstallError("No installer-managed dockerapi certificate path is configured. See docs/maintenance.md.")
    # Only replace the expected file when this exact directory is mounted read-only.
    if directory.resolve() != directory or not any(
        v.get("type") == "bind" and v.get("source") == str(directory)
        and v.get("target") == str(Path(ca).parent) and v.get("read_only") is True
        for v in service.get("volumes", [])
    ):
        raise InstallError("The expected read-only dockerapi certificate directory is not mounted.")
    return copy_dockerapi_ca(root, directory / Path(ca).name)


def update_images(root, api_image, ui_image):
    """Explicit legacy update: preserve keys, branding, mounts, routing and other services."""
    preflight(root)
    if owned(root):
        raise InstallError("This installation is managed; use configure instead of update-images.")
    override = root / "docker-compose.override.yml"
    previous = snapshot(override)
    if previous is None:
        raise InstallError("An existing docker-compose.override.yml is required for update-images.")
    images = dict(zip(SERVICES, map(image_reference, (api_image, ui_image))))
    text = replace_service_images(previous[0].decode(), images)
    before = compose_model(root)
    require_supported_schema(before)
    expected = copy.deepcopy(before)
    for service, image in images.items():
        if not isinstance(expected["services"].get(service), dict):
            raise InstallError("Both addon services must already be configured.")
        expected["services"][service]["image"] = image
    if before == expected:
        return False
    directory = private_directory(root)
    backup = directory / "override.before-image-update"
    snapshot(backup)
    if not backup.exists():
        write(backup, previous[0])
    try:
        write(override, text, previous[1])
        if compose_model(root) != expected:
            raise InstallError("Image update changed other Compose settings; the original override was restored.")
    except (InstallError, OSError):
        restore(override, previous)
        raise
    return True


def configure(root, api_image, ui_image):
    preflight(root)
    override = root / "docker-compose.override.yml"
    previous_override = snapshot(override)
    text = previous_override[0].decode() if previous_override else ""
    managed = owned(root)
    if ("# BEGIN mailcow-modern-ui" in text or "# END mailcow-modern-ui" in text) and text.count(
        BLOCK
    ) != 1:
        raise InstallError("The managed include was edited. Restore its block before continuing.")
    if BLOCK in text and not managed:
        raise InstallError(
            "An existing include has no ownership marker. Restore its modern-ui directory."
        )
    if BLOCK not in text:
        # Appending to a YAML mapping with an existing include would duplicate a key.
        # Compose validates all other syntax before anything is changed.
        if re.search(
            r"^(?:include|'include'|\"include\")\s*:", text, re.M
        ) or text.lstrip().startswith("{"):
            raise InstallError(
                "The override already has an include or uses flow YAML. See manual integration in docs/installation.md."
            )
        existing = set(compose(root, "config", "--services").split())
        if existing.intersection(SERVICES):
            raise InstallError(
                "The API or UI is already configured. See migration instructions; no services were replaced."
            )
        text = text.rstrip() + ("\n\n" if text.strip() else "") + BLOCK
    nginx_files = [root / "data/conf/nginx" / name for name in ("site.restv2.custom", *ROOT_FILES)]
    if any(path.exists() for path in nginx_files) and not managed:
        raise InstallError(
            "Existing site.restv2.custom or root-mode files found. Migrate the existing installation first."
        )
    # The addon override may itself need repair (e.g. a missing key file).
    base = compose_model(root, include_override=False)
    require_supported_schema(base)
    directory = private_directory(root)
    key = key_value(root, directory)
    default_ca = managed_dockerapi_ca(root, base, directory)
    template = (SOURCE / "deploy/compose.yml").read_text().replace("@STOCK_CA@", default_ca)
    template = template.replace("@API_IMAGE@", image_reference(api_image)).replace(
        "@UI_IMAGE@", image_reference(ui_image)
    )
    targets = {
        directory / "secrets.env": (key, 0o600),
        directory / "compose.yml": (template, 0o600),
        override: (text, previous_override[1] if previous_override else 0o644),
        directory / ".managed-by": (OWNER, 0o600),
    }
    before = {path: snapshot(path) for path in targets}
    backup = directory / "override.before-install"
    if previous_override and not managed and not backup.exists():
        write(backup, previous_override[0])
    changed = False
    try:
        for path, (content, mode) in targets.items():
            changed = write(path, content, mode) or changed
        compose(root, "config", "--quiet")
    except (InstallError, OSError):
        for path, previous in before.items():
            restore(path, previous)
        raise
    return changed


def ui_manifest(root):
    """The running UI's deployment manifest as text; None when it cannot be read."""
    try:
        return compose(
            root,
            "exec",
            "-T",
            "ng-mailcow",
            "wget",
            "-q",
            "-O",
            "-",
            "http://127.0.0.1:8080/ng/deployment.json",
        )
    except InstallError:
        return None


def root_route_pattern(raw):
    """Only an image declaring support may opt in, and never claim internal endpoints."""
    if raw is None:
        raise InstallError(
            "Cannot read the UI deployment manifest. Update and start the UI image before enabling /."
        )
    try:
        manifest = json.loads(raw)
        roots = manifest["routeRoots"]
        valid = (
            manifest["rootRoutingVersion"] == 1
            and "/" in manifest["supportedUiPaths"]
            and isinstance(roots, list)
            and 0 < len(roots) <= 64
            and all(
                isinstance(name, str)
                and re.fullmatch(r"[a-z][a-z0-9-]{0,63}", name)
                and name not in RESERVED_ROOTS
                for name in roots
            )
        )
        if not valid:
            raise ValueError()
    except (ValueError, TypeError, KeyError):
        raise InstallError(
            "The installed UI does not declare compatible root routing. Update the UI image before enabling /."
        ) from None
    return "|".join(sorted(set(roots)))


def quarantine_links_supported(raw):
    """Only a UI declaring the confirmation page takes over mailcow's notification links.

    A stopped UI or an older image leaves /qhandler/ with mailcow's own qhandler.php.
    """
    try:
        manifest = json.loads(raw)
    except (ValueError, TypeError):
        return False
    return isinstance(manifest, dict) and manifest.get("quarantineNotificationLinks") is True


def nginx_template(root, name, quarantine_links=True):
    """Use upstream's trusted client-address map when the installed mailcow provides it."""
    content = (SOURCE / "deploy/nginx" / name).read_text()
    if name == "site.restv2.custom":
        blocks = LINK_ROUTES.findall(content)
        if len(blocks) != 1 or "location" not in blocks[0]:
            raise InstallError("Invalid nginx template: deploy/nginx/site.restv2.custom")
        if not quarantine_links:
            content = LINK_ROUTES.sub("", content)
    template = root / "data/conf/nginx/templates/nginx.conf.j2"
    if template.is_file() and re.search(
        r"map\s+\$sogo_auth_internal\s+\$mailcow_client_ip\s*\{", template.read_text()
    ):
        content = content.replace("$remote_addr", "$mailcow_client_ip")
    return content


def routes(root, remove=False, ui_path=None):
    preflight(root)
    if not owned(root):
        raise InstallError("Run configure before managing nginx routes.")
    directory = root / "data/conf/nginx"
    mode = root / "modern-ui/ui-path"
    mode_before = snapshot(mode)
    selected = ui_path or (mode_before[0].decode().strip() if mode_before else "/ng/")
    if selected not in ("/", "/ng/"):
        raise InstallError("UI path must be / or /ng/.")
    targets = {directory / name: None for name in ("site.restv2.custom", *ROOT_FILES)}
    if not remove:
        manifest = ui_manifest(root)
        links = quarantine_links_supported(manifest)
        if not links:
            print(
                "The running UI does not declare the quarantine link page, or its manifest cannot "
                "be read: notification links keep opening mailcow's classic page.",
                file=sys.stderr,
            )
        targets[directory / "site.restv2.custom"] = (
            nginx_template(root, "site.restv2.custom", links).encode(),
            0o644,
        )
        targets[mode] = ((selected + "\n").encode(), 0o600)
        if selected == "/":
            pattern = root_route_pattern(manifest)
            for name in ROOT_FILES:
                content = (
                    nginx_template(root, name).replace("@ROOT_ROUTES@", pattern)
                )
                targets[directory / name] = (content.encode(), 0o644)
    before = {path: snapshot(path) for path in targets}
    if all(before[path] == desired for path, desired in targets.items()):
        return False
    original = before[directory / "site.restv2.custom"]
    if original:
        write(root / "modern-ui/nginx.before-last-change", original[0])
    try:
        for path, desired in targets.items():
            restore(path, desired)
        compose(root, "exec", "-T", "nginx-mailcow", "nginx", "-t")
        compose(root, "exec", "-T", "nginx-mailcow", "nginx", "-s", "reload")
    except (InstallError, OSError):
        for path, previous in before.items():
            restore(path, previous)
        # A failed reload must also put the previous working routes back in memory.
        try:
            compose(root, "exec", "-T", "nginx-mailcow", "nginx", "-t")
            compose(root, "exec", "-T", "nginx-mailcow", "nginx", "-s", "reload")
        except InstallError:
            pass
        raise InstallError(
            "nginx activation failed. The previous file was restored together with the other routing files and UI path; inspect nginx on the server."
        ) from None
    return True


def detach(root):
    preflight(root)
    if not owned(root):
        raise InstallError("This installation is not managed by mailcow-modern-ui.")
    if (root / "data/conf/nginx/site.restv2.custom").exists():
        raise InstallError("Run deactivate before detaching the Compose include.")
    override = root / "docker-compose.override.yml"
    previous = snapshot(override)
    if not previous or BLOCK not in previous[0].decode():
        return False
    if compose(root, "ps", "--all", "--quiet", *SERVICES).strip():
        raise InstallError(
            "Stop and remove the two addon containers before detaching. See docs/maintenance.md."
        )
    remaining = previous[0].decode().replace(BLOCK, "")
    try:
        if remaining.strip():
            write(override, remaining, previous[1])
        else:
            override.unlink()
        compose(root, "config", "--quiet")
    except (InstallError, OSError):
        restore(override, previous)
        raise
    commands(root, remove=True)
    # Retain the key and API-owned database data for a reversible reinstall.
    return True


def commands(root, remove=False):
    """Link the update and switch commands into the mailcow directory, or remove the links."""
    changed = False
    for name, target in COMMANDS.items():
        link = root / name
        wanted = SOURCE / target
        if link.is_symlink():
            if not remove and os.readlink(str(link)) == str(wanted):
                continue
            link.unlink()
            changed = True
        elif link.exists():
            # Never replace a file an operator put there.
            if not remove:
                print(str(link) + " exists and is not a link; it was left as it is.", file=sys.stderr)
            continue
        if not remove and wanted.is_file():
            link.symlink_to(wanted)
            changed = True
    exclude = root / ".git/info/exclude"
    if not remove and exclude.is_file() and not exclude.is_symlink():
        # Keep `git status` of the mailcow checkout as it was. The file is local to that clone.
        text = exclude.read_text()
        missing = ["/" + name for name in COMMANDS if "/" + name not in text.splitlines()]
        if missing:
            separator = "" if not text or text.endswith("\n") else "\n"
            exclude.write_text(text + separator + "\n".join(missing) + "\n")
            changed = True
    return changed


def release_pair():
    try:
        release = json.loads((SOURCE / "deploy/release.json").read_text())
        return (
            image_reference(release["images"]["api"]["image"]),
            image_reference(release["images"]["ui"]["image"]),
        )
    except (OSError, ValueError, KeyError, TypeError, argparse.ArgumentTypeError):
        raise InstallError("Invalid or missing release manifest: deploy/release.json") from None


def start(root, images):
    # Pull both before editing configuration or replacing a running service. Direct pulls
    # also work with the pull_policy: never used by existing custom installations.
    for service, image in zip(SERVICES, images):
        print("Pulling " + service + " (" + image + ")", file=sys.stderr, flush=True)
        run(["docker", "pull", image], root)


def wait_ready(root):
    print("Starting the API and UI and waiting for readiness", file=sys.stderr, flush=True)
    compose(root, "up", "-d", "--no-deps", "--no-build", "--pull", "never", "--wait", "--wait-timeout", "180", *SERVICES)


def followed(configured, release):
    """Images after an update: one pinned by digest, as the installer pins it, moves to the
    release's image; a tag the operator chose stays and is pulled again."""
    return [pinned if "@sha256:" in image else image for image, pinned in zip(configured, release)]


def install(root, api_image, ui_image, release, ui_path=None):
    """Every step of a new managed installation. Run again, it completes or refreshes the
    installation and keeps an image tag the operator chose since."""
    preflight(root)
    model = compose_model(root)
    require_supported_schema(model)
    configured = [model["services"].get(name, {}).get("image") for name in SERVICES]
    defaults = followed(configured, release) if all(configured) and owned(root) else release
    images = [image_reference(ref) for ref in (api_image or defaults[0], ui_image or defaults[1])]
    start(root, images)
    configure(root, *images)
    wait_ready(root)
    routes(root, ui_path=ui_path)
    compose(root, "restart", "ofelia-mailcow")
    commands(root)


def update(root, api_image, ui_image, release=None):
    """Update both services. `release` is this installer's pair: an image that is pinned by
    digest, as the installer pins it, moves to it; a tag the operator chose is pulled again."""
    preflight(root)
    model = compose_model(root)
    require_supported_schema(model)
    current = [model["services"].get(name, {}).get("image") for name in SERVICES]
    if not all(current):
        raise InstallError("Both Modern UI services must already be configured. Use the install guide for a new host.")
    defaults = followed(current, release) if release else current
    images = [image_reference(ref) for ref in (api_image or defaults[0], ui_image or defaults[1])]
    managed = owned(root)
    start(root, images)
    if managed:
        configure(root, *images)
    else:
        update_images(root, *images)
    wait_ready(root)
    if managed:
        routes(root)
    # Refresh even on a retry after a failed activation or scheduler restart.
    compose(root, "restart", "ofelia-mailcow")
    if managed:
        commands(root)


def ui_path(root):
    """The saved browser path of a managed installation, or None before activation."""
    preflight(root)
    if not owned(root) or not (root / "data/conf/nginx/site.restv2.custom").is_file():
        return None
    saved = snapshot(root / "modern-ui/ui-path")
    return saved[0].decode().strip() if saved else "/ng/"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["install", "configure", "update", "update-images", "refresh-dockerapi-ca", "activate", "deactivate", "detach", "ui-path"])
    parser.add_argument("--mailcow-dir", type=Path, required=True)
    parser.add_argument(
        "--ui-path",
        choices=["/ng/", "/"],
        help="UI browser path for install and activate; omitting it preserves the installed mode",
    )
    parser.add_argument(
        "--api-image",
        type=image_reference,
        help="Override the API image pinned in deploy/release.json",
    )
    parser.add_argument(
        "--ui-image",
        type=image_reference,
        help="Override the UI image pinned in deploy/release.json",
    )
    parser.add_argument("--release-images", action="store_true", help="Update both images to the pair in deploy/release.json")
    parser.add_argument("--keep-images", action="store_true", help="Update without moving digest-pinned images to the pair in deploy/release.json")
    args = parser.parse_args()
    if args.release_images and (args.action != "update" or args.api_image or args.ui_image):
        parser.error("--release-images requires update and cannot be combined with image overrides")
    if args.keep_images and (args.action != "update" or args.release_images):
        parser.error("--keep-images requires update and cannot be combined with --release-images")
    if args.ui_path is not None and args.action not in ("install", "activate"):
        parser.error("--ui-path is only supported with install and activate")
    root = args.mailcow_dir.resolve()
    try:
        if args.action == "ui-path":
            print(ui_path(root) or "inactive")
            return 0
        if args.action == "install":
            install(root, args.api_image, args.ui_image, release_pair(), args.ui_path)
            print("Modern UI installation complete.")
            return 0
        if args.action in ("configure", "update", "update-images"):
            if args.release_images or (args.action != "update" and (args.api_image is None or args.ui_image is None)):
                api_image, ui_image = release_pair()
                args.api_image = args.api_image or api_image
                args.ui_image = args.ui_image or ui_image
            if args.action == "update":
                update(root, args.api_image, args.ui_image, None if args.keep_images else release_pair())
                print("Modern UI update complete.")
                return 0
            operation = update_images if args.action == "update-images" else configure
            changed = operation(root, args.api_image, args.ui_image)
        elif args.action == "refresh-dockerapi-ca":
            changed = refresh_dockerapi_ca(root)
        elif args.action == "detach":
            changed = detach(root)
        else:
            changed = routes(root, remove=args.action == "deactivate", ui_path=args.ui_path)
        print(json.dumps({"changed": changed, "action": args.action}))
    except (InstallError, OSError, argparse.ArgumentTypeError) as error:
        print(str(error), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
