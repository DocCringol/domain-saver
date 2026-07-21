import os
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import server


def _restore_config(original):
    server.CONFIG.clear()
    server.CONFIG.update(original)


class DeleteDomainsTests(unittest.TestCase):
    def setUp(self):
        self._original = dict(server.CONFIG)
        self.addCleanup(_restore_config, self._original)
        fd, path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.addCleanup(os.remove, path)
        server.CONFIG["db"] = path
        server.db_init()
        server.insert_domains(["a.com", "b.com", "c.com"])

    def test_deletes_existing_domains_and_reports_them(self):
        deleted = server.delete_domains(["a.com", "c.com"])
        self.assertEqual(deleted, ["a.com", "c.com"])
        self.assertEqual(server.all_domains(), ["b.com"])

    def test_ignores_domains_that_do_not_exist(self):
        deleted = server.delete_domains(["a.com", "nope.example"])
        self.assertEqual(deleted, ["a.com"])
        self.assertEqual(sorted(server.all_domains()), ["b.com", "c.com"])

    def test_empty_list_is_a_no_op(self):
        deleted = server.delete_domains([])
        self.assertEqual(deleted, [])
        self.assertEqual(sorted(server.all_domains()), ["a.com", "b.com", "c.com"])

    def test_domain_matching_is_case_and_whitespace_insensitive(self):
        deleted = server.delete_domains([" A.COM "])
        self.assertEqual(deleted, ["a.com"])
        self.assertEqual(sorted(server.all_domains()), ["b.com", "c.com"])


class BuildRemoteCommandTests(unittest.TestCase):
    def setUp(self):
        self._original = dict(server.CONFIG)
        self.addCleanup(_restore_config, self._original)

    def test_plain_reload_when_no_remote_list_path(self):
        server.CONFIG["ssh_remote_list_path"] = ""
        server.CONFIG["ssh_command"] = "/etc/init.d/podkop reload"
        self.assertEqual(server.build_remote_command(), "/etc/init.d/podkop reload")

    def test_push_then_reload_when_remote_list_path_set(self):
        server.CONFIG["ssh_remote_list_path"] = "/etc/podkop/domain-collector.list"
        server.CONFIG["ssh_command"] = "/etc/init.d/podkop reload"
        self.assertEqual(
            server.build_remote_command(),
            "mkdir -p /etc/podkop && cat > /etc/podkop/domain-collector.list "
            "&& /etc/init.d/podkop reload",
        )

    def test_remote_list_path_with_spaces_is_shell_quoted(self):
        server.CONFIG["ssh_remote_list_path"] = "/tmp/a dir/list.txt"
        server.CONFIG["ssh_command"] = "true"
        result = server.build_remote_command()
        self.assertIn("'/tmp/a dir'", result)
        self.assertIn("'/tmp/a dir/list.txt'", result)


class BuildSshArgsTests(unittest.TestCase):
    def setUp(self):
        self._original = dict(server.CONFIG)
        self.addCleanup(_restore_config, self._original)

    def test_includes_port_and_identity_when_set(self):
        server.CONFIG.update({
            "ssh_port": "2222",
            "ssh_identity": "/home/u/.ssh/id_podkop",
            "ssh_target": "root@192.168.1.1",
        })
        args = server.build_ssh_args("echo hi")
        self.assertEqual(args[args.index("-p") + 1], "2222")
        self.assertEqual(args[args.index("-i") + 1], "/home/u/.ssh/id_podkop")
        self.assertEqual(args[-2:], ["root@192.168.1.1", "echo hi"])

    def test_omits_port_and_identity_when_unset(self):
        server.CONFIG.update({"ssh_port": "", "ssh_identity": "", "ssh_target": "root@192.168.1.1"})
        args = server.build_ssh_args("echo hi")
        self.assertNotIn("-p", args)
        self.assertNotIn("-i", args)


class RunSshReloadTests(unittest.TestCase):
    def setUp(self):
        self._original = dict(server.CONFIG)
        self.addCleanup(_restore_config, self._original)

    @patch("server.subprocess.run")
    def test_pipes_domain_list_to_stdin_when_remote_list_path_set(self, mock_run):
        mock_run.return_value = Mock(returncode=0, stdout="", stderr="")
        server.CONFIG.update({
            "ssh_target": "root@192.168.1.1",
            "ssh_remote_list_path": "/etc/podkop/domain-collector.list",
            "ssh_command": "/etc/init.d/podkop reload",
            "ssh_timeout": 15,
        })
        with patch("server.all_domains", return_value=["a.com", "b.com"]):
            server.run_ssh_reload()
        _, kwargs = mock_run.call_args
        self.assertEqual(kwargs["input"], "a.com\nb.com\n")

    @patch("server.subprocess.run")
    def test_no_stdin_when_remote_list_path_unset(self, mock_run):
        mock_run.return_value = Mock(returncode=0, stdout="", stderr="")
        server.CONFIG.update({
            "ssh_target": "root@192.168.1.1",
            "ssh_remote_list_path": "",
            "ssh_command": "/etc/init.d/podkop reload",
            "ssh_timeout": 15,
        })
        server.run_ssh_reload()
        _, kwargs = mock_run.call_args
        self.assertIsNone(kwargs["input"])

    @patch("server.subprocess.run")
    def test_skips_entirely_when_no_ssh_target(self, mock_run):
        server.CONFIG.update({"ssh_target": ""})
        server.run_ssh_reload()
        mock_run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
