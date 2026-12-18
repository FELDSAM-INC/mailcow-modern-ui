"""The host commands install.sh, update.sh and switch.sh, run for real against a local Git
repository that stands in for GitHub and a manage.py that only records how it was called."""

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1]
SCRIPTS = ("install.sh", "update.sh", "switch.sh")
STUB = '''import json, os, sys
from pathlib import Path
version = (Path(__file__).resolve().parents[1] / "VERSION").read_text().strip()
with open(os.environ["STUB_LOG"], "a") as log:
    log.write(json.dumps({"version": version, "args": sys.argv[1:]}) + "\\n")
if sys.argv[1] == "ui-path":
    print(os.environ.get("STUB_UI_PATH", "/ng/"))
'''


def release_of_installer():
    return re.search(r"^RELEASE=(v\S+)$", (SOURCE / "install.sh").read_text(), re.M).group(1)


class HostCommandTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="modern-ui-scripts-")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.log = self.base / "calls.log"
        self.mailcow = self.base / "mailcow"
        self.mailcow.mkdir()
        (self.mailcow / "mailcow.conf").write_text("MAILCOW_HOSTNAME=mail.example.org\n")
        (self.mailcow / "docker-compose.yml").write_text("services: {}\n")
        self.bin = self.base / "bin"
        self.bin.mkdir()
        # install.sh asks Docker for the running mailcow's directory.
        docker = self.bin / "docker"
        docker.write_text('#!/bin/sh\nif [ "$1" = ps ]; then printf \'%s\\n\' "${STUB_DOCKER_DIR:-}"; fi\n')
        docker.chmod(0o755)
        self.environment = {
            "PATH": str(self.bin) + os.pathsep + os.environ["PATH"],
            "HOME": str(self.base),
            "STUB_LOG": str(self.log),
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.org",
            "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "test@example.org",
        }
        self.origin = self.base / "origin"
        self.origin.mkdir()
        self.git(self.origin, "init", "--quiet")
        (self.origin / "scripts").mkdir()
        (self.origin / "scripts/manage.py").write_text(STUB)
        (self.origin / ".gitignore").write_text("/.mailcow-dir\n")
        for name in SCRIPTS:
            shutil.copy2(str(SOURCE / name), str(self.origin / name))

    def git(self, directory, *args):
        return subprocess.run(
            ("git",) + args, cwd=str(directory), env=self.environment, check=True,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True,
        ).stdout.strip()

    def release(self, tag=None):
        """A commit of the stand-in repository, tagged as a release unless tag is None."""
        (self.origin / "VERSION").write_text((tag or "untagged") + "\n")
        self.git(self.origin, "add", "--all")
        self.git(self.origin, "commit", "--quiet", "--message", tag or "work in progress")
        if tag:
            self.git(self.origin, "tag", "--annotate", "--message", tag, tag)

    def tools(self, tag, shallow=True):
        directory = self.base / "tools"
        depth = ("--depth", "1") if shallow else ()
        self.git(self.base, "clone", "--quiet", "--branch", tag, *depth, self.origin.as_uri(), str(directory))
        return directory

    def run_script(self, script, *args, cwd=None, **environment):
        env = dict(self.environment)
        env.update(environment)
        return subprocess.run(
            (str(script),) + args, cwd=str(cwd or self.base), env=env, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True,
        )

    def run_on_terminal(self, script, answers, *args, **environment):
        """Runs a command with a terminal as its input and types the answers into it."""
        import pty

        env = dict(self.environment)
        env.update(environment)
        master, slave = pty.openpty()
        try:
            process = subprocess.Popen(
                (str(script),) + args, cwd=str(self.base), env=env, stdin=slave,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True,
            )
            os.write(master, answers.encode())
            try:
                output, errors = process.communicate(timeout=60)
            except subprocess.TimeoutExpired:
                process.kill()
                raise
        finally:
            os.close(slave)
            os.close(master)
        return process.returncode, output, errors

    def calls(self):
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def update(self, tools, *args, **kwargs):
        return self.run_script(tools / "update.sh", "--mailcow-dir", str(self.mailcow), *args, **kwargs)

    def test_update_moves_the_tools_to_the_newest_release_and_updates_with_them(self):
        for tag in ("v0.9.0", "v1.0.0", "v1.0.10", "v1.0.9", "v1.1.0-preview.1"):
            self.release(tag)
        tools = self.tools("v1.0.0")
        result = self.update(tools)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Moving the Modern UI tools to v1.0.10", result.stderr)
        self.assertEqual(self.git(tools, "describe", "--tags", "--exact-match"), "v1.0.10")
        self.assertEqual(self.calls(), [{"version": "v1.0.10", "args": ["update", "--mailcow-dir", str(self.mailcow)]}])
        # Current tools are left alone and options reach the updater.
        result = self.update(tools, "--keep-images")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("Moving", result.stderr)
        self.assertEqual(self.calls()[1]["args"], ["update", "--mailcow-dir", str(self.mailcow), "--keep-images"])

    def test_update_moves_a_full_clone_and_a_preview_to_the_release_of_its_version(self):
        for tag in ("v1.1.0-preview.1", "v1.1.0"):
            self.release(tag)
        tools = self.tools("v1.1.0-preview.1", shallow=False)
        self.assertEqual(self.update(tools).returncode, 0)
        self.assertEqual(self.calls()[0]["version"], "v1.1.0")
        self.assertFalse((tools / ".git/shallow").exists())

    def test_update_keeps_tools_that_are_ahead_of_the_newest_release(self):
        for tag in ("v1.0.0", "v1.1.0", "v1.2.0-preview.1"):
            self.release(tag)
        tools = self.tools("v1.2.0-preview.1")
        result = self.update(tools)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls()[0]["version"], "v1.2.0-preview.1")

    def test_update_can_keep_the_tools_at_their_version(self):
        for tag in ("v1.0.0", "v1.0.1"):
            self.release(tag)
        tools = self.tools("v1.0.0")
        result = self.update(tools, "--no-self-update", "--release-images")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls(), [{"version": "v1.0.0", "args": ["update", "--mailcow-dir", str(self.mailcow), "--release-images"]}])

    def test_update_leaves_tools_that_are_not_at_a_release_or_not_a_checkout(self):
        self.release("v1.0.0")
        self.release()
        self.release("v1.0.1")
        tools = self.tools("v1.0.1", shallow=False)
        self.git(tools, "checkout", "--quiet", "v1.0.1~1")
        result = self.update(tools)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("not at a release tag", result.stderr)
        self.assertEqual(self.calls()[0]["version"], "untagged")
        # A copy without Git history, as Ansible installs it.
        shutil.rmtree(str(tools / ".git"))
        result = self.update(tools)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("not a Git checkout", result.stderr)
        self.assertEqual(len(self.calls()), 2)

    def test_update_stops_when_it_cannot_look_for_a_release_or_move_the_tools(self):
        for tag in ("v1.0.0", "v1.0.1"):
            self.release(tag)
        tools = self.tools("v1.0.0")
        # Local changes to a file of the next release block the move.
        (tools / "VERSION").write_text("changed by hand\n")
        result = self.update(tools)
        self.assertEqual(result.returncode, 1)
        self.assertIn("Undo local changes", result.stderr)
        self.git(tools, "checkout", "--quiet", "--", "VERSION")
        self.git(tools, "remote", "set-url", "origin", (self.base / "missing").as_uri())
        result = self.update(tools)
        self.assertEqual(result.returncode, 1)
        self.assertIn("--no-self-update", result.stderr)
        self.assertEqual(self.calls(), [])

    def test_the_mailcow_directory_is_found_without_an_option(self):
        self.release("v1.0.0")
        tools = self.tools("v1.0.0")
        other = self.base / "other-mailcow"
        other.mkdir()
        (other / "mailcow.conf").touch()
        elsewhere = self.base / "elsewhere"
        elsewhere.mkdir()
        link = self.mailcow / "update-modern-ui.sh"
        link.symlink_to(tools / "update.sh")

        def directory(script, cwd, **environment):
            self.log.write_text("")
            result = self.run_script(script, "--no-self-update", cwd=cwd, **environment)
            self.assertEqual(result.returncode, 0, result.stderr)
            return self.calls()[0]["args"][2]

        # Without any hint the command stops and says what to do.
        result = self.run_script(tools / "update.sh", "--no-self-update", cwd=elsewhere)
        self.assertEqual(result.returncode, 1)
        self.assertIn("--mailcow-dir", result.stderr)
        self.assertEqual(self.calls(), [])
        (tools / ".mailcow-dir").write_text(str(other) + "\n")
        self.assertEqual(directory(tools / "update.sh", elsewhere), str(other))
        self.assertEqual(directory(tools / "update.sh", self.mailcow), str(self.mailcow))
        self.assertEqual(directory(link, elsewhere), str(self.mailcow))
        self.assertEqual(directory("./update-modern-ui.sh", self.mailcow), str(self.mailcow))
        self.assertEqual(directory(link, elsewhere, MAILCOW_DIR=str(other)), str(other))
        result = self.run_script(tools / "update.sh", "--no-self-update", "--mailcow-dir", str(self.base / "missing"))
        self.assertEqual(result.returncode, 1)
        self.assertIn("does not exist", result.stderr)

    def test_update_refreshes_the_dockerapi_certificate_without_moving_the_tools(self):
        for tag in ("v1.0.0", "v1.0.1"):
            self.release(tag)
        tools = self.tools("v1.0.0")
        result = self.run_script(tools / "update.sh", "--refresh-dockerapi-ca", cwd=self.mailcow)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls(), [{"version": "v1.0.0", "args": ["refresh-dockerapi-ca", "--mailcow-dir", str(self.mailcow)]}])

    def test_switch_changes_the_path_only_when_it_differs(self):
        self.release("v1.0.0")
        tools = self.tools("v1.0.0")
        link = self.mailcow / "switch-modern-ui.sh"
        link.symlink_to(tools / "switch.sh")
        result = self.run_script(link, "/")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("now opens at /.", result.stdout)
        self.assertEqual([call["args"] for call in self.calls()], [
            ["ui-path", "--mailcow-dir", str(self.mailcow)],
            ["activate", "--mailcow-dir", str(self.mailcow), "--ui-path", "/"],
        ])
        self.log.write_text("")
        result = self.run_script(link, "/", STUB_UI_PATH="/")
        self.assertIn("already opens at /", result.stdout)
        self.assertEqual(len(self.calls()), 1)
        result = self.run_script(link, "/ng", STUB_UI_PATH="/")
        self.assertEqual(self.calls()[-1]["args"][-1], "/ng/")
        self.assertIn("now opens at /ng/", result.stdout)

    def test_switch_asks_only_on_a_terminal_and_refuses_an_inactive_installation(self):
        self.release("v1.0.0")
        tools = self.tools("v1.0.0")
        result = self.run_script(tools / "switch.sh", "--mailcow-dir", str(self.mailcow))
        self.assertEqual(result.returncode, 1)
        self.assertIn("opens at /ng/ now", result.stdout)
        self.assertIn("switch.sh /", result.stderr)
        result = self.run_script(tools / "switch.sh", "--mailcow-dir", str(self.mailcow), "/", STUB_UI_PATH="inactive")
        self.assertEqual(result.returncode, 1)
        self.assertIn("not installed", result.stderr)
        result = self.run_script(tools / "switch.sh", "--mailcow-dir", str(self.mailcow), "/elsewhere/")
        self.assertEqual(result.returncode, 2)
        self.assertEqual([call["args"][0] for call in self.calls()], ["ui-path", "ui-path"])

    def test_switch_asks_on_a_terminal_before_changing_the_path(self):
        self.release("v1.0.0")
        tools = self.tools("v1.0.0")
        status, output, errors = self.run_on_terminal(tools / "switch.sh", "\n", "--mailcow-dir", str(self.mailcow))
        self.assertEqual(status, 0, errors)
        self.assertIn("Change it to /? [y/N]", output)
        self.assertIn("Nothing was changed.", output)
        self.assertEqual(len(self.calls()), 1)
        status, output, errors = self.run_on_terminal(
            tools / "switch.sh", "y\n", "--mailcow-dir", str(self.mailcow), STUB_UI_PATH="/")
        self.assertEqual(status, 0, errors)
        self.assertIn("Change it to /ng/? [y/N]", output)
        self.assertEqual(self.calls()[-1]["args"], ["activate", "--mailcow-dir", str(self.mailcow), "--ui-path", "/ng/"])

    def test_install_asks_its_two_questions_on_a_terminal(self):
        release = release_of_installer()
        self.release(release)
        shutil.copy2(str(SOURCE / "install.sh"), str(self.base / "install-modern-ui.sh"))
        tools = self.base / "tools"
        # Enter accepts the detected directory; then a wrong answer, then the second choice.
        status, output, errors = self.run_on_terminal(
            self.base / "install-modern-ui.sh", "\n3\n2\n", "--tools-dir", str(tools),
            MODERN_UI_REPOSITORY=self.origin.as_uri(), STUB_DOCKER_DIR=str(self.mailcow))
        self.assertEqual(status, 0, errors)
        self.assertIn("Where is mailcow installed? [" + str(self.mailcow) + "]", errors)
        self.assertIn("1) https://mail.example.org/ng/", errors)
        self.assertIn("Answer 1 or 2.", errors)
        self.assertEqual(self.calls(), [
            {"version": release, "args": ["install", "--mailcow-dir", str(self.mailcow), "--ui-path", "/"]},
        ])
        # A typed directory that is not mailcow is asked for again.
        self.log.write_text("")
        status, output, errors = self.run_on_terminal(
            self.base / "install-modern-ui.sh", "/nowhere\n" + str(self.mailcow) + "\n\n", "--tools-dir", str(tools),
            MODERN_UI_REPOSITORY=self.origin.as_uri())
        self.assertEqual(status, 0, errors)
        self.assertIn("No mailcow.conf and docker-compose.yml in '/nowhere'", errors)
        self.assertEqual(self.calls()[0]["args"], ["install", "--mailcow-dir", str(self.mailcow), "--ui-path", "/ng/"])

    def install(self, *args, **environment):
        environment.setdefault("MODERN_UI_REPOSITORY", self.origin.as_uri())
        return self.run_script(self.base / "install-modern-ui.sh", *args, **environment)

    def test_install_downloads_its_release_and_installs_without_questions(self):
        release = release_of_installer()
        for tag in ("v0.9.0", release, "v99.0.0"):
            self.release(tag)
        shutil.copy2(str(SOURCE / "install.sh"), str(self.base / "install-modern-ui.sh"))
        tools = self.base / "opt/tools"
        tools.parent.mkdir()
        result = self.install("--mailcow-dir", str(self.mailcow), "--ui-path", "/", "--tools-dir", str(tools), "--yes")
        self.assertEqual(result.returncode, 0, result.stderr)
        # A release is a tag: Git's warning about it and its advice about a detached HEAD do
        # not belong in the output.
        self.assertEqual(result.stderr, "Downloading the tools to {}\nInstalling mailcow Modern UI {} in {}\n".format(
            tools, release, self.mailcow))
        self.assertEqual(self.git(tools, "describe", "--tags", "--exact-match"), release)
        self.assertEqual((tools / ".mailcow-dir").read_text(), str(self.mailcow) + "\n")
        self.assertEqual(self.git(tools, "status", "--porcelain"), "")
        self.assertEqual(self.calls(), [
            {"version": release, "args": ["install", "--mailcow-dir", str(self.mailcow), "--ui-path", "/"]},
        ])
        self.assertIn("Open https://mail.example.org/ and sign in", result.stdout)
        self.assertIn("./update-modern-ui.sh", result.stdout)
        # Run again from another release's checkout: the tools return to this release.
        self.git(tools, "fetch", "--quiet", "--depth", "1", "origin", "tag", "v0.9.0")
        self.git(tools, "checkout", "--quiet", "v0.9.0")
        result = self.install("--ui-path", "/ng/", "--tools-dir", str(tools), "--yes", STUB_DOCKER_DIR=str(self.mailcow))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls()[1], {
            "version": release, "args": ["install", "--mailcow-dir", str(self.mailcow), "--ui-path", "/ng/"],
        })
        self.assertIn("https://mail.example.org/ng/", result.stdout)

    def test_install_run_from_the_tools_directory_uses_those_tools(self):
        self.release("v1.0.0")
        tools = self.tools("v1.0.0")
        result = self.run_script(
            tools / "install.sh", "--mailcow-dir", str(self.mailcow), "--tools-dir", str(tools), "--yes",
            MODERN_UI_REPOSITORY=(self.base / "missing").as_uri(),
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls(), [
            {"version": "v1.0.0", "args": ["install", "--mailcow-dir", str(self.mailcow), "--ui-path", "/ng/"]},
        ])

    def test_install_refuses_what_it_cannot_do_safely(self):
        self.release(release_of_installer())
        shutil.copy2(str(SOURCE / "install.sh"), str(self.base / "install-modern-ui.sh"))
        tools = self.base / "tools"
        cases = [
            # No terminal and no answers.
            (("--tools-dir", str(tools)), {}, 1, "from a terminal"),
            (("--mailcow-dir", str(self.base), "--yes", "--tools-dir", str(tools)), {}, 1, "No mailcow.conf"),
            (("--yes", "--tools-dir", str(tools)), {}, 1, "--mailcow-dir PATH"),
            (("--mailcow-dir", str(self.mailcow), "--ui-path", "/admin/", "--yes"), {}, 1, "/ or /ng/"),
            (("--mailcow-dir", str(self.mailcow), "--tools-dir", "relative", "--yes"), {}, 1, "absolute path"),
            (("--tools-dir",), {}, 2, "Supply a value"),
            (("--unknown",), {}, 2, "Unknown argument"),
            (("--mailcow-dir", str(self.mailcow), "--yes", "--tools-dir", str(tools)),
             {"MODERN_UI_REPOSITORY": (self.base / "missing").as_uri()}, 1, "Could not download"),
        ]
        for args, environment, status, message in cases:
            with self.subTest(args=args):
                result = self.install(*args, **environment)
                self.assertEqual(result.returncode, status, result.stderr)
                self.assertIn(message, result.stderr)
        # A failed download still shows what Git said.
        self.assertIn("fatal:", result.stderr)
        # A directory with other content is never overwritten.
        tools.mkdir(exist_ok=True)
        (tools / "notes.txt").write_text("the operator's own files\n")
        result = self.install("--mailcow-dir", str(self.mailcow), "--yes", "--tools-dir", str(tools))
        self.assertEqual(result.returncode, 1)
        self.assertIn("not a Git checkout", result.stderr)
        self.assertEqual(self.calls(), [])


