#!/usr/bin/env python3
"""Exercise root mode against the exact supported mailcow nginx templates in Docker.

Only disposable containers and temporary synthetic files are used. Requires Jinja2.
Optionally run a browser script against a real UI build with --ui-source/--ui-dist.
"""

import argparse
import importlib.util
import json
import os
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

from jinja2 import Environment, StrictUndefined

REPO = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("manage", REPO / "scripts/manage.py")
manage = importlib.util.module_from_spec(spec)
spec.loader.exec_module(manage)


def run(args, cwd=None, **kwargs):
    return subprocess.run(
        args, cwd=cwd, check=True, text=True, capture_output=True, **kwargs
    ).stdout


def exchange(origin, path, method="GET", host="mail.example.org", data=None, headers=None):
    """The status, the response headers and the body (decoded JSON when it is JSON)."""
    req = urllib.request.Request(
        origin + path,
        data=data,
        method=method,
        headers={"Host": host, "Content-Type": "application/x-www-form-urlencoded", **(headers or {})},
    )

    # Preserve Location and status instead of following SOGo/DAV redirects.
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *_args, **_kwargs):
            return None

    try:
        result = urllib.request.build_opener(NoRedirect).open(req, timeout=15)
    except urllib.error.HTTPError as error:
        result = error
    body = result.read().decode()
    try:
        body = json.loads(body)
    except ValueError:
        pass
    return result.status, result.headers, body


def request(origin, path, method="GET", host="mail.example.org", data=None, headers=None):
    status, response_headers, body = exchange(origin, path, method, host, data, headers)
    return status, response_headers.get("Location"), body


LINK_HEADERS = {
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
    "Strict-Transport-Security": "max-age=15768000;",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "X-Robots-Tag": "none",
}


def classic_link(origin, action, secret, method="GET", data=None, suffix=""):
    """mailcow's own handler got the link, as upstream's `location /qhandler` rewrites it."""
    status, _, payload = request(origin, "/qhandler/" + action + "/" + secret + suffix, method, data=data)
    assert status == 200 and payload["handler"] == "php", (action, method, payload)
    assert payload["script"] == "/web/qhandler.php" and payload["method"] == method, payload
    assert payload["query"] == "action=" + action + "&hash=" + secret, payload
    return payload


