import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/visual-companion.py'
spec = importlib.util.spec_from_file_location('visual_companion', SCRIPT)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

# Stand-ins for the plugin's scripts: start records its arguments and port, stop records the session dir and
# answers as stop-server.sh does ($STOP_STATUS: stopped or failed).
FAKE_START = '''#!/usr/bin/env bash
printf '%s\\n' "$@" > "$TMPDIR/start-args"
echo "$BRAINSTORM_PORT" > "$TMPDIR/start-port"
echo '{"type":"server-started","url":"http://h:1/?key=k"}'
'''
FAKE_STOP = '''#!/usr/bin/env bash
echo "$1" >> "$TMPDIR/stopped"
[ -n "$STOP_RM" ] && rm -rf "$1"
echo "{\\"status\\": \\"${STOP_STATUS:-stopped}\\"}"
[ "${STOP_STATUS:-stopped}" = stopped ]
'''


class VisualCompanionTests(unittest.TestCase):
    # Owner 2026-12-09: look and interaction decisions go to the owner in the Visual Companion, in every
    # project; one server per repo and branch, on a machine.py link port, reused while it answers, stopped
    # and cleaned up after the decision.
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.tmp = Path(self.temp.name)
        self.home = self.tmp / 'machine'
        self.root = self.tmp / 'sp'
        scripts = self.root / 'skills/brainstorming/scripts'
        scripts.mkdir(parents=True)
        for name, body in (('start-server.sh', FAKE_START), ('stop-server.sh', FAKE_STOP)):
            (scripts / name).write_text(body)
        self.env = {**os.environ, 'TMPDIR': str(self.tmp), 'DEV_MACHINE_HOME': str(self.home)}
        patcher = mock.patch.dict(os.environ, {'DEV_MACHINE_HOME': str(self.home)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def tearDown(self):
        self.temp.cleanup()

    def run_cli(self, *args, **env):
        return subprocess.run([sys.executable, str(SCRIPT), *args, '--repo', 'app', '--root', str(self.root)],
                              capture_output=True, text=True, env={**self.env, **env}, timeout=60)

    def main(self, *args):
        return m.main([*args, '--repo', 'app', '--root', str(self.root)])

    def session(self, branch, name, port=3, stopped=False):
        state = m.base_dir('app', branch) / '.superpowers/brainstorm' / name / 'state'
        state.mkdir(parents=True)
        info = {'type': 'server-started', 'port': port, 'url': f'http://h:{port}/?key={name}',
                'screen_dir': str(state.parent / 'content'), 'state_dir': str(state)}
        (state / 'server-info').write_text(json.dumps(info) + '\n')
        if stopped:
            (state / 'server-stopped').write_text('{}')
        return info

    def ports(self):
        return json.loads((self.home / 'state.json').read_text())['ports']

    def test_base_dir_is_fixed_per_repo_and_branch(self):
        # Lead and task may have different TMPDIRs; the session files live under the machine home.
        a = m.base_dir('app', 'feature/new ui')
        with mock.patch.dict(os.environ, {'TMPDIR': '/elsewhere'}):
            self.assertEqual(m.base_dir('app', 'feature/new ui'), a)
        self.assertEqual(a.parent, self.home / 'vc')
        self.assertTrue(a.name.startswith('app-feature-new-ui-'))
        self.assertNotEqual(m.base_dir('app', 'feature-new-ui'), a)  # flattening does not merge branches
        self.assertNotEqual(m.base_dir('web', 'feature/new ui'), a)

    def test_start_takes_a_link_port_and_runs_the_plugin_script(self):
        r = self.run_cli('start', '--branch', 'feat/x', '--host', 'devhost.example')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('server-started', r.stdout)
        args = (self.tmp / 'start-args').read_text().split()
        self.assertEqual(args, ['--project-dir', str(m.base_dir('app', 'feat/x')), '--host', '0.0.0.0',
                                '--url-host', 'devhost.example'])
        port = (self.tmp / 'start-port').read_text().strip()
        entry = self.ports()[port]
        self.assertEqual((entry['holder'], entry['project'], entry.get('link')), ('feat/x', 'app-vc', True))

    def test_start_without_host_uses_owner_host(self):
        with mock.patch.object(m, 'find_host', return_value='box.example'), \
             mock.patch.object(m.os, 'execvpe') as execvpe:
            self.assertEqual(self.main('start', '--branch', 'b'), 0)
        argv = execvpe.call_args[0][1]
        self.assertEqual(argv[argv.index('--url-host') + 1], 'box.example')

    def test_start_without_any_address_exits_3_never_localhost(self):
        err = io.StringIO()
        with mock.patch.object(m, 'find_host', return_value=None), \
             mock.patch.object(m.os, 'execvpe') as execvpe, contextlib.redirect_stderr(err):
            self.assertEqual(self.main('start', '--branch', 'b'), 3)
        execvpe.assert_not_called()
        self.assertIn('no owner-reachable address found', err.getvalue())

    def test_answering_session_is_reused(self):
        info = self.session('b', '1-1', port=41001)
        self.session('b', '0-0', port=41000)
        out = io.StringIO()
        with mock.patch.object(m, 'answers', side_effect=lambda i: i['port'] == 41001), \
             mock.patch.object(m.os, 'execvpe') as execvpe, contextlib.redirect_stdout(out):
            self.assertEqual(self.main('start', '--branch', 'b', '--host', 'h'), 0)
        execvpe.assert_not_called()
        self.assertEqual(json.loads(out.getvalue()), info)

    def test_recycled_pid_or_stopped_session_starts_again(self):
        # A live pid proves nothing (recycled after a crash); only the server answering with its key does.
        self.session('b', '0-0')
        self.session('b', '1-1', stopped=True)
        with mock.patch.object(m, 'answers', return_value=False), \
             mock.patch.object(m.os, 'execvpe') as execvpe:
            self.main('start', '--branch', 'b', '--host', 'h')
        execvpe.assert_called_once()

    def test_answers_needs_the_key(self):
        with mock.patch.object(m.urllib.request, 'urlopen') as urlopen:
            urlopen.return_value.__enter__.return_value.status = 200
            self.assertTrue(m.answers({'port': 4, 'url': 'http://h:4/?key=abc'}))
        self.assertEqual(urlopen.call_args[0][0], 'http://127.0.0.1:4/?key=abc')
        with mock.patch.object(m.urllib.request, 'urlopen', side_effect=OSError):
            self.assertFalse(m.answers({'port': 4, 'url': 'http://h:4/?key=abc'}))

    def test_stop_stops_every_session_frees_the_port_and_deletes_the_files(self):
        self.session('feat/x', '1-1')
        self.session('feat/x', '2-2')
        r = self.run_cli('stop', '--branch', 'feat/x')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len((self.tmp / 'stopped').read_text().split()), 2)
        self.assertFalse(m.base_dir('app', 'feat/x').exists())

    def test_stop_frees_the_port_even_when_stop_server_deleted_the_session(self):
        # stop-server.sh deletes a session under /tmp itself; the port is read before it runs.
        port = subprocess.run([sys.executable, str(SCRIPT.with_name('machine.py')), 'port', 'take', 'app-vc',
                               '--holder', 'feat/x', '--link'], capture_output=True, text=True, env=self.env).stdout.strip()
        self.session('feat/x', '1-1', port=int(port))
        r = self.run_cli('stop', '--branch', 'feat/x', STOP_RM='1')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn(port, self.ports())

    def test_stop_frees_the_port_after_the_server_died_on_its_own(self):
        # server.cjs deletes server-info when it shuts down (owner gone, idle); .last-port still names the port.
        port = subprocess.run([sys.executable, str(SCRIPT.with_name('machine.py')), 'port', 'take', 'app-vc',
                               '--holder', 'feat/x', '--link'], capture_output=True, text=True, env=self.env).stdout.strip()
        self.session('feat/x', '1-1', port=int(port))
        base = m.base_dir('app', 'feat/x')
        (base / '.superpowers/brainstorm/1-1/state/server-info').unlink()
        (base / '.superpowers/brainstorm/.last-port').write_text(port)
        r = self.run_cli('stop', '--branch', 'feat/x')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn(port, self.ports())

    def test_stop_frees_the_registered_port_without_any_session_file(self):
        # start-server.sh failed after `port take`, or the server fell back to a random port: no server-info,
        # no .last-port, but the link port is still registered for the branch.
        port = subprocess.run([sys.executable, str(SCRIPT.with_name('machine.py')), 'port', 'take', 'app-vc',
                               '--holder', 'feat/x', '--link'], capture_output=True, text=True, env=self.env).stdout.strip()
        m.base_dir('app', 'feat/x').mkdir(parents=True)
        r = self.run_cli('stop', '--branch', 'feat/x')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn(port, self.ports())

    def test_a_loopback_host_from_agents_md_is_no_address(self):
        with mock.patch.object(m, 'machine') as machine, mock.patch.object(m.os, 'execvpe') as execvpe, \
             contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(self.main('start', '--branch', 'b', '--host', 'localhost'), 3)
        machine.assert_not_called()
        execvpe.assert_not_called()

    def test_a_hanging_stop_keeps_the_files(self):
        self.session('feat/x', '1-1')
        err = io.StringIO()
        with mock.patch.object(m.subprocess, 'run', side_effect=subprocess.TimeoutExpired('bash', 60)), \
             mock.patch.object(m, 'machine', return_value=(0, '3', '')), contextlib.redirect_stderr(err):
            self.assertEqual(self.main('stop', '--branch', 'feat/x'), 7)
        self.assertTrue(m.base_dir('app', 'feat/x').exists())
        self.assertIn('not stopped', err.getvalue())

    def test_no_port_is_not_exit_3(self):
        # Exit 3 means "no owner-reachable address"; a full port range must not look like it.
        err = io.StringIO()
        with mock.patch.object(m, 'machine', return_value=(3, '', 'no free port in 3000-3199')), \
             mock.patch.object(m.os, 'execvpe') as execvpe, contextlib.redirect_stderr(err):
            self.assertEqual(self.main('start', '--branch', 'b', '--host', 'h'), 5)
        execvpe.assert_not_called()
        self.assertIn('no free port', err.getvalue())

    def test_failed_stop_keeps_the_files(self):
        self.session('feat/x', '1-1')
        r = self.run_cli('stop', '--branch', 'feat/x', STOP_STATUS='failed')
        self.assertEqual(r.returncode, 7)
        self.assertIn('kept', r.stderr)
        self.assertTrue(m.base_dir('app', 'feat/x').exists())

    def test_stop_without_sessions_is_fine(self):
        self.assertEqual(self.run_cli('stop', '--branch', 'none').returncode, 0)

    def test_runtime_uses_it(self):
        r = ' '.join((Path(__file__).resolve().parents[1] / 'runtime.md').read_text().split())
        for needle in ('`python3 "$DEV_DIR/scripts/visual-companion.py" start --branch <branch> --root <superpowers root>`',
                       'write the page into its `screen_dir`', '(owner only)', '(active install)', 'no consent offer',
                       'then `… stop`', '(read before the next page clears it)', '`127.0.0.1:<port>` instead'):
            self.assertIn(needle, r)


if __name__ == '__main__':
    unittest.main()