DOCKER = """#!/usr/bin/env python3
# A Docker that configures for real and starts nothing: it records what it was asked to do.
import json, os, subprocess, sys
args = sys.argv[1:]
with open(os.environ["STUB_DOCKER_LOG"], "a") as log:
    log.write(json.dumps(args) + "\\n")
if args[0] == "ps":
    print(os.environ["STUB_DOCKER_DIR"])
elif "config" in args or "version" in args:
    sys.exit(subprocess.call([REAL_DOCKER] + args))
elif "wget" in args:
    print(MANIFEST)
elif not any(word in args for word in ("pull", "up", "exec", "restart")):
    sys.exit("Unexpected Docker operation: " + " ".join(args))
"""


@unittest.skipUnless(shutil.which("docker"), "needs Docker Compose to compile the configuration")
class EndToEndTests(unittest.TestCase):
    """The three commands with the real helper on a mailcow fixture, from download to update."""

    def test_install_switch_and_update(self):
        import importlib.util

        spec = importlib.util.spec_from_file_location("fixtures", str(SOURCE / "tests/test_manage.py"))
        fixtures = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(fixtures)
        mailcow = fixtures.InstallationTests()
        mailcow.setUp()
        self.addCleanup(mailcow.doCleanups)
        root = mailcow.root.resolve()
        temp = tempfile.TemporaryDirectory(prefix="modern-ui-e2e-")
        self.addCleanup(temp.cleanup)
        base = Path(temp.name).resolve()
        (base / "bin").mkdir()
        docker = base / "bin/docker"
        docker.write_text(DOCKER.replace("REAL_DOCKER", repr(shutil.which("docker"))).replace(
            "MANIFEST", repr((SOURCE / "tests/nginx/deployment.json").read_text())))
        docker.chmod(0o755)
        environment = {
            "PATH": str(base / "bin") + os.pathsep + os.environ["PATH"], "HOME": str(base),
            "COMPOSE_FILE": "", "STUB_DOCKER_LOG": str(base / "docker.jsonl"), "STUB_DOCKER_DIR": str(root),
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.org",
            "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "test@example.org",
        }

        def run(*command, cwd=base):
            result = subprocess.run(
                [str(part) for part in command], cwd=str(cwd), env=environment, stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            return result.stdout

        def images():
            services = fixtures.manage.compose_model(root)["services"]
            return [services[name]["image"] for name in fixtures.manage.SERVICES]

        # This repository as two releases: the installer's own, and a later one with other images.
        origin = base / "origin"
        (origin / "scripts").mkdir(parents=True)
        for name in SCRIPTS + ("scripts/manage.py",):
            shutil.copy2(str(SOURCE / name), str(origin / name))
        shutil.copytree(str(SOURCE / "deploy"), str(origin / "deploy"))
        (origin / ".gitignore").write_text("/.mailcow-dir\n__pycache__/\n")
        first = json.loads((origin / "deploy/release.json").read_text())
        run("git", "init", "--quiet", cwd=origin)
        run("git", "add", "--all", cwd=origin)
        run("git", "commit", "--quiet", "--message", "release", cwd=origin)
        run("git", "tag", "--annotate", "--message", "release", release_of_installer(), cwd=origin)
        later = json.loads(json.dumps(first))
        later["version"] = "99.0.0"
        later["images"]["api"]["image"] = "ghcr.io/feldsam-inc/mailcow-rest-v2@sha256:" + "9" * 64
        later["images"]["ui"]["image"] = "ghcr.io/feldsam-inc/mailcowui-ng@sha256:" + "8" * 64
        environment["MODERN_UI_REPOSITORY"] = origin.as_uri()

        shutil.copy2(str(SOURCE / "install.sh"), str(base / "install-modern-ui.sh"))
        tools = base / "opt/mailcow-modern-ui"
        tools.parent.mkdir()
        output = run(base / "install-modern-ui.sh", "--tools-dir", tools, "--ui-path", "/", "--yes")
        self.assertIn("Open https://mail.example.org/ and sign in", output)
        self.assertEqual(images(), [first["images"]["api"]["image"], first["images"]["ui"]["image"]])
        self.assertEqual((root / "modern-ui/ui-path").read_text(), "/\n")
        self.assertTrue((root / "data/conf/nginx/site.restv2.custom").is_file())
        self.assertEqual(os.readlink(str(root / "update-modern-ui.sh")), str(tools / "update.sh"))
        self.assertEqual(os.readlink(str(root / "switch-modern-ui.sh")), str(tools / "switch.sh"))
        key = (root / "modern-ui/secrets.env").read_bytes()

        self.assertIn("now opens at /ng/", run(root / "switch-modern-ui.sh", "/ng/"))
        self.assertEqual((root / "modern-ui/ui-path").read_text(), "/ng/\n")
        self.assertFalse((root / "data/conf/nginx/site.modern-ui-root.custom").exists())

        # No newer release: the update keeps tools and images. Then one appears.
        run("./update-modern-ui.sh", cwd=root)
        self.assertEqual(images(), [first["images"]["api"]["image"], first["images"]["ui"]["image"]])
        (origin / "deploy/release.json").write_text(json.dumps(later, indent=2) + "\n")
        run("git", "commit", "--quiet", "--all", "--message", "later release", cwd=origin)
        run("git", "tag", "--annotate", "--message", "later release", "v99.0.0", cwd=origin)
        run(root / "update-modern-ui.sh")
        self.assertEqual(run("git", "describe", "--tags", "--exact-match", cwd=tools).strip(), "v99.0.0")
        self.assertEqual(images(), [later["images"]["api"]["image"], later["images"]["ui"]["image"]])
        self.assertEqual((root / "modern-ui/secrets.env").read_bytes(), key)
        self.assertEqual((root / "modern-ui/ui-path").read_text(), "/ng/\n")
        pulls = [json.loads(line)[1] for line in (base / "docker.jsonl").read_text().splitlines() if line.startswith('["pull"')]
        self.assertEqual(pulls[-2:], [later["images"]["api"]["image"], later["images"]["ui"]["image"]])


class ConsistencyTests(unittest.TestCase):
    def test_the_installer_installs_the_release_it_is_published_with(self):
        version = json.loads((SOURCE / "deploy/release.json").read_text())["version"]
        self.assertEqual(release_of_installer(), "v" + version)

    def test_the_documented_checksum_and_address_are_those_of_the_installer(self):
        digest = hashlib.sha256((SOURCE / "install.sh").read_bytes()).hexdigest()
        address = "https://github.com/FELDSAM-INC/mailcow-modern-ui/releases/download/{}/install.sh".format(release_of_installer())
        documents = [SOURCE / "README.md", SOURCE / "docs/installation.md", SOURCE / "docs/index.html"]
        documents.append(SOURCE / "docs/releases" / (release_of_installer()[1:] + ".md"))
        for document in documents:
            text = document.read_text()
            with self.subTest(document=document.name):
                self.assertIn(address, text)
                self.assertEqual(set(re.findall(r"\b[0-9a-f]{64}\b(?=  install-modern-ui\.sh)", text)), {digest})

    def test_the_project_site_names_the_current_release_and_lists_the_earlier_ones(self):
        site = (SOURCE / "docs/index.html").read_text()
        version = json.loads((SOURCE / "deploy/release.json").read_text())["version"]
        releases = "https://github.com/FELDSAM-INC/mailcow-modern-ui/releases/tag/v"
        self.assertIn("Version " + version, site)
        self.assertIn('<h2 id="latest-title">' + version + "</h2>", site)
        self.assertIn(releases + version + '">Release notes</a>', site)
        # Every stable release has its entry; a new release moves the previous one into the list.
        for notes in (SOURCE / "docs/releases").glob("[1-9]*.md"):
            with self.subTest(release=notes.stem):
                self.assertIn(releases + notes.stem + '"', site)
        # The page no longer offers a copy of itself for download.
        self.assertNotIn("download=", site)

    def test_the_project_site_runs_only_scripts_from_this_repository(self):
        # The page shows a command that people run as root: no inline code and nothing loaded
        # from another site, which somebody else could change.
        site = (SOURCE / "docs/index.html").read_text()
        scripts = re.findall(r"<script\b([^>]*)>(.*?)</script>", site, re.S)
        self.assertEqual(site.count("<script"), len(scripts))
        names = []
        for attributes, body in scripts:
            self.assertEqual(body.strip(), "")
            names.append(re.search(r'\bsrc="([^"]*)"', attributes).group(1))
        self.assertEqual(names, ["showcase.js", "events.js", "umami-tracker.js"])
        self.assertNotRegex(site, r'<link\b[^>]*rel="stylesheet"[^>]*href="(?:[a-z]+:)?//')
        # The tracker adds no script of its own to the page.
        self.assertNotRegex((SOURCE / "docs/umami-tracker.js").read_text(), r"createElement|\bimport\b")

    def test_the_visit_counter_is_the_recorded_tracker_and_counts_only_the_published_site(self):
        # https://cloud.umami.is/script.js as served on 16 December 2026, unchanged.
        recorded = "417a0b92f86899cb94acadcfabc431f1dbff2cb8d2b131f029580e3fd26713dd"
        self.assertEqual(hashlib.sha256((SOURCE / "docs/umami-tracker.js").read_bytes()).hexdigest(), recorded)
        site = (SOURCE / "docs/index.html").read_text()
        tracker = re.search(r'<script src="umami-tracker\.js"([^>]*)>', site).group(1)
        host = re.search(r'<link rel="canonical" href="https://([^/"]+)/', site).group(1)
        self.assertIn(' data-domains="{}"'.format(host), tracker)
        self.assertRegex(tracker, r' data-website-id="[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}"')
        # A classic script: the tracker reads its settings from the element that loaded it.
        self.assertIn(" defer", tracker)
        self.assertNotIn("module", tracker)
        self.assertIn('<a href="https://umami.is/docs/faq">Visits counted without cookies', site)

    def test_each_copy_button_sends_its_documented_event(self):
        site = (SOURCE / "docs/index.html").read_text()
        buttons = re.findall(r"<code>([^<]*)</code></pre><button\b([^>]*\bdata-copy\b[^>]*)>", site)
        self.assertEqual(len(buttons), site.count("data-copy"))
        events = {}
        for command, attributes in buttons:
            names = re.findall(r'\bdata-umami-event="([^"]*)"', attributes)
            self.assertEqual(len(names), 1, command)
            events[command.split()[0]] = names[0]
        expected = {
            "curl": "Copy install command",
            "./install-modern-ui.sh": "Copy installer run command",
            "./update-modern-ui.sh": "Copy update command",
        }
        self.assertEqual(events, expected)
        guide = (SOURCE / "docs/showcase.md").read_text()
        for event in expected.values():
            self.assertIn("`{}`".format(event), guide)

    def test_everything_else_a_visitor_selects_is_named_as_documented(self):
        script = (SOURCE / "docs/events.js").read_text()
        guide = (SOURCE / "docs/showcase.md").read_text()
        named = set(re.findall(r"name\([^,]+, '([^']+)'", script))
        self.assertEqual(named, {"Section link", "Outbound link", "Screenshot", "Theme", "Docs menu", "Screenshot viewer"})
        for event in named:
            self.assertIn("| `{}` |".format(event), guide)
        # Every kind of control on the page has a rule, and the script itself sends nothing.
        site = (SOURCE / "docs/index.html").read_text()
        for selector, markup in (("a[href]", "<a "), (".screenshot", 'class="screenshot'), ("[data-set-theme]", "data-set-theme="),
                                 (".docs-menu summary", "<summary>"), ("#close-viewer", 'id="close-viewer"'),
                                 (".viewer-image-wrap", 'class="viewer-image-wrap"')):
            self.assertIn("'{}'".format(selector), script)
            self.assertIn(markup, site)
        buttons = len(re.findall(r"<button\b", site))
        counted = (site.count("data-copy") + len(re.findall(r'<button class="screenshot[ "]', site)) + site.count("data-set-theme=")
                   + site.count('id="close-viewer"'))
        self.assertEqual(buttons, counted)
        self.assertNotRegex(script, r"fetch|XMLHttpRequest|sendBeacon|umami\.track")

    def test_the_readme_names_the_current_release(self):
        version = json.loads((SOURCE / "deploy/release.json").read_text())["version"]
        link = "[v{0}](https://github.com/FELDSAM-INC/mailcow-modern-ui/releases/tag/v{0})".format(version)
        self.assertIn("**Latest stable release:** " + link, (SOURCE / "README.md").read_text())

    def test_update_and_switch_find_their_directories_the_same_way(self):
        def shared(name):
            text = (SOURCE / name).read_text()
            return text[text.index("# BEGIN shared by"):text.index("# END shared by")]

        self.assertEqual(shared("update.sh"), shared("switch.sh"))

    def test_the_host_commands_are_executable(self):
        for name in SCRIPTS:
            self.assertTrue(os.access(str(SOURCE / name), os.X_OK), name)


if __name__ == "__main__":
    unittest.main()
