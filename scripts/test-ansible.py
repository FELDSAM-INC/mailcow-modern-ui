#!/usr/bin/env python3
"""Run the real playbook in temporary fixtures; simulate Docker mutations only.

Requires root for the playbook's file ownership, Docker Compose, and ansible-playbook
beside this Python interpreter (or on PATH). No mail server or application is started.
"""

import importlib.util
import json
import os
import re
import shutil
import ssl
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b'{"status":"ok"}')

    def do_HEAD(self):
        self.send_response(200)
        self.end_headers()

    def log_message(self, *_args):
        pass


def main():
    if os.geteuid() != 0:
        raise SystemExit(
            "Run as root: the playbook creates root-owned files in a temporary directory."
        )
    playbook = Path(sys.executable).parent / "ansible-playbook"
    if not playbook.is_file():
        playbook = shutil.which("ansible-playbook")
    if not playbook:
        raise SystemExit("Install ansible-core into the Python environment first.")
    spec = importlib.util.spec_from_file_location("fixtures", REPO / "tests/test_manage.py")
    fixture = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fixture)
    test = fixture.InstallationTests()
    test.setUp()
    root = test.root
    server = None
    try:
        cert, key = root / "test.crt", root / "test.key"
        subprocess.run(
            [
                "openssl",
                "req",
                "-x509",
                "-newkey",
                "rsa:2048",
                "-nodes",
                "-days",
                "1",
                "-subj",
                "/CN=localhost",
                "-addext",
                "subjectAltName=DNS:localhost",
                "-keyout",
                str(key),
                "-out",
                str(cert),
            ],
            check=True,
            capture_output=True,
        )
        server = HTTPServer(("127.0.0.1", 0), Handler)
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(cert, key)
        server.socket = tls.wrap_socket(server.socket, server_side=True)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        bindir = root / "bin"
        bindir.mkdir()
        wrapper = """#!/usr/bin/env python3
import json, os, pathlib, subprocess, sys
args = sys.argv[1:]
root = pathlib.Path(os.environ['MODERN_UI_TEST_ROOT'])
assert pathlib.Path.cwd() == root, 'Docker must only operate in the fixture'
with (root / 'commands.jsonl').open('a') as log:
    log.write(json.dumps(args) + '\\n')
if 'config' in args or 'version' in args:
    sys.exit(subprocess.run([REAL_DOCKER] + args).returncode)
if 'wget' in args:
    print(MANIFEST)
elif 'up' in args:
    state = root / 'started'
    replacement = root / 'replace-image'
    if replacement.exists():
        stream = sys.stdout if replacement.read_text() == 'stdout' else sys.stderr
        print('Container fixture Recreated', file=stream)
        replacement.unlink()
    else:
        print('Container fixture Running' if state.exists() else 'Container fixture Created', file=sys.stderr)
    state.touch()
elif not any(word in args for word in ['pull', 'exec', 'restart']):
    raise SystemExit('Unexpected Docker operation')
"""
        wrapper = wrapper.replace("REAL_DOCKER", repr(shutil.which("docker")))
        wrapper = wrapper.replace(
            "MANIFEST", repr((REPO / "tests/nginx/deployment.json").read_text())
        )
        (bindir / "docker").write_text(wrapper)
        (bindir / "docker").chmod(0o755)
        options = {
            "ansible_connection": "local",
            "ansible_become": False,
            "ansible_python_interpreter": sys.executable,
            "mailcow_dir": str(root),
            "mailcow_url": f"https://localhost:{server.server_port}",
            "modern_ui_tools_dir": str(root / "tools"),
            "modern_ui_pull": False,
            "modern_ui_api_image": "ghcr.io/feldsam-inc/mailcow-rest-v2:inventory-test",
            "modern_ui_web_image": "ghcr.io/feldsam-inc/mailcowui-ng:inventory-test",
        }
        env = {
            **os.environ,
            "PATH": str(bindir) + ":" + str(Path(playbook).parent) + ":" + os.environ["PATH"],
            "SSL_CERT_FILE": str(cert),
            "MODERN_UI_TEST_ROOT": str(root),
            "ANSIBLE_NOCOLOR": "1",
        }
        expected_restarts = 0
        release = json.loads((REPO / "deploy/release.json").read_text())
        original_key = None
        paths = ["/", "/", "/ng/", "/ng/", "/ng/", "/ng/", "/ng/", "/ng/"]
        for attempt, path in enumerate(paths, 1):
            if attempt == 7:
                del options["modern_ui_api_image"]
                del options["modern_ui_web_image"]
            if attempt in (4, 5):
                # A newer image under the same tag changes no installer files.
                (root / "replace-image").write_text("stderr" if attempt == 4 else "stdout")
            options["modern_ui_path"] = path
            inventory = root / "inventory.json"
            inventory.write_text(
                json.dumps({"all": {"children": {"mailcow": {"hosts": {"fixture": options}}}}})
            )
            update = [str(REPO / "update.sh"), "--inventory", str(inventory), "--limit", "fixture"]
            if attempt == 1:
                refused = subprocess.run(update, env=env, text=True, capture_output=True, timeout=120)
                assert refused.returncode and "Both Modern UI services" in refused.stdout, refused.stdout + refused.stderr
                assert not (root / "tools").exists()
            result = subprocess.run(
                [str(playbook), "-i", str(inventory), str(REPO / "ansible/install.yml")] if attempt == 1 else update,
                env=env,
                text=True,
                capture_output=True,
                timeout=120,
            )
            if result.returncode:
                raise AssertionError(result.stdout + result.stderr)
            assert os.access(root / "tools/update.sh", os.X_OK)
            assert os.access(root / "tools/switch.sh", os.X_OK)
            recap = next(line for line in result.stdout.splitlines() if "unreachable=" in line)
            if attempt in (2, 6, 8):
                assert re.search(r"changed=0\b", recap), recap
            else:
                expected_restarts += 1
            commands = [
                json.loads(line) for line in (root / "commands.jsonl").read_text().splitlines()
            ]
            assert sum("restart" in command for command in commands) == expected_restarts, (
                f"Pass {attempt}: Ofelia must rediscover replacement containers, and remain unchanged on reruns"
            )
            assert (root / "modern-ui/ui-path").read_text().strip() == path
            assert (root / "data/conf/nginx/site.modern-ui-root.custom").exists() == (path == "/")
            model = json.loads(fixture.manage.compose(root, "config", "--format", "json"))
            for component, service, option in [
                ("api", "restv2-mailcow", "modern_ui_api_image"),
                ("ui", "ng-mailcow", "modern_ui_web_image"),
            ]:
                assert model["services"][service]["image"] == options.get(
                    option, release["images"][component]["image"]
                )
            key_value = (root / "modern-ui/secrets.env").read_bytes()
            if original_key is None:
                original_key = key_value
            assert key_value == original_key, (
                "Changing image selection must retain the application key"
            )
            print(f"Pass {attempt} ({path}): {recap.strip()}")
        assert (root / "tools/scripts/manage.py").is_file()
        assert json.loads((root / "tools/deploy/release.json").read_text()) == release
        commands = [json.loads(line) for line in (root / "commands.jsonl").read_text().splitlines()]
        assert not any("pull" in command for command in commands), (
            "Inventory pull=false was ignored"
        )
        # Run the actual host command copied by Ansible, from the mailcow directory.
        subprocess.run([str(root / "tools/update.sh")], cwd=root, env=env, check=True)
        assert (root / "modern-ui/secrets.env").read_bytes() == original_key
        # The host command links itself and the switch command into the mailcow directory.
        for name, target in fixture.manage.COMMANDS.items():
            assert os.readlink(root / name) == str(root / "tools" / target)
        switched = "/ng/" if path == "/" else "/"
        subprocess.run([str(root / "switch-modern-ui.sh"), switched], cwd=REPO, env=env, check=True)
        assert (root / "modern-ui/ui-path").read_text().strip() == switched
        legacy = fixture.InstallationTests()
        legacy.setUp()
        try:
            legacy.legacy_installation()
            legacy_root = legacy.root
            legacy_bin = legacy_root / "bin"
            legacy_bin.mkdir()
            (legacy_bin / "docker").write_text(wrapper)
            (legacy_bin / "docker").chmod(0o755)
            legacy_options = {
                **options,
                "mailcow_dir": str(legacy_root),
                "modern_ui_tools_dir": str(legacy_root / "tools"),
                "modern_ui_existing_installation": True,
                "modern_ui_pull": True,
                "modern_ui_api_image": "example.invalid/api:updated",
                "modern_ui_web_image": "example.invalid/ui:updated",
            }
            legacy_env = {
                **env,
                "PATH": str(legacy_bin) + ":" + env["PATH"],
                "MODERN_UI_TEST_ROOT": str(legacy_root),
            }
            legacy_inventory = legacy_root / "inventory.json"
            legacy_inventory.write_text(json.dumps({
                "all": {"children": {"mailcow": {"hosts": {"fixture": legacy_options}}}},
            }))
            legacy_key = (legacy_root / "restv2/restv2.env").read_bytes()
            legacy_routes = (legacy_root / "data/conf/nginx/site.restv2.custom").read_bytes()
            expected_model = fixture.manage.compose_model(legacy_root)
            expected_model["services"]["restv2-mailcow"]["image"] = legacy_options["modern_ui_api_image"]
            expected_model["services"]["ng-mailcow"]["image"] = legacy_options["modern_ui_web_image"]
            for attempt in (1, 2):
                result = subprocess.run(
                    [str(REPO / "update.sh"), "--inventory", str(legacy_inventory)],
                    env=legacy_env, text=True, capture_output=True, timeout=120,
                )
                if result.returncode:
                    raise AssertionError(result.stdout + result.stderr)
                recap = next(line for line in result.stdout.splitlines() if "unreachable=" in line)
                if attempt == 2:
                    assert re.search(r"changed=0\b", recap), recap
                assert fixture.manage.compose_model(legacy_root) == expected_model
                assert (legacy_root / "restv2/restv2.env").read_bytes() == legacy_key
                assert (legacy_root / "data/conf/nginx/site.restv2.custom").read_bytes() == legacy_routes
                assert not (legacy_root / "modern-ui/.managed-by").exists()
                assert not (legacy_root / "modern-ui/secrets.env").exists()
                print(f"Existing installation pass {attempt}: {recap.strip()}")
            legacy_commands = [json.loads(line) for line in (legacy_root / "commands.jsonl").read_text().splitlines()]
            assert [command for command in legacy_commands if command[0] == "pull"] == [
                ["pull", legacy_options["modern_ui_api_image"]],
                ["pull", legacy_options["modern_ui_web_image"]],
            ] * 2
            assert sum("restart" in command for command in legacy_commands) == 1
            assert not any("exec" in command for command in legacy_commands), "Existing nginx routes must stay unchanged"
            subprocess.run(
                # The checkout under test must stay at its revision.
                [str(REPO / "update.sh"), "--no-self-update", "--mailcow-dir", str(legacy_root), "--release-images"],
                env=legacy_env, check=True,
            )
            after = fixture.manage.compose_model(legacy_root)
            for service, component in zip(fixture.manage.SERVICES, ("api", "ui")):
                expected_model["services"][service]["image"] = release["images"][component]["image"]
            assert after == expected_model
            assert (legacy_root / "data/conf/nginx/site.restv2.custom").read_bytes() == legacy_routes
        finally:
            legacy.doCleanups()
        print(
            "Passed: release defaults, inventory overrides, key retention, real Compose, HTTPS, idempotence, root-mode switchback and scheduler refresh after image updates. Docker mutations were simulated."
        )
    finally:
        if server:
            server.shutdown()
            server.server_close()
        test.doCleanups()


if __name__ == "__main__":
    main()
