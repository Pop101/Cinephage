"""Exercise update failures and reset only against disposable paths."""
import fcntl
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "files/watch/lib"), str(ROOT / "files/recovery")]
import maintenance as m
import reset


class Recovery(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for name, path in {"PROFILE": "system", "STATE": "state", "BOOTED": "booted",
                           "RESET": "state/reset-requested"}.items():
            override = patch.object(m, name, self.root / path)
            override.start()
            self.addCleanup(override.stop)
        m.STATE.mkdir()
        self.commit = "b" * 40
        for n in (1, 2):
            system = self.root / f"closure-{n}"
            etc = system / "etc/cinephage"
            etc.mkdir(parents=True)
            (etc / "revision").write_text("a" * 40 if n == 1 else self.commit)
            (self.root / f"system-{n}-link").symlink_to(system)
        self.select(1)
        m.BOOTED.symlink_to(self.root / "closure-1")

    def select(self, n):
        m.PROFILE.unlink(missing_ok=True)
        m.PROFILE.symlink_to(f"system-{n}-link")

    def check(self, commit):
        response = commit + "\trefs/heads/main\n"
        with patch.object(subprocess, "check_output", return_value=response):
            return m.perform("check")

    def test_check_stages_pinned_commit_and_rollback_is_offline(self):
        self.assertIn("Up to date", self.check("a" * 40))
        self.assertIsNone(m.rollback_target())
        self.check(self.commit)
        with patch.object(m, "run", side_effect=lambda *args: self.select(2)) as build:
            m.perform("install")
        build.assert_called_once_with("nixos-rebuild", "boot", "--no-reexec", "--no-update-lock-file",
                                      "--flake", "github:Pop101/Cinephage/" + self.commit + "#cinephage-image")
        self.assertEqual(m.rollback_target(), 1)
        self.assertIsNone(m.read("offer"))
        with self.assertRaisesRegex(ValueError, "Restart"):
            m.perform("install")
        m.BOOTED.unlink()
        m.BOOTED.symlink_to(self.root / "closure-2")
        with patch.object(m, "run") as cmd:
            m.perform("rollback")
        self.assertEqual(cmd.call_args_list[0].args[-2:], ("--switch-generation", "1"))
        self.assertEqual(cmd.call_args_list[1].args[-1], "boot")

    def test_menu_limit_and_restoring_evicted_running_generation(self):
        for n in range(3, 7):
            (self.root / f"system-{n}-link").symlink_to(self.root / "closure-2")
        self.select(6)
        self.assertEqual(m.rollback_target(), 1)
        with patch.object(m, "run") as cmd:
            m.perform("rollback")
        self.assertEqual(cmd.call_args_list[0].args[-2:], ("--set", str(self.root / "closure-1")))
        self.select(2)
        m.BOOTED.unlink()
        m.BOOTED.symlink_to(self.root / "closure-2")
        self.assertIsNone(m.rollback_target())

    def test_failed_check_clears_stale_offer(self):
        self.check(self.commit)
        with self.assertRaises(ValueError):
            self.check("main")
        self.assertIsNone(m.read("offer"))

    def test_failed_bootloader_restores_original_generation(self):
        self.check(self.commit)
        def execute(*args):
            if args[0] == "nixos-rebuild":
                self.select(2)
                raise RuntimeError("EFI write failed")
            if args[0] == "nix-env":
                self.select(int(args[-1]))
        with patch.object(m, "run", side_effect=execute) as cmd:
            with self.assertRaisesRegex(RuntimeError, "EFI write failed"):
                m.job("install")
        self.assertEqual(cmd.call_args_list[-1].args, (str(m.PROFILE / "bin/switch-to-configuration"), "boot"))
        self.assertEqual(m.selected(), 1)
        self.assertIsNone(m.read("transaction"))
        self.assertIn("failed", m.last_result())

    def test_lock_and_interrupted_transaction(self):
        with (m.STATE / "lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.assertTrue(m.busy())
            with self.assertRaises(BlockingIOError):
                m.job("reset")
        self.assertFalse(m.busy())
        self.select(2)
        m.save("transaction", 1)
        with patch.object(m, "run", side_effect=OSError("ESP unavailable")):
            with self.assertRaises(OSError):
                m.repair()
        self.assertEqual(m.read("transaction"), 1)
        with patch.object(m, "run"):
            m.repair()
        self.assertIsNone(m.read("transaction"))

    def test_reset_can_be_cancelled_and_rejects_legacy_keys(self):
        m.job("reset")
        self.assertTrue(m.RESET.is_file())
        with self.assertRaisesRegex(ValueError, "scheduled"):
            m.perform("install")
        m.job("cancel-reset")
        self.assertFalse(m.RESET.exists())
        key = self.root / "closure-2/etc/ssh/authorized_keys.d/cinephage"
        key.parent.mkdir(parents=True)
        key.touch()
        with self.assertRaisesRegex(ValueError, "built-in SSH"):
            m.perform("reset")

    def test_erase_rejects_mounts_before_deleting_and_preserves_symlink_target(self):
        home = self.root / "home"
        home.mkdir()
        keep = self.root / "outside"
        keep.write_text("keep")
        link = home / "external"
        link.symlink_to(keep)
        data = home / "firefox"
        data.mkdir()
        (data / "logins.json").touch()
        with self.assertRaises(ValueError):
            reset.erase([home], [], {data})
        self.assertTrue(link.exists())
        host_key = self.root / "ssh_host_test_key"
        host_key.touch()
        reset.erase([home], [host_key], set())
        self.assertEqual(list(home.iterdir()), [])
        self.assertFalse(host_key.exists())
        self.assertEqual(keep.read_text(), "keep")


if __name__ == "__main__":
    unittest.main()
