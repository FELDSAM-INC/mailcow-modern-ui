import argparse
import base64
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

spec = importlib.util.spec_from_file_location(
    "manage", str(Path(__file__).parents[1] / "scripts/manage.py")
)
manage = importlib.util.module_from_spec(spec)
spec.loader.exec_module(manage)


class RuntimeTests(unittest.TestCase):
    def test_process_output_is_text_and_failed_processes_do_not_leak_output(self):
        with tempfile.TemporaryDirectory() as directory:
            self.assertEqual(manage.run([sys.executable, "-c", "print('ready')"], directory), "ready\n")
            # The command itself is intentionally included, so generate output absent from argv.
            with self.assertRaises(manage.InstallError) as failure:
                manage.run([sys.executable, "-c", "import sys; print(chr(83)*20); sys.stderr.write(chr(84)*20); sys.exit(1)"], directory)
            self.assertNotIn("S" * 20, str(failure.exception))
            self.assertNotIn("T" * 20, str(failure.exception))

    def test_restore_removes_new_files_and_ignores_only_missing_files(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "new-config"
            manage.restore(path, None)
            path.write_text("temporary")
            manage.restore(path, None)
            self.assertFalse(path.exists())
            path.mkdir()
            with self.assertRaises(IsADirectoryError):
                manage.restore(path, None)


class InstallationTests(unittest.TestCase):
    """Compile real Compose configurations without starting containers or using a server."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="modern-ui-test-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.env_patch = patch.dict(os.environ, {"COMPOSE_FILE": ""})
        self.env_patch.start()
        self.addCleanup(self.env_patch.stop)
        (self.root / "docker-compose.yml").write_text("""services:
  php-fpm-mailcow:
    image: example.invalid/php:test
    environment:
      DB_VERSION: "02112026_1600"
  mysql-mailcow:
    image: example.invalid/mysql:test
    networks: [mailcow-network]
  redis-mailcow:
    image: example.invalid/redis:test
    networks: [mailcow-network]
  nginx-mailcow:
    image: example.invalid/nginx:test
  ofelia-mailcow:
    image: example.invalid/ofelia:test
networks:
  mailcow-network: {}
volumes:
  rspamd-vol-1: {}
""")
        (self.root / "mailcow.conf").write_text("""MAILCOW_HOSTNAME=mail.example.org
TZ=Etc/UTC
DBNAME=mailcow
DBUSER=mailcow
DBPASS=test-password-not-a-real-credential
REDISPASS=test-redis-not-a-real-credential
COMPOSE_PROJECT_NAME=modern-ui-test
""")
        (self.root / ".env").symlink_to("mailcow.conf")
        for name in [
            "data/conf/nginx",
            "data/web/inc",
            "data/web/lang",
            "data/conf/rspamd/custom",
            "data/assets/templates",
            "data/conf/dovecot",
        ]:
            (self.root / name).mkdir(parents=True, exist_ok=True)
        for name in ["global_sieve_before", "global_sieve_after"]:
            (self.root / "data/conf/dovecot" / name).touch()

    def configure(self):
        return manage.configure(
            self.root,
            "ghcr.io/feldsam-inc/mailcow-rest-v2:latest",
            "ghcr.io/feldsam-inc/mailcowui-ng:latest",
        )

    def test_nginx_client_address_uses_upstream_trust_rules_when_available(self):
        self.assertIn("REMOTE_ADDR $remote_addr;", manage.nginx_template(self.root, "site.restv2.custom"))
        templates = self.root / "data/conf/nginx/templates"
        templates.mkdir()
        (templates / "nginx.conf.j2").write_text("map $sogo_auth_internal $mailcow_client_ip { default $remote_addr; }\n")
        self.assertIn("REMOTE_ADDR $mailcow_client_ip;", manage.nginx_template(self.root, "site.restv2.custom"))
        self.assertIn("X-Real-IP $mailcow_client_ip;", manage.nginx_template(self.root, "modern-ui-root-proxy.custom"))

    def test_old_schema_is_refused_before_configuring_the_addon(self):
        compose_file = self.root / "docker-compose.yml"
        compose_file.write_text(compose_file.read_text().replace('02112026_1600', '18082026_1200'))
        with self.assertRaisesRegex(
            manage.InstallError,
            "Update mailcow to 2026-11 or later before .* up to database schema 16122026_1435: 2026-12a, "
            "and later releases that keep that schema",
        ):
            self.configure()
        self.assertFalse((self.root / "docker-compose.override.yml").exists())
        self.assertFalse((self.root / "modern-ui").exists())

    def test_a_schema_newer_than_this_version_knows_asks_for_a_newer_modern_ui(self):
        # mailcow was updated first: the remedy is a newer Modern UI, not another mailcow.
        compose_file = self.root / "docker-compose.yml"
        compose_file.write_text(compose_file.read_text().replace('02112026_1600', '05012027_0900'))
        with self.assertRaisesRegex(
            manage.InstallError,
            r"newer than this version of the Modern UI supports \(up to 16122026_1435, the schema of mailcow "
            r"2026-12a\).*update-modern-ui",
        ):
            self.configure()
        self.assertFalse((self.root / "modern-ui").exists())

    def test_only_the_schema_decides_not_the_name_of_the_mailcow_release(self):
        # A later mailcow release that keeps a supported schema is accepted without a new version
        # of the Modern UI. Such a release differs in its images, here a newer PHP-FPM.
        for schema in ("02112026_1600", "16122026_1435"):
            manage.require_supported_schema({"services": {"php-fpm-mailcow": {
                "image": "ghcr.io/mailcow/phpfpm:8.5.15-1",
                "environment": {"DB_VERSION": schema},
            }}})

    def test_every_schema_of_the_release_manifest_is_accepted(self):
        supported = json.loads((manage.SOURCE / "deploy/release.json").read_text())["mailcow"]
        self.assertEqual(supported["supportedSchemas"], ["02112026_1600", "16122026_1435"])
        self.assertEqual(supported["supportedReleases"], ["2026-11", "2026-11a", "2026-11b", "2026-12", "2026-12a"])
        compose_file = self.root / "docker-compose.yml"
        compose_file.write_text(compose_file.read_text().replace('02112026_1600', '16122026_1435'))
        self.configure()
        self.assertTrue((self.root / "modern-ui/compose.yml").exists())

    def test_cli_defaults_install_the_fixed_preview_pair(self):
        release = json.loads((manage.SOURCE / "deploy/release.json").read_text())
        with patch("sys.argv", ["manage.py", "configure", "--mailcow-dir", str(self.root)]):
            with patch("sys.stdout", new_callable=io.StringIO):
                self.assertEqual(manage.main(), 0)
        model = json.loads(manage.compose(self.root, "config", "--format", "json"))
        for component, service in [("api", "restv2-mailcow"), ("ui", "ng-mailcow")]:
            expected = release["images"][component]["image"]
            self.assertRegex(expected, r"@sha256:[0-9a-f]{64}$")
            self.assertEqual(model["services"][service]["image"], expected)

    def test_cli_image_overrides_take_precedence_over_release_defaults(self):
        args = [
            "manage.py", "configure", "--mailcow-dir", str(self.root),
            "--api-image", "ghcr.io/feldsam-inc/mailcow-rest-v2:custom",
            "--ui-image", "ghcr.io/feldsam-inc/mailcowui-ng:custom",
        ]
        with patch("sys.argv", args), patch("sys.stdout", new_callable=io.StringIO):
            self.assertEqual(manage.main(), 0)
        model = json.loads(manage.compose(self.root, "config", "--format", "json"))
        self.assertEqual(model["services"]["restv2-mailcow"]["image"], args[-3])
        self.assertEqual(model["services"]["ng-mailcow"]["image"], args[-1])

    def test_invalid_release_defaults_fail_before_configuration_changes(self):
        source = self.root / "invalid-release"
        (source / "deploy").mkdir(parents=True)
        (source / "deploy/release.json").write_text('{"images": {}}')
        with patch.object(manage, "SOURCE", source):
            with patch("sys.argv", ["manage.py", "configure", "--mailcow-dir", str(self.root)]):
                with patch("sys.stderr", new_callable=io.StringIO) as error:
                    self.assertEqual(manage.main(), 1)
        self.assertIn("release manifest", error.getvalue())
        self.assertFalse((self.root / "modern-ui").exists())
        self.assertFalse((self.root / "docker-compose.override.yml").exists())

    def test_addon_containers_run_with_restricted_privileges(self):
        self.configure()
        model = json.loads(manage.compose(self.root, "config", "--format", "json"))
        for name in ["restv2-mailcow", "ng-mailcow"]:
            service = model["services"][name]
            self.assertTrue(service["read_only"])
            self.assertEqual(service["cap_drop"], ["ALL"])
            self.assertIn("no-new-privileges:true", service["security_opt"])
            self.assertFalse(service.get("privileged", False))
            self.assertFalse(service.get("ports"))
            self.assertFalse(any("docker.sock" in volume.get("source", "")
                                 for volume in service.get("volumes", [])))

    def test_compose_paths_secrets_and_service_isolation(self):
        self.assertTrue(self.configure())
        model = json.loads(manage.compose(self.root, "config", "--format", "json"))
        api = model["services"]["restv2-mailcow"]
        self.assertEqual(api["environment"]["MAILCOW_HOSTNAME"], "mail.example.org")
        self.assertEqual(api["environment"]["RESTV2_DEFAULT_DKIM_SELECTOR"], "dkim")
        self.assertEqual(len(base64.b64decode(api["environment"]["APP_KEY"][7:])), 32)
        self.assertEqual(api["environment"]["DBPASS"], "test-password-not-a-real-credential")
        mounts = {volume["target"]: volume["source"] for volume in api["volumes"]}
        self.assertEqual(mounts["/mailcow/web/inc"], str(self.root / "data/web/inc"))
        self.assertEqual(
            mounts["/mailcow/global_sieve/before"],
            str(self.root / "data/conf/dovecot/global_sieve_before"),
        )
        for name in manage.SERVICES:
            self.assertTrue(model["services"][name]["read_only"])
            self.assertNotIn("ports", model["services"][name])
        self.assertEqual((self.root / "modern-ui").stat().st_mode & 0o777, 0o700)
        self.assertEqual((self.root / "modern-ui/secrets.env").stat().st_mode & 0o777, 0o600)
        self.assertEqual((self.root / "modern-ui/.gitignore").read_text(), "*\n")

    def test_rerun_preserves_key_and_makes_no_changes(self):
        self.configure()
        key = (self.root / "modern-ui/secrets.env").read_bytes()
        self.assertFalse(self.configure())
        self.assertEqual((self.root / "modern-ui/secrets.env").read_bytes(), key)

    def test_existing_override_and_configuration_remain_intact(self):
        override = (
            "# My custom configuration\nservices:\n  nginx-mailcow:\n    restart: unless-stopped\n"
        )
        (self.root / "docker-compose.override.yml").write_text(override)
        original_conf = (self.root / "mailcow.conf").read_bytes()
        self.configure()
        self.assertTrue(
            (self.root / "docker-compose.override.yml").read_text().startswith(override)
        )
        self.assertEqual((self.root / "modern-ui/override.before-install").read_text(), override)
        self.assertEqual((self.root / "mailcow.conf").read_bytes(), original_conf)

    def test_existing_key_is_adopted(self):
        value = "base64:" + base64.b64encode(b"k" * 32).decode()
        with (self.root / "mailcow.conf").open("a") as stream:
            stream.write('RESTV2_APP_KEY="' + value + '"\n')
        self.configure()
        self.assertEqual(
            (self.root / "modern-ui/secrets.env").read_text(), "APP_KEY=" + value + "\n"
        )

    def test_invalid_or_missing_key_is_never_rotated(self):
        self.configure()
        key = self.root / "modern-ui/secrets.env"
        key.write_text("APP_KEY=invalid\n")
        with self.assertRaisesRegex(manage.InstallError, "Invalid application key"):
            self.configure()
        self.assertEqual(key.read_text(), "APP_KEY=invalid\n")
        key.unlink()
        with self.assertRaisesRegex(manage.InstallError, "key is missing"):
            self.configure()

    def test_invalid_compose_rolls_back_override_and_secret(self):
        original = manage.compose

        def fail_config(root, *args):
            if args == ("config", "--quiet"):
                raise manage.InstallError("invalid test configuration")
            return original(root, *args)

        with patch.object(manage, "compose", side_effect=fail_config):
            with self.assertRaises(manage.InstallError):
                self.configure()
        self.assertFalse((self.root / "docker-compose.override.yml").exists())
        self.assertFalse((self.root / "modern-ui/secrets.env").exists())
        self.assertFalse(manage.owned(self.root))

    def test_existing_include_and_conflicting_services_are_rejected(self):
        override = self.root / "docker-compose.override.yml"
        for content in [
            "include: [other.yml]\n",
            "services:\n  ng-mailcow:\n    image: example.invalid/ui:test\n",
        ]:
            with self.subTest(content=content):
                override.write_text(content)
                with self.assertRaises(manage.InstallError):
                    self.configure()
                self.assertEqual(override.read_text(), content)
                self.assertFalse((self.root / "modern-ui/secrets.env").exists())

    def test_symlink_override_is_not_followed(self):
        target = self.root / "unrelated.yml"
        target.write_text("private content")
        (self.root / "docker-compose.override.yml").symlink_to(target)
        with self.assertRaisesRegex(manage.InstallError, "symlink"):
            self.configure()
        self.assertEqual(target.read_text(), "private content")

    def test_symlink_secret_is_not_followed(self):
        self.configure()
        target = self.root / "unrelated-secret"
        target.write_text("private content")
        secret = self.root / "modern-ui/secrets.env"
        secret.unlink()
        secret.symlink_to(target)
        with self.assertRaisesRegex(manage.InstallError, "symlink"):
            self.configure()
        self.assertEqual(target.read_text(), "private content")

    def test_existing_nginx_routes_are_not_overwritten(self):
        route = self.root / "data/conf/nginx/site.restv2.custom"
        route.write_text("existing installation")
        with self.assertRaisesRegex(manage.InstallError, "Existing site"):
            self.configure()
        self.assertEqual(route.read_text(), "existing installation")

    def legacy_installation(self):
        directory = self.root / "restv2"
        directory.mkdir()
        (directory / "restv2.env").write_text(
            "APP_KEY=base64:" + base64.b64encode(b"k" * 32).decode() + "\n"
            "RESTV2_DEFAULT_UI_NAME=Existing brand\n"
            "RESTV2_DEFAULT_LOGO_URL=/img/operator.svg\n"
        )
        text = """# Existing operator settings must survive updates.
services:
  nginx-mailcow:
    restart: unless-stopped
  restv2-mailcow:
    image: example.invalid/api:old # locally built API
    pull_policy: never
    env_file: ./restv2/restv2.env
    environment:
      RESTV2_DEFAULT_DKIM_SELECTOR: operator
    volumes:
      - ./restv2:/operator-config:ro
    labels:
      operator.custom: retained
    networks: [mailcow-network]
  ng-mailcow:
    image: 'example.invalid/ui:old'
    networks: [mailcow-network]
"""
        (self.root / "docker-compose.override.yml").write_text(text)
        (self.root / "data/conf/nginx/site.restv2.custom").write_text("existing operator routes\n")
        return text

    def test_host_update_refuses_a_fresh_installation(self):
        with self.assertRaisesRegex(manage.InstallError, "must already be configured"):
            manage.update(self.root, None, None)
        self.assertFalse((self.root / "modern-ui").exists())

    def test_the_dockerapi_certificate_is_not_pinned_and_an_earlier_copy_is_removed(self):
        base = self.root / "docker-compose.yml"
        base.write_text(base.read_text().replace("services:\n", "services:\n  dockerapi-mailcow:\n    image: example.invalid/dockerapi:test\n"))
        real_compose = manage.compose

        def docker(root, *args, **kwargs):
            # Nothing is read from the dockerapi container any more.
            self.assertNotIn("exec", args)
            return real_compose(root, *args, **kwargs)

        def service():
            return manage.compose_model(self.root)["services"]["restv2-mailcow"]

        trust = self.root / "modern-ui/dockerapi-trust"
        with patch.object(manage, "compose", side_effect=docker):
            self.configure()
            self.assertFalse(trust.exists())
            self.assertFalse(service()["environment"]["RESTV2_DOCKERAPI_CA_FILE"])
            self.assertEqual(service()["environment"]["RESTV2_DOCKERAPI_URL"], "https://dockerapi:443")
            self.assertNotIn("dockerapi-trust", json.dumps(service()["volumes"]))
            # The copy that version 1.1.1 and earlier kept is removed with its directory.
            trust.mkdir()
            (trust / "dockerapi.pem").write_text("an outdated certificate\n")
            self.configure()
            self.assertFalse(trust.exists())
            # A directory that holds anything else is the operator's and stays.
            trust.mkdir()
            (trust / "dockerapi.pem").write_text("an outdated certificate\n")
            (trust / "notes.txt").write_text("the operator's file\n")
            self.configure()
            self.assertEqual(sorted(path.name for path in trust.iterdir()), ["dockerapi.pem", "notes.txt"])
            # The command of earlier versions still exists and changes nothing.
            self.assertFalse(manage.refresh_dockerapi_ca(self.root))
            self.assertEqual((trust / "dockerapi.pem").read_text(), "an outdated certificate\n")
        # An operator's own endpoint keeps its own CA setting.
        with patch.dict(os.environ, {"RESTV2_DOCKERAPI_URL": "https://operator.example", "RESTV2_DOCKERAPI_CA_FILE": "/mailcow/tpls/operator-ca.pem"}):
            self.configure()
            self.assertEqual(service()["environment"]["RESTV2_DOCKERAPI_URL"], "https://operator.example")
            self.assertEqual(service()["environment"]["RESTV2_DOCKERAPI_CA_FILE"], "/mailcow/tpls/operator-ca.pem")

    def test_host_update_preserves_configured_pair_when_the_second_pull_fails(self):
        original = self.legacy_installation()
        run = manage.run
        pulled = []

        def docker(args, root):
            if args[:2] == ["docker", "pull"]:
                pulled.append(args[2])
                if len(pulled) == 2:
                    raise manage.InstallError("pull failed")
                return ""
            self.assertNotIn("up", args)
            return run(args, root)

        with patch.object(manage, "run", side_effect=docker):
            with self.assertRaisesRegex(manage.InstallError, "pull failed"):
                manage.update(self.root, "example.invalid/api:new", None)
        self.assertEqual(pulled, ["example.invalid/api:new", "example.invalid/ui:old"])
        self.assertEqual((self.root / "docker-compose.override.yml").read_text(), original)

    def test_existing_update_changes_only_images_and_preserves_branding_key_and_routes(self):
        original = self.legacy_installation()
        secret = (self.root / "restv2/restv2.env").read_bytes()
        before = manage.compose_model(self.root)
        api, ui = "example.invalid/api:new", "example.invalid/ui:new"
        args = ["manage.py", "update-images", "--mailcow-dir", str(self.root),
                "--api-image", api, "--ui-image", ui]
        with patch("sys.argv", args), patch("sys.stdout", new_callable=io.StringIO) as output:
            self.assertEqual(manage.main(), 0)
        self.assertEqual(json.loads(output.getvalue()), {"changed": True, "action": "update-images"})
        before["services"]["restv2-mailcow"]["image"] = api
        before["services"]["ng-mailcow"]["image"] = ui
        self.assertEqual(manage.compose_model(self.root), before)
        self.assertEqual((self.root / "restv2/restv2.env").read_bytes(), secret)
        self.assertEqual((self.root / "data/conf/nginx/site.restv2.custom").read_text(), "existing operator routes\n")
        self.assertFalse(manage.owned(self.root))
        self.assertFalse((self.root / "modern-ui/secrets.env").exists())
        backup = self.root / "modern-ui/override.before-image-update"
        self.assertEqual(backup.read_text(), original)
        self.assertEqual(backup.stat().st_mode & 0o777, 0o600)
        self.assertFalse(manage.update_images(self.root, api, ui))
        self.assertIn("# locally built API", (self.root / "docker-compose.override.yml").read_text())

    def test_legacy_image_update_requires_the_november_schema_before_editing(self):
        original = self.legacy_installation()
        compose_file = self.root / "docker-compose.yml"
        compose_file.write_text(compose_file.read_text().replace("02112026_1600", "18082026_1200"))
        with self.assertRaisesRegex(manage.InstallError, "Update mailcow"):
            manage.update_images(self.root, "example.invalid/api:new", "example.invalid/ui:new")
        self.assertEqual((self.root / "docker-compose.override.yml").read_text(), original)

    def test_existing_update_rolls_back_when_other_effective_settings_change(self):
        original = self.legacy_installation()
        execute = manage.compose
        reads = []

        def changed_configuration(root, *args, **kwargs):
            result = execute(root, *args, **kwargs)
            if args == ("config", "--format", "json"):
                reads.append(True)
                if len(reads) == 2:
                    model = json.loads(result)
                    model["services"]["restv2-mailcow"]["environment"]["APP_KEY"] = "changed"
                    return json.dumps(model)
            return result

        with patch.object(manage, "compose", side_effect=changed_configuration):
            with self.assertRaisesRegex(manage.InstallError, "other Compose settings"):
                manage.update_images(self.root, "example.invalid/api:new", "example.invalid/ui:new")
        self.assertEqual((self.root / "docker-compose.override.yml").read_text(), original)

    def test_existing_update_rolls_back_when_compose_validation_fails(self):
        original = self.legacy_installation()
        model = manage.compose_model(self.root)
        with patch.object(manage, "compose_model", side_effect=[model, manage.InstallError("invalid")]):
            with self.assertRaises(manage.InstallError):
                manage.update_images(self.root, "example.invalid/api:new", "example.invalid/ui:new")
        self.assertEqual((self.root / "docker-compose.override.yml").read_text(), original)

    def test_existing_update_rejects_nonliteral_images_and_managed_installations(self):
        original = self.legacy_installation()
        override = self.root / "docker-compose.override.yml"
        override.write_text(original.replace("example.invalid/api:old", "${OPERATOR_IMAGE}"))
        with self.assertRaisesRegex(manage.InstallError, "literal image"):
            manage.update_images(self.root, "example.invalid/api:new", "example.invalid/ui:new")
        self.assertFalse((self.root / "modern-ui").exists())
        override.write_text(original.replace("  ng-mailcow:\n    image: 'example.invalid/ui:old'", "  ng-mailcow: {image: 'example.invalid/ui:old'}"))
        with self.assertRaisesRegex(manage.InstallError, "one image each"):
            manage.update_images(self.root, "example.invalid/api:new", "example.invalid/ui:new")
        override.unlink()
        (self.root / "data/conf/nginx/site.restv2.custom").unlink()
        self.configure()
        with self.assertRaisesRegex(manage.InstallError, "use configure"):
            manage.update_images(self.root, "example.invalid/api:new", "example.invalid/ui:new")

    def test_failed_nginx_test_restores_previous_file(self):
        self.configure()
        route = self.root / "data/conf/nginx/site.restv2.custom"
        route.write_text("previous routes")
        with patch.object(
            manage,
            "compose",
            side_effect=[self.root_manifest(), manage.InstallError("test failure"), "", ""],
        ):
            with self.assertRaisesRegex(manage.InstallError, "previous file was restored"):
                manage.routes(self.root)
        self.assertEqual(route.read_text(), "previous routes")

    def test_failed_first_nginx_activation_removes_new_file(self):
        self.configure()
        with patch.object(
            manage,
            "compose",
            side_effect=[self.root_manifest(), "", manage.InstallError("reload failure"), "", ""],
        ):
            with self.assertRaises(manage.InstallError):
                manage.routes(self.root)
        self.assertFalse((self.root / "data/conf/nginx/site.restv2.custom").exists())

    def test_nginx_activation_is_idempotent(self):
        self.configure()
        with patch.object(manage, "compose", return_value=self.root_manifest()) as execute:
            self.assertTrue(manage.routes(self.root))
            # The manifest read, the configuration test and the reload.
            self.assertEqual(execute.call_count, 3)
            self.assertFalse(manage.routes(self.root))
            # Unchanged routes only read the manifest again: nginx is left alone.
            self.assertEqual(execute.call_count, 4)

    def root_manifest(self, **overrides):
        manifest = {
            "rootRoutingVersion": 1,
            "quarantineNotificationLinks": True,
            "supportedUiPaths": ["/ng/", "/"],
            "routeRoots": ["domains", "sign-in", "sso", "reset-password"],
        }
        manifest.update(overrides)
        return json.dumps({key: value for key, value in manifest.items() if value is not None})

    def test_quarantine_links_are_routed_only_for_a_ui_that_declares_the_page(self):
        self.configure()
        route = self.root / "data/conf/nginx/site.restv2.custom"
        location = 'location ~ "^/qhandler/(?:release|delete)/[a-f0-9]{64}/?$"'
        undeclared = [
            self.root_manifest(quarantineNotificationLinks=None),
            self.root_manifest(quarantineNotificationLinks=False),
            self.root_manifest(quarantineNotificationLinks="true"),
            self.root_manifest(quarantineNotificationLinks=1),
            "<html>old app</html>",
            "[]",
            "",
        ]
        for manifest in undeclared:
            with self.subTest(manifest=manifest), patch.object(manage, "compose", return_value=manifest):
                manage.routes(self.root)
                self.assertNotIn("qhandler", route.read_text())
                # The API, the app and its outage answer stay routed.
                for kept in ["location ^~ /api/v2/", "location ^~ /ng/", "location @modern_ui_unavailable"]:
                    self.assertIn(kept, route.read_text())
        # A stopped UI: the manifest read fails, nginx commands succeed.
        with patch.object(manage, "compose", side_effect=[manage.InstallError("not running")]):
            self.assertFalse(manage.routes(self.root))
        self.assertNotIn("qhandler", route.read_text())
        with patch.object(manage, "compose", return_value=self.root_manifest()):
            self.assertTrue(manage.routes(self.root))
            self.assertIn(location, route.read_text())
            self.assertFalse(manage.routes(self.root))
        # Reverting to an older image hands the links back to mailcow on the next activation.
        with patch.object(manage, "compose", return_value=self.root_manifest(quarantineNotificationLinks=None)):
            self.assertTrue(manage.routes(self.root))
        self.assertNotIn("qhandler", route.read_text())

    def test_quarantine_links_follow_the_declaration_in_root_mode(self):
        self.configure()
        route = self.root / "data/conf/nginx/site.restv2.custom"
        with patch.object(manage, "compose", return_value=self.root_manifest(quarantineNotificationLinks=None)):
            self.assertTrue(manage.routes(self.root, ui_path="/"))
        self.assertNotIn("qhandler", route.read_text())
        self.assertTrue((self.root / "data/conf/nginx/site.modern-ui-root.custom").exists())
        with patch.object(manage, "compose", return_value=self.root_manifest()):
            self.assertTrue(manage.routes(self.root))
        self.assertIn("location ~ \"^/qhandler/", route.read_text())
        # The UI never claims the classic handler's namespace as one of its own roots.
        self.assertNotIn("qhandler", (self.root / "data/conf/nginx/site.modern-ui-root.custom").read_text())
        with patch.object(manage, "compose", return_value=self.root_manifest(routeRoots=["qhandler"])):
            with self.assertRaises(manage.InstallError):
                manage.routes(self.root)

    def test_quarantine_link_routes_never_forward_or_log_the_secret(self):
        full = manage.nginx_template(self.root, "site.restv2.custom")
        block = manage.LINK_ROUTES.search(full).group(0)
        self.assertEqual(manage.nginx_template(self.root, "site.restv2.custom", False), full.replace(block, ""))
        self.assertEqual(full.count("# BEGIN quarantine-notification-links"), 1)
        self.assertEqual(full.count("qhandler"), block.count("qhandler"))
        for required in [
            "access_log off;",
            "error_log /dev/null;",
            'proxy_set_header Referer "";',
            # A fixed upstream address: the request's own path and query are not passed on.
            "proxy_pass $notification_ui/ng/index.html;",
            "if ($request_method !~ ^(?:GET|HEAD)$) { return 405; }",
            'add_header Cache-Control "no-store" always;',
            'add_header Referrer-Policy "no-referrer" always;',
            'add_header X-Frame-Options "DENY" always;',
        ]:
            self.assertIn(required, block)
        for forbidden in ["$request_uri", "$uri", "$args", "$1", "$is_args", "fastcgi_pass"]:
            # Only the classic form post rewrites to qhandler.php with the captured parts.
            lines = [line for line in block.splitlines() if forbidden in line and not line.lstrip().startswith("#")]
            self.assertTrue(all("rewrite" in line for line in lines), (forbidden, lines))

    def test_root_activation_preserves_the_selection_on_updates_and_can_switch_back(self):
        self.configure()
        with patch.object(manage, "compose", return_value=self.root_manifest()):
            self.assertTrue(manage.routes(self.root, ui_path="/"))
            self.assertFalse(manage.routes(self.root))
            snippet = self.root / "data/conf/nginx/site.modern-ui-root.custom"
            self.assertIn("domains|reset-password|sign-in|sso", snippet.read_text())
            self.assertEqual((self.root / "modern-ui/ui-path").read_text(), "/\n")
            self.assertTrue(manage.routes(self.root, ui_path="/ng/"))
            self.assertFalse(snippet.exists())
            self.assertFalse((self.root / "data/conf/nginx/modern-ui-root-proxy.custom").exists())
            self.assertEqual((self.root / "modern-ui/ui-path").read_text(), "/ng/\n")

    def test_root_activation_rejects_old_images_and_internal_route_collisions(self):
        self.configure()
        invalid = [
            "<html>old app</html>",
            "{}",
            json.dumps({"rootRoutingVersion": 1, "supportedUiPaths": ["/"], "routeRoots": ["api"]}),
            json.dumps(
                {
                    "rootRoutingVersion": 1,
                    "supportedUiPaths": ["/"],
                    "routeRoots": ["x); return 200;"],
                }
            ),
        ]
        for manifest in invalid:
            with self.subTest(manifest=manifest), patch.object(manage, "compose", return_value=manifest):
                with self.assertRaises(manage.InstallError):
                    manage.routes(self.root, ui_path="/")
                self.assertFalse(
                    (self.root / "data/conf/nginx/site.modern-ui-root.custom").exists()
                )
                self.assertFalse((self.root / "modern-ui/ui-path").exists())

    def test_failed_root_activation_restores_all_files_and_previous_mode(self):
        self.configure()
        with patch.object(manage, "compose", return_value=""):
            manage.routes(self.root)
        old = (self.root / "data/conf/nginx/site.restv2.custom").read_bytes()
        with patch.object(
            manage,
            "compose",
            side_effect=[self.root_manifest(), manage.InstallError("bad nginx"), "", ""],
        ):
            with self.assertRaises(manage.InstallError):
                manage.routes(self.root, ui_path="/")
        self.assertEqual((self.root / "data/conf/nginx/site.restv2.custom").read_bytes(), old)
        self.assertEqual((self.root / "modern-ui/ui-path").read_text(), "/ng/\n")
        self.assertFalse((self.root / "data/conf/nginx/site.modern-ui-root.custom").exists())
        self.assertFalse((self.root / "data/conf/nginx/modern-ui-root-proxy.custom").exists())

    def test_deactivation_removes_both_modes_without_rotating_key(self):
        self.configure()
        key = (self.root / "modern-ui/secrets.env").read_bytes()
        with patch.object(manage, "compose", return_value=self.root_manifest()):
            manage.routes(self.root, ui_path="/")
            self.assertTrue(manage.routes(self.root, remove=True))
            self.assertFalse(manage.routes(self.root, remove=True))
        self.assertFalse(list((self.root / "data/conf/nginx").glob("*.custom")))
        self.assertEqual((self.root / "modern-ui/secrets.env").read_bytes(), key)

    def test_detach_retains_key_and_other_overrides(self):
        (self.root / "docker-compose.override.yml").write_text(
            "services:\n  nginx-mailcow:\n    restart: always\n"
        )
        self.configure()
        original = manage.compose

        def stopped(root, *args):
            if args[0] == "ps":
                return ""
            return original(root, *args)

        with patch.object(manage, "compose", side_effect=stopped):
            self.assertTrue(manage.detach(self.root))
        self.assertNotIn(manage.BLOCK, (self.root / "docker-compose.override.yml").read_text())
        self.assertIn("restart: always", (self.root / "docker-compose.override.yml").read_text())
        self.assertTrue((self.root / "modern-ui/secrets.env").exists())
        self.assertTrue(self.configure())

    def test_detach_refuses_to_orphan_containers(self):
        self.configure()
        with patch.object(manage, "compose", return_value="container-id\n"):
            with self.assertRaisesRegex(manage.InstallError, "Stop and remove"):
                manage.detach(self.root)
        self.assertIn(manage.BLOCK, (self.root / "docker-compose.override.yml").read_text())

    def offline(self):
        """Runs Compose configuration for real, and records pulls, starts and nginx commands."""
        calls = []
        real_run, real_compose = manage.run, manage.compose

        def run(args, root, input_text=None):
            if args[:2] == ["docker", "pull"]:
                calls.append(("pull", args[2]))
                return ""
            return real_run(args, root, input_text)

        def compose(root, *args, **kwargs):
            if args[0] in ("up", "restart"):
                calls.append((args[0],) + tuple(name for name in args if name.endswith("-mailcow")))
                return ""
            if args[0] == "exec":
                if "wget" in args:
                    return self.root_manifest()
                calls.append(("nginx",) + args[4:])
                return ""
            return real_compose(root, *args, **kwargs)

        return calls, patch.object(manage, "run", side_effect=run), patch.object(manage, "compose", side_effect=compose)

    def images(self):
        services = manage.compose_model(self.root)["services"]
        return [services[name]["image"] for name in manage.SERVICES]

    def test_install_runs_every_step_and_can_be_repeated(self):
        api, ui = "example.invalid/api@sha256:" + "a" * 64, "example.invalid/ui@sha256:" + "b" * 64
        calls, run, compose = self.offline()
        with run, compose, patch("sys.stderr", new_callable=io.StringIO):
            manage.install(self.root, None, None, (api, ui), "/")
            self.assertEqual(calls, [
                ("pull", api),
                ("pull", ui),
                ("up",) + manage.SERVICES,
                ("nginx", "-t"),
                ("nginx", "-s", "reload"),
                ("restart", "ofelia-mailcow"),
            ])
            self.assertEqual(self.images(), [api, ui])
            self.assertTrue(manage.owned(self.root))
            self.assertEqual(manage.ui_path(self.root), "/")
            self.assertTrue((self.root / "data/conf/nginx/site.modern-ui-root.custom").is_file())
            for name, target in manage.COMMANDS.items():
                self.assertEqual(os.readlink(str(self.root / name)), str(manage.SOURCE / target))
            key = (self.root / "modern-ui/secrets.env").read_bytes()
            del calls[:]
            # A second run keeps the key and the chosen path, and changes no route.
            manage.install(self.root, None, None, (api, ui))
            self.assertEqual([call[0] for call in calls], ["pull", "pull", "up", "restart"])
            self.assertEqual((self.root / "modern-ui/secrets.env").read_bytes(), key)
            self.assertEqual(manage.ui_path(self.root), "/")
            # Run on an existing installation, it follows a newer release like an update does
            # and keeps an image tag the operator chose.
            newer = ("example.invalid/api@sha256:" + "c" * 64, "example.invalid/ui@sha256:" + "d" * 64)
            manage.configure(self.root, api, "example.invalid/ui:latest")
            manage.install(self.root, None, None, newer)
            self.assertEqual(self.images(), [newer[0], "example.invalid/ui:latest"])
            manage.install(self.root, None, ui, newer)
            self.assertEqual(self.images(), [newer[0], ui])

    def test_install_refuses_an_old_schema_before_pulling(self):
        compose_file = self.root / "docker-compose.yml"
        compose_file.write_text(compose_file.read_text().replace("02112026_1600", "18082026_1200"))
        calls, run, compose = self.offline()
        with run, compose, self.assertRaises(manage.InstallError):
            manage.install(self.root, None, None, ("example.invalid/api:new", "example.invalid/ui:new"))
        self.assertEqual(calls, [])
        self.assertFalse((self.root / "modern-ui").exists())

    def test_update_moves_digest_pins_to_the_release_and_pulls_chosen_tags_again(self):
        old = ["example.invalid/api@sha256:" + "1" * 64, "example.invalid/ui@sha256:" + "2" * 64]
        release = ("example.invalid/api@sha256:" + "3" * 64, "example.invalid/ui@sha256:" + "4" * 64)
        manage.configure(self.root, *old)
        calls, run, compose = self.offline()
        with run, compose, patch("sys.stderr", new_callable=io.StringIO):
            with patch.object(manage, "routes", return_value=False):
                manage.update(self.root, None, None, release)
                self.assertEqual(calls[:2], [("pull", release[0]), ("pull", release[1])])
                self.assertEqual(self.images(), list(release))
                # A tag the operator chose stays; the other image still follows the release.
                manage.configure(self.root, "example.invalid/api:latest", old[1])
                del calls[:]
                manage.update(self.root, None, None, release)
                self.assertEqual(calls[:2], [("pull", "example.invalid/api:latest"), ("pull", release[1])])
                self.assertEqual(self.images(), ["example.invalid/api:latest", release[1]])
                # Without a release (--keep-images) every configured image is pulled again.
                manage.configure(self.root, *old)
                del calls[:]
                manage.update(self.root, None, None)
                self.assertEqual(calls[:2], [("pull", old[0]), ("pull", old[1])])
                self.assertEqual(self.images(), old)
                # An explicit image wins over the release.
                manage.update(self.root, "example.invalid/api:chosen", None, release)
                self.assertEqual(self.images(), ["example.invalid/api:chosen", release[1]])
        self.assertTrue((self.root / "update-modern-ui.sh").is_symlink())

    def test_update_options_select_the_release_pair(self):
        seen = []
        release = ("example.invalid/api@sha256:" + "3" * 64, "example.invalid/ui@sha256:" + "4" * 64)

        def update(root, api_image, ui_image, pair=None):
            seen.append((api_image, ui_image, pair))

        def main(*options):
            with patch("sys.argv", ["manage.py", "update", "--mailcow-dir", str(self.root)] + list(options)):
                with patch("sys.stdout", new_callable=io.StringIO), patch("sys.stderr", new_callable=io.StringIO):
                    return manage.main()

        with patch.object(manage, "update", side_effect=update), patch.object(manage, "release_pair", return_value=release):
            self.assertEqual(main(), 0)
            self.assertEqual(main("--keep-images"), 0)
            self.assertEqual(main("--release-images"), 0)
            self.assertEqual(main("--ui-image", "example.invalid/ui:chosen"), 0)
            for refused in (["--keep-images", "--release-images"], ["--ui-path", "/"]):
                with self.assertRaises(SystemExit):
                    main(*refused)
        self.assertEqual(seen, [
            (None, None, release),
            (None, None, None),
            (release[0], release[1], release),
            (None, "example.invalid/ui:chosen", release),
        ])

    def test_commands_are_linked_into_the_mailcow_directory_and_removed_again(self):
        (self.root / ".git/info").mkdir(parents=True)
        exclude = self.root / ".git/info/exclude"
        exclude.write_text("# local excludes")
        self.assertTrue(manage.commands(self.root))
        self.assertFalse(manage.commands(self.root))
        for name, target in manage.COMMANDS.items():
            self.assertEqual(os.readlink(str(self.root / name)), str(manage.SOURCE / target))
        self.assertEqual(exclude.read_text(), "# local excludes\n/update-modern-ui.sh\n/switch-modern-ui.sh\n")
        # A link to another place is corrected; a file of the operator is never replaced.
        link = self.root / "update-modern-ui.sh"
        link.unlink()
        link.symlink_to("/somewhere/else")
        own = self.root / "switch-modern-ui.sh"
        own.unlink()
        own.write_text("operator's own script\n")
        with patch("sys.stderr", new_callable=io.StringIO) as errors:
            self.assertTrue(manage.commands(self.root))
        self.assertIn("left as it is", errors.getvalue())
        self.assertEqual(os.readlink(str(link)), str(manage.SOURCE / "update.sh"))
        self.assertEqual(own.read_text(), "operator's own script\n")
        self.assertTrue(manage.commands(self.root, remove=True))
        self.assertFalse(link.exists() or link.is_symlink())
        self.assertEqual(own.read_text(), "operator's own script\n")
        self.assertFalse(manage.commands(self.root, remove=True))

    def test_detach_removes_the_linked_commands(self):
        self.configure()
        manage.commands(self.root)
        original = manage.compose

        def stopped(root, *args):
            return "" if args[0] == "ps" else original(root, *args)

        with patch.object(manage, "compose", side_effect=stopped):
            self.assertTrue(manage.detach(self.root))
        for name in manage.COMMANDS:
            self.assertFalse((self.root / name).is_symlink())

    def test_ui_path_reports_the_saved_choice_only_while_routes_are_active(self):
        def reported():
            with patch("sys.argv", ["manage.py", "ui-path", "--mailcow-dir", str(self.root)]):
                with patch("sys.stdout", new_callable=io.StringIO) as output:
                    self.assertEqual(manage.main(), 0)
            return output.getvalue()

        self.assertEqual(reported(), "inactive\n")
        self.configure()
        self.assertEqual(reported(), "inactive\n")
        with patch.object(manage, "compose", return_value=self.root_manifest()):
            manage.routes(self.root)
            self.assertEqual(reported(), "/ng/\n")
            manage.routes(self.root, ui_path="/")
            self.assertEqual(reported(), "/\n")
            manage.routes(self.root, remove=True)
        self.assertEqual(reported(), "inactive\n")

    def test_rejects_image_injection(self):
        for value in ['image"\nprivileged: true', "image $(id)", ""]:
            with self.subTest(value=value), self.assertRaises(argparse.ArgumentTypeError):
                manage.image_reference(value)


if __name__ == "__main__":
    unittest.main()
