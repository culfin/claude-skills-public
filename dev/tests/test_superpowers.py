import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location('check_superpowers', Path(__file__).resolve().parents[1] / 'scripts/check-superpowers.py')
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

SDD_FILES = ['implementer-prompt.md', 'task-reviewer-prompt.md', 're-review-prompt.md',
             'scripts/task-brief', 'scripts/review-package', 'scripts/sdd-workspace']

class SuperpowersTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        for role in m.REQUIRED:
            p = self.root / 'skills' / role / 'SKILL.md'
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text('fixture')
        (self.root / 'skills/brainstorming/scripts').mkdir()
        for name in m.BRAINSTORMING_FILES: (self.root / 'skills/brainstorming' / name).write_text('exit 0')
        sdd = self.root / 'skills/subagent-driven-development'
        (sdd / 'scripts').mkdir()
        for name in SDD_FILES: (sdd / name).write_text('fixture')
    def tearDown(self): self.temp.cleanup()
    def manifest(self, name, value):
        p=self.root / name
        p.parent.mkdir(exist_ok=True)
        p.write_text(json.dumps(value))
    def test_files_are_not_runtime_proof(self):
        result=m.inspect(self.root)
        self.assertEqual(result['status'], 'files-present')
        self.assertEqual(result['runtimeCompatibility'], 'not-tested')
        self.assertEqual(result['freshness'], 'not-checked')
    def test_plan_executor_and_worktree_skills_not_required(self):
        for name in ('executing-plans', 'using-git-worktrees'):
            self.assertNotIn(f'skills/{name}/SKILL.md', m.required_paths())
            f = self.root / 'skills' / name / 'SKILL.md'
            if f.exists(): f.unlink()
        self.assertEqual(m.inspect(self.root)['status'], 'files-present')
    def test_missing_builder_check_blocks(self):
        (self.root/'skills/brainstorming/builder-check-prompt.md').unlink()
        self.assertEqual(m.inspect(self.root)['status'], 'blocked')
    def test_unused_review_skill_not_required(self):
        self.assertNotIn('skills/requesting-code-review/SKILL.md', m.required_paths())
    def test_review_reception_skill_required(self):
        self.assertIn('skills/receiving-code-review/SKILL.md', m.required_paths())
        (self.root/'skills/receiving-code-review/SKILL.md').unlink()
        self.assertEqual(m.inspect(self.root)['status'], 'blocked')
    def test_debugging_method_required(self):
        self.assertIn('skills/systematic-debugging/SKILL.md', m.required_paths())
        (self.root/'skills/systematic-debugging/SKILL.md').unlink()
        self.assertEqual(m.inspect(self.root)['status'], 'blocked')
    def test_missing_builder_check_blocks(self):
        (self.root/'skills/brainstorming/builder-check-prompt.md').unlink()
        self.assertEqual(m.inspect(self.root)['status'], 'blocked')

    def test_visual_companion_required(self):
        # Look and interaction decisions go to the owner in the Visual Companion (runtime.md, v4.59).
        for name in ('visual-companion.md', 'scripts/start-server.sh', 'scripts/stop-server.sh'):
            self.assertIn(f'skills/brainstorming/{name}', m.required_paths())
        (self.root/'skills/brainstorming/scripts/start-server.sh').unlink()
        self.assertEqual(m.inspect(self.root)['status'], 'blocked')
    def test_versions_match(self):
        for p in ['.claude-plugin/plugin.json','.codex-plugin/plugin.json']: self.manifest(p, {'version':'6.4.1'})
        self.assertEqual(m.inspect(self.root)['status'],'files-present')
    def test_versions_disagree(self):
        self.manifest('.claude-plugin/plugin.json', {'version':'6.4.1'})
        self.manifest('.codex-plugin/plugin.json', {'version':'6.3.0'})
        self.assertEqual(m.inspect(self.root)['status'],'blocked')
    def test_execution_files_are_required(self):
        req = m.required_paths()
        for name in SDD_FILES:
            self.assertIn(f'skills/subagent-driven-development/{name}', req)
        (self.root/'skills/subagent-driven-development/scripts/review-package').unlink()
        self.assertEqual(m.inspect(self.root)['status'], 'blocked')
    def test_bad_manifest_blocks(self):
        self.manifest('plugin.json', [])
        self.assertEqual(m.inspect(self.root)['status'],'blocked')
