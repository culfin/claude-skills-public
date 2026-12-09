import contextlib
import importlib.util
import io
import json
from pathlib import Path
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/owner-host.py'
spec = importlib.util.spec_from_file_location('owner_host', SCRIPT)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


def fake(outputs):
    """run(cmd) -> stdout or None, by the command's first word."""
    def run(cmd):
        for key, out in outputs.items():
            if key in cmd[0] or key == ' '.join(cmd[1:]):
                return out
        return None
    return run


class OwnerHostTests(unittest.TestCase):
    # Owner 2026-12-09: the Visual Companion rule holds for every project; without a host name in the
    # project's AGENTS.md /dev finds an owner-reachable address itself, never localhost.
    def test_tailscale_name_first_without_trailing_dot(self):
        run = fake({'tailscale': json.dumps({'Self': {'DNSName': 'box.example-net.ts.net.'}}),
                    'scutil': 'box'})
        self.assertEqual(m.owner_host(run, lambda: 'box', ['tailscale']), 'box.example-net.ts.net')

    def test_tailscale_app_cli_when_not_on_path(self):
        seen = []
        def run(cmd):
            seen.append(cmd[0])
            if cmd[0] == m.TAILSCALE_APP:
                return json.dumps({'Self': {'DNSName': 'mac.tail.example.'}})
            return None
        self.assertEqual(m.owner_host(run, lambda: 'mac', [None, m.TAILSCALE_APP]), 'mac.tail.example')

    def test_lan_name_without_tailscale(self):
        run = fake({'scutil': 'studio\n'})
        self.assertEqual(m.owner_host(run, lambda: 'x', [None]), 'studio.local')

    def test_hostname_last(self):
        self.assertEqual(m.owner_host(fake({}), lambda: 'devbox.lan', [None]), 'devbox.lan')

    def test_never_localhost(self):
        for name in ('localhost', 'localhost.localdomain', '127.0.0.1', ''):
            self.assertIsNone(m.owner_host(fake({}), lambda: name, [None]), name)
        run = fake({'tailscale': json.dumps({'Self': {'DNSName': ''}}), 'scutil': ''})
        self.assertIsNone(m.owner_host(run, lambda: 'localhost', ['tailscale']))

    def test_bad_tailscale_output_falls_through(self):
        run = fake({'tailscale': 'not json', 'scutil': 'studio'})
        self.assertEqual(m.owner_host(run, lambda: 'x', ['tailscale']), 'studio.local')

    def test_main_prints_the_name(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(m.main(lambda: 'studio.local'), 0)
        self.assertEqual(out.getvalue(), 'studio.local\n')

    def test_main_exits_1_with_a_note_and_no_output(self):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(m.main(lambda: None), 1)
        self.assertEqual(out.getvalue(), '')
        self.assertIn('no owner-reachable address', err.getvalue())

    def test_docs_use_it_for_a_project_without_host_setting(self):
        r = ' '.join((Path(__file__).resolve().parents[1] / 'runtime.md').read_text().split())
        self.assertIn("(`--host <host name>` from the project's AGENTS.md, else found itself; exit 3 → ask, "
                      'noting "no owner-reachable address found", never localhost)', r)


if __name__ == '__main__':
    unittest.main()
