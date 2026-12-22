"""Offline Compose checks; needs Docker Compose v2, but no Docker daemon."""
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
PANEL_IMAGE = "ghcr.io/pelican/panel@sha256:" + "1" * 64
WINGS_IMAGE = "ghcr.io/pelican/wings@sha256:" + "2" * 64
SETTINGS = (
    f"PANEL_IMAGE={PANEL_IMAGE}\nWINGS_IMAGE={WINGS_IMAGE}\n"
    "BIND_IP=127.0.0.1\nAPP_URL=http://127.0.0.1:8090\n"
)


class ComposeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        command = os.environ.get("COMPOSE_BIN")
        if command:
            cls.compose = shlex.split(command)
        elif shutil.which("docker"):
            cls.compose = ["docker", "compose"]
        elif shutil.which("docker-compose"):
            cls.compose = ["docker-compose"]
        else:
            raise unittest.SkipTest("Docker Compose v2 is not installed")

    def config(self, settings=SETTINGS):
        # Never load a developer's .env or inherited Compose overrides/secrets.
        env = {
            key: value for key, value in os.environ.items()
            if not key.startswith("COMPOSE_") and key not in {
                "PANEL_IMAGE", "WINGS_IMAGE", "BIND_IP", "APP_URL", "ADMIN_PASSWORD"
            }
        }
        with tempfile.TemporaryDirectory(dir=ROOT.parent) as directory:
            fixture = Path(directory) / ".env"
            fixture.write_text(settings)
            return subprocess.run(
                self.compose + ["--project-directory", str(ROOT), "--env-file",
                                str(fixture), "-f", str(ROOT / "compose.yml"),
                                "config", "--format", "json"],
                env=env, capture_output=True, text=True, timeout=30,
            )

    def model(self, settings=SETTINGS):
        result = self.config(settings)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_config_parses(self):
        self.assertEqual(set(self.model()["services"]), {"panel", "wings"})

    def test_each_image_is_required(self):
        for key in ("PANEL_IMAGE", "WINGS_IMAGE"):
            with self.subTest(key=key):
                settings = "\n".join(
                    line for line in SETTINGS.splitlines() if not line.startswith(key + "=")
                )
                result = self.config(settings)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(key, result.stderr)

    def test_images_use_explicit_references(self):
        services = self.model()["services"]
        self.assertEqual(services["panel"]["image"], PANEL_IMAGE)
        self.assertEqual(services["wings"]["image"], WINGS_IMAGE)

    def test_bind_address_and_panel_url_are_configurable(self):
        services = self.model()["services"]
        for service in services.values():
            for port in service["ports"]:
                self.assertEqual(port["host_ip"], "127.0.0.1")
        self.assertEqual(services["panel"]["environment"]["APP_URL"],
                         "http://127.0.0.1:8090")

    def test_password_stays_out_of_rendered_config(self):
        # Exercise dotenv quoting with dollar signs, hashes, spaces and an apostrophe.
        result = self.config(SETTINGS + "ADMIN_PASSWORD='fake-$cash # pass\\'word'\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("ADMIN_PASSWORD", result.stdout)
        self.assertNotIn("fake-", result.stdout)
        self.assertEqual(result.stderr, "")

    def test_container_logs_mount_is_read_only(self):
        mounts = self.model()["services"]["wings"]["volumes"]
        logs = next(m for m in mounts if m["target"] == "/var/lib/docker/containers")
        self.assertTrue(logs.get("read_only", False))

    def test_privileges_and_persistent_data(self):
        model = self.model()
        for service in model["services"].values():
            self.assertFalse(service.get("privileged", False))
            self.assertNotEqual(service.get("network_mode"), "host")
        self.assertEqual(set(model["volumes"]), {"pelican-data", "pelican-logs"})

    def test_secret_files_are_ignored_but_example_is_not(self):
        if not shutil.which("git"):
            self.skipTest("git is not installed")
        # Also work when the host project itself has no Git repository.
        with tempfile.TemporaryDirectory(dir=ROOT.parent) as directory:
            subprocess.run(["git", "init", "-q", directory], check=True, timeout=10)
            if (ROOT / ".gitignore").exists():
                shutil.copyfile(ROOT / ".gitignore", Path(directory) / ".gitignore")
            for name in (".env", ".env.local", "admin-password.txt", "wings-data/config.yml"):
                with self.subTest(name=name):
                    result = subprocess.run(
                        ["git", "-c", "core.excludesFile=/dev/null", "check-ignore",
                         "--no-index", "--quiet", name], cwd=directory, timeout=10,
                    )
                    self.assertEqual(result.returncode, 0, name)
            self.assertTrue((ROOT / ".env.example").is_file())
            result = subprocess.run(
                ["git", "-c", "core.excludesFile=/dev/null", "check-ignore",
                 "--no-index", "--quiet", ".env.example"], cwd=directory, timeout=10,
            )
            self.assertEqual(result.returncode, 1)


if __name__ == "__main__":
    unittest.main()