def check_quarantine_links(origin, secret, posted, stub=True):
    """Opening a notification link serves only the UI; the classic form post still works."""
    for action in ("release", "delete"):
        for suffix in ("", "/", "?lang=de", "/?lang=de"):
            path = "/qhandler/" + action + "/" + secret + suffix
            for method in ("GET", "HEAD"):
                status, headers, payload = exchange(
                    origin,
                    path,
                    method,
                    headers={"Referer": "http://mail.example.org" + path, "Cookie": "probe=1"},
                )
                assert status == 200, (method, path, status, payload)
                for name, value in LINK_HEADERS.items():
                    assert headers.get_all(name) == [value], (method, path, name, headers.get_all(name))
                if method == "GET" and not stub:
                    assert 'id="app"' in payload, (path, payload[:200])
                elif method == "GET":
                    # The fixed entry point: no secret, no query and no referrer go upstream.
                    assert payload == {
                        "handler": "ui",
                        "uri": "/ng/index.html",
                        "method": "GET",
                        "body": "",
                        "host": "mail.example.org",
                        "referer": None,
                    }, (path, payload)
        # The classic page's form posts to its own address (qhandler.twig).
        for suffix in ("", "/"):
            body = ("quick_" + action + "=" + posted).encode()
            payload = classic_link(origin, action, posted, "POST", body, suffix)
            assert payload["body"] == body.decode(), payload
        for method in ("PUT", "PATCH", "DELETE", "OPTIONS", "PROPFIND"):
            status, headers, payload = exchange(origin, "/qhandler/" + action + "/" + secret, method, data=b"x=1")
            assert status == 405, (method, status, payload)
            assert headers.get_all("Cache-Control") == ["no-store"], (method, headers.items())
    # Anything that is not exactly a link keeps mailcow's own routing.
    for path in [
        "/qhandler/release/test",
        "/qhandler/release/" + posted[:63],
        "/qhandler/release/" + posted + "0",
        "/qhandler/release/" + posted.upper(),
        "/qhandler/learn/" + posted,
        "/qhandler/release/" + posted + "/extra",
        "/qhandler.php?action=release&hash=" + posted,
    ]:
        status, _, payload = request(origin, path)
        assert status == 200 and payload["handler"] == "php", (path, status, payload)
        assert payload["script"] == "/web/qhandler.php", (path, payload)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", choices=["2026-09a", "2026-11", "2026-12a"], default="2026-12a")
    parser.add_argument("--ui-source", type=Path)
    parser.add_argument("--ui-dist", type=Path)
    parser.add_argument("--browser-script", type=Path)
    args = parser.parse_args()
    if args.ui_dist and not args.ui_source:
        parser.error("--ui-dist requires --ui-source")
    if args.ui_dist and not (args.ui_dist / "deployment.json").is_file():
        parser.error("Build the UI before starting the browser fixture: deployment.json is missing")
    with tempfile.TemporaryDirectory(prefix="modern-ui-nginx-") as temporary:
        root = Path(temporary)
        for name in [
            "data/conf/nginx",
            "data/web/inc",
            "data/web/lang",
            "data/conf/rspamd/custom",
            "data/assets/templates",
            "data/conf/dovecot",
            "includes",
            "cert",
            "internal",
        ]:
            (root / name).mkdir(parents=True, exist_ok=True)
        for name in ["global_sieve_before", "global_sieve_after"]:
            (root / "data/conf/dovecot" / name).touch()
        (root / "mailcow.conf").write_text("COMPOSE_PROJECT_NAME=" + root.name + "\n")
        (root / ".env").symlink_to("mailcow.conf")
        manage.private_directory(root)
        manage.write(root / "modern-ui/.managed-by", manage.OWNER)
        php_files = [
            "index.php",
            "reset-password.php",
            "quarantine.php",
            "sogo-auth.php",
            "mobileconfig.php",
            "qhandler.php",
            "autodiscover.php",
            "autodiscover-json.php",
            "autoconfig.php",
            "mta-sts.php",
            "json_api.php",
            "resource.php",
            "f2b-banlist.php",
            "oauth/authorize.php",
            "oauth/token.php",
            "admin/dashboard.php",
            "user.php",
        ]
        for name in php_files:
            target = root / "data/web" / name
            target.parent.mkdir(exist_ok=True, parents=True)
            target.touch()
        for name in ["index.php", "pipe.php", "mailcowauth.php"]:
            (root / "internal" / name).touch()
        for name in ["lang/lang.en-gb.json", ".well-known/acme-challenge/test", "operator.txt"]:
            target = root / "data/web" / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("fixture content\n")
        values = dict(
            MAILCOW_HOSTNAME="mail.example.org",
            HTTP_PORT=8080,
            HTTPS_PORT=8443,
            HTTP_REDIRECT=False,
            ENABLE_IPV6=False,
            NGINX_USE_PROXY_PROTOCOL=False,
            ADDITIONAL_SERVER_NAMES=[],
            TRUSTED_PROXIES=[],
            valid_cert_dirs=[],
            PHPFPMHOST="backend",
            RSPAMDHOST="backend",
            SOGOHOST="backend",
            SKIP_RSPAMD=False,
            SKIP_SOGO=False,
            NGINX_MAX_BODY_SIZE="128m",
        )
        engine = Environment(undefined=StrictUndefined)
        upstream = REPO / "tests/nginx/upstream" / args.upstream
        installed_templates = root / "data/conf/nginx/templates"
        installed_templates.mkdir()
        (installed_templates / "nginx.conf.j2").write_bytes((upstream / "nginx.conf.j2").read_bytes())
        for name, target in [
            ("nginx.conf.j2", root / "nginx.conf"),
            ("sites-default.conf.j2", root / "includes/sites-default.conf"),
        ]:
            target.write_text(engine.from_string((upstream / name).read_text()).render(**values))
        run(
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
                "/CN=mail.example.org",
                "-keyout",
                str(root / "cert/key.pem"),
                "-out",
                str(root / "cert/cert.pem"),
            ]
        )
        (root / "wget").write_text(
            "#!/usr/local/bin/python\nimport sys,urllib.request\nsys.stdout.buffer.write(urllib.request.urlopen(sys.argv[-1]).read())\n"
        )
        (root / "wget").chmod(0o755)
        services = {
            "backend": {
                "image": "python:3.12-slim-bookworm",
                "command": ["python", "/fixtures/stub.py", "backend"],
                "volumes": [str(REPO / "tests/nginx") + ":/fixtures:ro"],
                "networks": {"default": {"aliases": ["phpfpm", "restv2-mailcow"]}},
            },
            "ng-mailcow": {
                "image": "python:3.12-slim-bookworm",
                "command": ["python", "/fixtures/stub.py", "ui"],
                "volumes": [
                    str(REPO / "tests/nginx") + ":/fixtures:ro",
                    str(root / "wget") + ":/usr/local/bin/wget:ro",
                ],
            },
            "nginx-mailcow": {
                "image": "ghcr.io/mailcow/nginx:1.30.4-1",
                "entrypoint": ["nginx", "-g", "daemon off;"],
                "depends_on": ["backend", "ng-mailcow"],
                "ports": [
                    "127.0.0.1::8080",
                    "127.0.0.1::8081",
                    "127.0.0.1::9081",
                    "127.0.0.1::9082",
                ],
                "volumes": [
                    str(root / "nginx.conf") + ":/etc/nginx/nginx.conf:ro",
                    str(root / "includes") + ":/etc/nginx/includes:ro",
                    str(root / "data/conf/nginx") + ":/etc/nginx/conf.d:ro",
                    str(root / "cert") + ":/etc/ssl/mail:ro",
                    str(root / "data/web") + ":/web:ro",
                ]
                + [
                    str(root / "internal") + ":/" + name + ":ro"
                    for name in ["dynmaps", "meta_exporter", "mailcowauth"]
                ],
            },
        }
        if args.ui_dist:
            services["ng-mailcow"] = {
                "image": "nginx:1.28-alpine",
                "entrypoint": ["nginx", "-g", "daemon off;"],
                "volumes": [
                    str(args.ui_dist.resolve()) + ":/usr/share/nginx/html/ng:ro",
                    str(args.ui_source.resolve() / "docker/nginx/default.conf")
                    + ":/etc/nginx/conf.d/default.conf:ro",
                    str(args.ui_source.resolve() / "docker/nginx/security-headers.conf")
                    + ":/etc/nginx/security-headers.conf:ro",
                ],
            }
        (root / "docker-compose.yml").write_text(json.dumps({"services": services}))
        try:
            manage.compose(root, "up", "-d")
            origin = "http://" + manage.compose(root, "port", "nginx-mailcow", "8080").strip()
            for _ in range(50):
                try:
                    if request(origin, "/")[0] == 200:
                        break
                except OSError:
                    pass
                time.sleep(0.1)
            # Synthetic link secrets: `opened` is only ever opened (GET, HEAD) and must stay out of
            # every log; `posted` reaches mailcow's own handler, which logs it as it always did.
            opened, posted, classic = "a1" * 32, "c3" * 32, "d4" * 32
            if not args.ui_dist:
                # A UI image from before the confirmation page: mailcow keeps its own links.
                manage.compose(root, "exec", "-T", "ng-mailcow", "touch", "/tmp/ui-without-quarantine-links")
                manage.routes(root)
                time.sleep(0.3)
                assert "qhandler" not in (root / "data/conf/nginx/site.restv2.custom").read_text()
                for action in ("release", "delete"):
                    classic_link(origin, action, classic)
                    classic_link(origin, action, classic, "POST", b"quick_" + action.encode() + b"=" + classic.encode())
                manage.compose(root, "exec", "-T", "ng-mailcow", "rm", "/tmp/ui-without-quarantine-links")
            # Updating to an image that declares the page activates it on the next run.
            assert manage.routes(root)
            time.sleep(0.3)
            assert "qhandler" in (root / "data/conf/nginx/site.restv2.custom").read_text(), (
                "The UI does not declare quarantineNotificationLinks in deployment.json"
            )
            if args.upstream != "2026-09a":
                active_config = manage.compose(root, "exec", "-T", "nginx-mailcow", "nginx", "-T")
                assert "client_max_body_size 64m;" in active_config
                assert "client_max_body_size 128m;" in active_config
                assert "fastcgi_param REMOTE_ADDR $mailcow_client_ip;" in active_config
            _, _, addressed = request(origin, "/api/v2/health/ready", headers={"X-Real-IP": "192.0.2.66"})
            assert addressed["client_ip"] != "192.0.2.66", "External clients must not override their address"

            cases = [
                ("/?oauth", "GET", "mail.example.org", None),
                ("/?iam_sso=1", "GET", "mail.example.org", None),
                ("/?code=test&state=state", "GET", "mail.example.org", None),
                ("/", "POST", "mail.example.org", b"login_user=test&pass=synthetic"),
                ("/", "GET", "autodiscover.example.org", None),
                ("/", "GET", "autoconfig.example.org", None),
                ("/index.php?mobileconfig&app_password", "GET", "mail.example.org", None),
                ("/reset-password", "POST", "mail.example.org", b"token=test&password=synthetic"),
            ]
            cases += [
                (path, "GET", "mail.example.org", None)
                for path in [
                    "/api/v1/get/status/containers",
                    "/api/v2/health/ready",
                    "/SOGo/so/",
                    "/sogo-auth",
                    "/mobileconfig.php?only_email",
                    "/oauth/authorize?client_id=test",
                    "/oauth/token",
                    "/qhandler/release/test",
                    "/.well-known/acme-challenge/test",
                    "/.well-known/mta-sts.txt",
                    "/.well-known/caldav",
                    "/.well-known/carddav",
                    "/Autodiscover/Autodiscover.xml",
                    "/Autodiscover/Autodiscover.json",
                    "/mail/config-v1.1.xml",
                    "/lang/lang.en-gb.json",
                    "/rspamd/",
                    "/f2b-banlist.php",
                    "/reset-password.php?token=test",
                    "/quarantine.php",
                    "/admin/dashboard",
                    "/operator.txt",
                    "/unknown-page",
                ]
            ]
            cases += [
                ("/SOGo/dav/", "PROPFIND", "mail.example.org", b"<propfind/>"),
                ("/Microsoft-Server-ActiveSync", "OPTIONS", "mail.example.org", None),
            ]
            cases += [
                ("/qhandler/release/" + posted, "POST", "mail.example.org", b"quick_release=" + posted.encode()),
                ("/qhandler/delete/" + posted + "/", "POST", "mail.example.org", b"quick_delete=" + posted.encode()),
            ]
            baseline = [
                request(origin, path, method, host, data) for path, method, host, data in cases
            ]
            check_quarantine_links(origin, opened, posted, stub=not args.ui_dist)
            if not args.ui_dist:
                # A reload after the app took the secret out of the address reaches the app again.
                status, _, payload = request(origin, "/ng/quarantine/notification")
                assert status == 200 and payload["handler"] == "ui", payload
                assert payload["uri"] == "/ng/quarantine/notification", payload
            internal_origins = [
                "http://" + manage.compose(root, "port", "nginx-mailcow", str(port)).strip()
                for port in [8081, 9081, 9082]
            ]
            internal_before = [request(url, "/") for url in internal_origins]
            private_before = manage.compose(
                root, "exec", "-T", "nginx-mailcow", "wget", "-qO-", "http://127.0.0.1:65510/"
            )
            manage.routes(root, ui_path="/")
            time.sleep(0.4)
            for case, expected in zip(cases, baseline):
                path, method, host, data = case
                actual = request(origin, path, method, host, data)
                if actual != expected:
                    raise AssertionError(
                        f"Legacy routing changed for {method} {host}{path}: {expected!r} -> {actual!r}"
                    )
            assert [request(url, "/") for url in internal_origins] == internal_before
            assert (
                manage.compose(
                    root, "exec", "-T", "nginx-mailcow", "wget", "-qO-", "http://127.0.0.1:65510/"
                )
                == private_before
            )
            assert "__MAILCOW_UI_BASE_PATH__ = '/'" in request(origin, "/ng/app-config.js")[2]
            if not args.ui_dist:
                for path in [
                    "/",
                    "/sign-in",
                    "/domains",
                    "/mailboxes/alice%40example.org",
                    "/sso/return?code=test",
                    "/sync-sources/oauth/return?code=test",
                    # Where the app puts the address after taking a quarantine link's secret.
                    "/quarantine/notification",
                    "/ng/quarantine/notification",
                ]:
                    status, _, payload = request(origin, path)
                    assert status == 200 and payload["handler"] == "ui", (path, payload)
                    assert payload["uri"] == path, (path, payload)
            # The links work the same at the root URL.
            check_quarantine_links(origin, opened, posted, stub=not args.ui_dist)
            if args.browser_script:
                result = run(
                    ["node", str(args.browser_script.resolve())],
                    env={**os.environ, "ROOT_UI_ORIGIN": origin},
                    timeout=180,
                )
                print(result.strip())
            manage.compose(root, "stop", "ng-mailcow")
            credential = "private-routing-test-credential"
            for path in [
                "/sso/return?code=" + credential,
                "/ng/sync-sources/oauth/return?code=" + credential,
                "/sync-sources/oauth/return?code=" + credential,
                "/ng/reset-password?token=" + credential,
            ]:
                assert request(origin, path)[0] == 502
            # An opened link waits for the UI instead of falling back to the logging classic page.
            for path in ["/qhandler/release/" + opened, "/qhandler/delete/" + opened + "/"]:
                for method in ("GET", "HEAD"):
                    status, _, body = exchange(origin, path, method)
                    assert status == 502, (method, path, status)
                    assert method == "HEAD" or "temporarily unavailable" in body, body
            classic_link(origin, "release", posted, "POST", b"quick_release=" + posted.encode())
            logs = manage.compose(root, "logs", "nginx-mailcow")
            assert credential not in logs, (
                "An unavailable UI leaked a credential into outer nginx logs"
            )
            # The classic handler's requests prove that these logs record requests at all.
            assert posted in logs
            assert opened not in logs.lower(), "An opened quarantine link leaked its secret into nginx logs"
            assert request(origin, "/api/v1/get/status/containers")[2]["handler"] == "php"
            manage.routes(root, ui_path="/ng/")
            time.sleep(0.4)
            assert request(origin, "/")[2]["handler"] == "php"
            # Activated while the UI is stopped, its page is unknown: mailcow keeps its own links.
            assert "qhandler" not in (root / "data/conf/nginx/site.restv2.custom").read_text()
            classic_link(origin, "release", classic)
            print(
                f"Passed ({args.upstream}): {len(cases)} legacy requests, four internal listeners, quarantine links in both modes, root activation, outage log redaction and rollback."
            )
        except Exception as error:
            if isinstance(error, subprocess.CalledProcessError):
                print(error.stderr)
            print(manage.compose(root, "logs", "--tail", "35", "nginx-mailcow"))
            raise
        finally:
            manage.compose(root, "down", "--volumes", "--remove-orphans")


if __name__ == "__main__":
    main()
