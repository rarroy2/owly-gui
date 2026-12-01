"""Exercise the subprocess state machines with a fake owly executable."""

import os
import stat
import tempfile
import unittest
from pathlib import Path

from gi.repository import GLib

from owly_gui.receive import Receiver
from owly_gui.send import Sender

FAKE_OWLY = r"""#!/bin/sh
case "$1" in
  receive)
    echo 'receiving as "test-host" (abc123) on [fe80::1]:8771, flags 0x89' >&2
    echo '"Sender" ("iPhone") wants to send:' >&2
    echo '  "photo.jpg" public.jpeg 1234 bytes' >&2
    printf 'accept? [y/N] ' >&2
    read answer
    if [ "$answer" = "y" ]; then
      echo '/tmp/photo.jpg'
    fi
    sleep 0.1
    exit 0
    ;;
  send)
    printf '\r100 / 200 bytes' >&2
    printf '\r200 / 200 bytes\n' >&2
    echo "delivered"
    exit 0
    ;;
esac
exit 2
"""


class ProcessTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tempdir.cleanup)
        self.owly = Path(self.tempdir.name) / "owly"
        self.owly.write_text(FAKE_OWLY)
        self.owly.chmod(stat.S_IRUSR | stat.S_IWUSR | stat.S_IXUSR)

    def _run_until(self, predicate, timeout_seconds=6):
        loop = GLib.MainLoop()
        state = {"done": False}

        def poll():
            if predicate():
                state["done"] = True
                loop.quit()
                return False
            return True

        def stop():
            loop.quit()
            return False

        GLib.timeout_add(25, poll)
        GLib.timeout_add_seconds(timeout_seconds, stop)
        loop.run()
        self.assertTrue(state["done"], "timed out waiting for the subprocess")

    def test_receiver_offer_accept_and_path(self):
        receiver = Receiver(str(self.owly))
        offers = []
        paths = []
        receiver.connect("offer", lambda _r, offer: offers.append(offer))
        receiver.connect("received", lambda _r, received: paths.extend(received))
        receiver.start(self.tempdir.name)
        self.addCleanup(receiver.stop)

        self._run_until(lambda: bool(offers))
        offer = offers[0]
        self.assertEqual(offer.sender, "Sender")
        self.assertEqual(offer.model, "iPhone")
        self.assertEqual([f.name for f in offer.files], ["photo.jpg"])
        self.assertEqual(offer.files[0].size, 1234)

        receiver.accept()
        self._run_until(lambda: bool(paths))
        self.assertEqual(paths, ["/tmp/photo.jpg"])

    def test_sender_progress_and_delivery(self):
        sender = Sender(str(self.owly))
        progress = []
        results = []
        sender.connect("progress", lambda _s, sent, total: progress.append((sent, total)))
        sender.connect("finished", lambda _s, outcome, message: results.append((outcome, message)))
        sender.start(["/tmp/whatever"], "Phone")
        self.addCleanup(sender.cancel)

        self._run_until(lambda: bool(results))
        self.assertEqual(results[0][0], "delivered")
        self.assertIn((200, 200), progress)


if __name__ == "__main__":
    unittest.main()
