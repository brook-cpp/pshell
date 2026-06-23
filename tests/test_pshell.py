import contextlib
import io
import unittest
from unittest import mock

import pshell


class PShellTests(unittest.TestCase):
    def test_split_hosts_accepts_commas_and_newlines(self):
        self.assertEqual(
            pshell.split_hosts("web01, web02\nweb03,,#comment"),
            ["web01", "web02", "web03"],
        )

    def test_unique_preserving_order(self):
        self.assertEqual(
            pshell.unique_preserving_order(["a", "b", "a", "c", "b"]),
            ["a", "b", "c"],
        )

    def test_parse_target_uses_shared_user_and_port(self):
        target = pshell.parse_target("10.0.0.1", "root", 22)
        self.assertEqual(target.host, "10.0.0.1")
        self.assertEqual(target.user, "root")
        self.assertEqual(target.port, 22)

    def test_parse_target_rejects_per_host_user(self):
        with self.assertRaises(ValueError):
            pshell.parse_target("deploy@web01", "root", 22)

    def test_parse_target_rejects_per_host_port(self):
        with self.assertRaises(ValueError):
            pshell.parse_target("web01:2222", "root", 22)

    def test_build_ssh_command_for_key_login(self):
        target = pshell.Target(host="web01", user="deploy", port=22)
        command = pshell.build_ssh_command(
            target,
            "hostname",
            password=None,
            connect_timeout=5,
            strict_host_key_checking=False,
        )
        self.assertNotIn("sshpass", command)
        self.assertIn("BatchMode=yes", command)
        self.assertEqual(command[-2:], ["deploy@web01", "hostname"])

    def test_build_ssh_command_for_password_login(self):
        target = pshell.Target(host="web01", user="deploy", port=22)
        command = pshell.build_ssh_command(
            target,
            "hostname",
            password="secret",
            connect_timeout=5,
            strict_host_key_checking=False,
        )
        self.assertEqual(command[:2], ["sshpass", "-e"])
        self.assertIn("BatchMode=no", command)

    @mock.patch("shutil.which")
    def test_parse_args_rejects_missing_sshpass_for_password(self, which):
        which.side_effect = lambda name: None if name == "sshpass" else f"/usr/bin/{name}"
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            pshell.parse_args(["-h", "web01", "-u", "root", "-p", "secret", "id"])


if __name__ == "__main__":
    unittest.main()
