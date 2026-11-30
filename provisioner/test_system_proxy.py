"""The helper connects directly when the system proxy is set but refuses connections.

On macOS (and Windows) Python reads the system proxy when no proxy variable is set,
and Modal sends its API calls through it. A proxy left behind by a VPN or proxy app
that has quit refuses every connection; the helper must then go direct, and must
leave a proxy alone when it answers or when the person set one in the environment.
"""

import os
import socket
import unittest
from unittest import mock

from provisioner import cli


def refusing(*_args, **_kwargs):
    raise ConnectionRefusedError("nothing listens there")


class TestSkipUnreachableSystemProxy(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.dict(os.environ, {}, clear=False)
        patcher.start()
        self.addCleanup(patcher.stop)
        for name in cli._PROXY_VARIABLES:
            os.environ.pop(name, None)

    def test_a_refusing_system_proxy_is_bypassed(self):
        seen = []

        def connect(address, timeout):
            seen.append((address, timeout))
            refusing()

        result = cli.skip_unreachable_system_proxy(
            getproxies=lambda: {"http": "http://127.0.0.1:7890", "https": "http://127.0.0.1:7890"},
            connect=connect,
        )
        self.assertEqual(result, "skipped")
        self.assertEqual(seen, [(("127.0.0.1", 7890), cli.PROXY_PROBE_SECONDS)])
        self.assertEqual(os.environ["NO_PROXY"], "*")
        self.assertEqual(os.environ["no_proxy"], "*")

    def test_a_system_proxy_that_answers_is_kept(self):
        listener = socket.socket()
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        self.addCleanup(listener.close)
        port = listener.getsockname()[1]
        result = cli.skip_unreachable_system_proxy(getproxies=lambda: {"https": f"http://127.0.0.1:{port}"})
        self.assertEqual(result, "system")
        self.assertNotIn("NO_PROXY", os.environ)

    def test_a_proxy_variable_wins_and_nothing_is_probed(self):
        os.environ["HTTPS_PROXY"] = "http://127.0.0.1:9"
        probe = mock.Mock(side_effect=AssertionError("must not probe"))
        result = cli.skip_unreachable_system_proxy(getproxies=lambda: {"https": "http://127.0.0.1:9"}, connect=probe)
        self.assertEqual(result, "env")
        probe.assert_not_called()
        self.assertNotIn("NO_PROXY", os.environ)

    def test_no_system_proxy_changes_nothing(self):
        probe = mock.Mock(side_effect=AssertionError("must not probe"))
        self.assertEqual(cli.skip_unreachable_system_proxy(getproxies=dict, connect=probe), "none")
        self.assertEqual(cli.skip_unreachable_system_proxy(getproxies=lambda: {"http": "http://127.0.0.1:9"}, connect=probe), "none")
        self.assertNotIn("NO_PROXY", os.environ)

    def test_a_proxy_without_a_scheme_or_port_uses_the_default_port(self):
        seen = []
        cli.skip_unreachable_system_proxy(
            getproxies=lambda: {"https": "proxy.example.invalid"},
            connect=lambda address, timeout: seen.append(address) or refusing(),
        )
        self.assertEqual(seen, [("proxy.example.invalid", 80)])

    def test_a_bypassed_proxy_is_not_used_by_urllib(self):
        import urllib.request

        cli.skip_unreachable_system_proxy(getproxies=lambda: {"https": "http://127.0.0.1:9"}, connect=refusing)
        self.assertNotIn("https", urllib.request.getproxies())
        self.assertTrue(urllib.request.proxy_bypass("api.modal.com"))


if __name__ == "__main__":
    unittest.main()
