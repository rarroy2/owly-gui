import unittest

from owly_gui import wifi


class WifiParseTests(unittest.TestCase):
    def test_only_active_wifi_with_device(self):
        text = """\
8d2c9f8e-1b4f-4d47-9a45-3b0c2a6f1e10:802-11-wireless:wlo1
0e1c2b3a-4d5e-6f70-8192-a3b4c5d6e7f8:802-3-ethernet:enp3s0
a1b2c3d4-e5f6-4789-abcd-ef0123456789:loopback:lo
f0e1d2c3-b4a5-4697-8879-6a5b4c3d2e1f:802-11-wireless:
"""
        self.assertEqual(
            wifi.parse_active(text),
            [wifi.WifiConnection("8d2c9f8e-1b4f-4d47-9a45-3b0c2a6f1e10", "wlo1")],
        )

    def test_malformed_lines_are_ignored(self):
        self.assertEqual(wifi.parse_active("not a connection\n\n"), [])


if __name__ == "__main__":
    unittest.main()
