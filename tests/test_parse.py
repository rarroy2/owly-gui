import unittest

from owly_gui import parse


class DebugStringTests(unittest.TestCase):
    def test_plain(self):
        self.assertEqual(parse.parse_debug_string('"hello"'), ("hello", 7))

    def test_escaped_quote_and_backslash(self):
        value, end = parse.parse_debug_string(r'"a \"b\" \\ c"')
        self.assertEqual(value, 'a "b" \\ c')
        self.assertEqual(end, len(r'"a \"b\" \\ c"'))

    def test_newline_and_tab(self):
        value, _ = parse.parse_debug_string(r'"a\nb\tc"')
        self.assertEqual(value, "a\nb\tc")

    def test_unicode_escape(self):
        value, _ = parse.parse_debug_string(r'"a\u{e9}b"')
        self.assertEqual(value, "aéb")

    def test_unterminated(self):
        with self.assertRaises(ValueError):
            parse.parse_debug_string('"no end')


class BrowseTests(unittest.TestCase):
    def test_mdns_device(self):
        line = (
            '36b1c0d1f2a3   "Raúl\'s iPhone" '
            "([fe80::1c2d:3e4f:5a6b:7c8d%awdl0]:8770)"
        )
        device = parse.parse_browse_line(line)
        self.assertIsNotNone(device)
        self.assertEqual(device.instance, "36b1c0d1f2a3")
        self.assertEqual(device.name, "Raúl's iPhone")
        self.assertEqual(device.address, "[fe80::1c2d:3e4f:5a6b:7c8d%awdl0]:8770")

    def test_awdl_peer(self):
        line = '7e:7d:62:01:64:d6 "iPhone de Raúl" ([fe80::7c7d:62ff:fe01:64d6%3]:8770)'
        device = parse.parse_browse_line(line)
        self.assertIsNotNone(device)
        self.assertEqual(device.instance, "7e:7d:62:01:64:d6")
        self.assertEqual(device.name, "iPhone de Raúl")

    def test_escaped_name(self):
        name = 'iPhone "de" Raúl\\Rulo'
        line = f'abcdef012345    {parse.quote_debug_string(name)} ([fe80::1]:8770)'
        device = parse.parse_browse_line(line)
        self.assertIsNotNone(device)
        self.assertEqual(device.name, name)

    def test_curly_apostrophe(self):
        line = 'abcdef012345   "Raúl’s iPhone" ([fe80::1]:8770)'
        device = parse.parse_browse_line(line)
        self.assertEqual(device.name, "Raúl’s iPhone")

    def test_noise_is_ignored(self):
        self.assertIsNone(parse.parse_browse_line("trying AWDL peer 00:11:22:33:44:55"))
        self.assertIsNone(parse.parse_browse_line(""))


class SendTests(unittest.TestCase):
    def test_progress(self):
        progress = parse.parse_send_progress("123 / 456 bytes")
        self.assertIsNotNone(progress)
        self.assertEqual((progress.sent, progress.total), (123, 456))
        self.assertAlmostEqual(progress.fraction, 123 / 456)

    def test_progress_with_spaces(self):
        progress = parse.parse_send_progress("0 / 10 bytes")
        self.assertEqual(progress.fraction, 0.0)

    def test_results(self):
        self.assertEqual(parse.parse_send_result("delivered").outcome, "delivered")
        self.assertEqual(parse.parse_send_result("declined").outcome, "declined")
        failed = parse.parse_send_result("failed: the receiver went away")
        self.assertEqual(failed.outcome, "failed")
        self.assertEqual(failed.message, "the receiver went away")
        self.assertIsNone(parse.parse_send_result("something else"))

    def test_stderr_classification(self):
        kind, value = parse.parse_send_stderr_line("accepted")
        self.assertEqual(kind, "accepted")
        kind, value = parse.parse_send_stderr_line("200 / 400 bytes")
        self.assertEqual(kind, "progress")
        self.assertEqual(value.sent, 200)
        kind, value = parse.parse_send_stderr_line(
            "not advertising over Bluetooth: no adapter"
        )
        self.assertEqual(kind, "warning")
        self.assertEqual(value, "no adapter")


class ReceiveTests(unittest.TestCase):
    def test_offer_header(self):
        line = '"Raúl\'s iPhone" ("iPhone") wants to send:'
        self.assertEqual(parse.parse_offer_header(line), ("Raúl's iPhone", "iPhone"))

    def test_offer_header_with_quotes(self):
        sender = 'Sam "The Man"'
        model = "MacBook Pro"
        line = (
            f"{parse.quote_debug_string(sender)} "
            f"({parse.quote_debug_string(model)}) wants to send:"
        )
        self.assertEqual(parse.parse_offer_header(line), (sender, model))

    def test_offer_file_with_size(self):
        item = parse.parse_offer_item('  "photo.jpg" public.jpeg 1234 bytes')
        self.assertIsInstance(item, parse.OfferFile)
        self.assertEqual(item.name, "photo.jpg")
        self.assertEqual(item.file_type, "public.jpeg")
        self.assertEqual(item.size, 1234)

    def test_offer_file_without_size(self):
        item = parse.parse_offer_item('  "notes.txt" public.plain-text ')
        self.assertIsInstance(item, parse.OfferFile)
        self.assertEqual(item.name, "notes.txt")
        self.assertEqual(item.file_type, "public.plain-text")
        self.assertIsNone(item.size)

    def test_offer_url(self):
        item = parse.parse_offer_item('  "https://example.com/a?b=1"')
        self.assertEqual(item, "https://example.com/a?b=1")

    def test_receiving_line(self):
        line = (
            'receiving as "fedora-raul" (abcdef123456) on '
            "[fe80::1]:8771, flags 0x89"
        )
        self.assertEqual(parse.parse_receiving_line(line), "fedora-raul")

    def test_accept_prompt(self):
        self.assertTrue(parse.has_accept_prompt("accept? [y/N] "))
        self.assertTrue(parse.has_accept_prompt("accept? [y/N]"))
        self.assertFalse(parse.has_accept_prompt("seen by 00:11:22:33:44:55"))

    def test_stdout_path_and_url(self):
        path = parse.parse_receive_stdout("/home/raulac/Downloads/photo.jpg")
        self.assertEqual(path.kind, "path")
        self.assertEqual(path.value, "/home/raulac/Downloads/photo.jpg")

        url = parse.parse_receive_stdout('"https://example.com/a"')
        self.assertEqual(url.kind, "url")
        self.assertEqual(url.value, "https://example.com/a")


if __name__ == "__main__":
    unittest.main()
