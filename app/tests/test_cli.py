import errno
import socket
import sys
import unittest
from unittest.mock import patch

from app.cli import build_parser, ensure_bind_address_available, main


class CliContractTestCase(unittest.TestCase):
    def test_build_parser_supports_single_entrypoint_commands(self) -> None:
        parser = build_parser()

        serve_args = parser.parse_args(["serve"])
        self.assertEqual(serve_args.command, "serve")

        upgrade_args = parser.parse_args(["db", "upgrade"])
        self.assertEqual(upgrade_args.command, "db")
        self.assertEqual(upgrade_args.db_command, "upgrade")

        sync_args = parser.parse_args(["db", "sync"])
        self.assertEqual(sync_args.command, "db")
        self.assertEqual(sync_args.db_command, "sync")

        bootstrap_args = parser.parse_args(["bootstrap"])
        self.assertEqual(bootstrap_args.command, "bootstrap")

    def test_ensure_bind_address_available_allows_free_port(self) -> None:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.bind(("127.0.0.1", 0))
            free_port = probe.getsockname()[1]

        ensure_bind_address_available("127.0.0.1", free_port)

    @unittest.skipUnless(
        sys.platform == "win32" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"), "Windows-only exclusive bind check"
    )
    def test_ensure_bind_address_available_detects_windows_loopback_shadowing(self) -> None:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as blocker:
            blocker.bind(("127.0.0.1", 0))
            blocker.listen(1)
            occupied_port = blocker.getsockname()[1]

            with self.assertRaisesRegex(RuntimeError, str(occupied_port)):
                ensure_bind_address_available("0.0.0.0", occupied_port)

    def test_ensure_bind_address_available_raises_on_eaddrinuse(self) -> None:
        with patch("app.cli.socket.socket") as mock_socket_cls:
            mock_sock = mock_socket_cls.return_value.__enter__.return_value
            mock_sock.bind.side_effect = OSError(errno.EADDRINUSE, "Address already in use")

            with self.assertRaisesRegex(RuntimeError, "9999"):
                ensure_bind_address_available("0.0.0.0", 9999)

    def test_main_serve_returns_nonzero_when_bind_address_is_occupied(self) -> None:
        with (
            patch("app.cli.ensure_bind_address_available", side_effect=RuntimeError("端口 9999 已被占用")),
            patch("app.cli.Granian") as mock_granian,
        ):
            exit_code = main(["serve"])

        self.assertEqual(exit_code, 1)
        mock_granian.assert_not_called()
