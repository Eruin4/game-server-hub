import copy
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('antislop', ROOT / 'tools/antislop.py')
antislop = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(antislop)
CONFIG = json.loads(antislop.DEFAULT_CONFIG.read_text())
FIXTURES = Path(__file__).with_name('fixtures')


class AntislopTests(unittest.TestCase):
    def scan_fixture(self, name):
        return antislop.scan_file(FIXTURES / name, FIXTURES, CONFIG)

    def test_each_rule_has_a_positive_fixture(self):
        for rule in CONFIG['rules']:
            with self.subTest(rule=rule['id']):
                files = list(FIXTURES.glob(rule['id'] + '.*'))
                self.assertEqual(len(files), 1)
                findings = self.scan_fixture(files[0].name)
                matching = [item for item in findings if item['rule'] == rule['id']]
                self.assertTrue(matching)
                self.assertEqual({item['rule'] for item in findings}, {rule['id']})
                self.assertEqual({item['severity'] for item in matching}, {rule['severity']})
                self.assertTrue(all(item['line'] > 0 for item in matching))

    def test_clean_fixtures_including_abstract_hook_and_license(self):
        for name in ('clean.yml', 'clean.py', 'clean.sh', 'license.yml'):
            with self.subTest(name=name):
                self.assertEqual(self.scan_fixture(name), [])

    def temporary_scan(self, source, name='compose.yml', config=None):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(source)
            return antislop.scan(Path(directory), config or CONFIG)

    def test_inline_and_preceding_ignore(self):
        for source in ('API_TOKEN: fake-only # antislop: ignore -- fixture\n',
                       '# antislop: ignore -- fixture\nAPI_TOKEN: fake-only\n'):
            with self.subTest(source=source):
                self.assertEqual(self.temporary_scan(source), [])

    def test_config_can_exclude_generated_vendor_and_custom_paths(self):
        for name in ('generated/file.yml', 'vendor/file.yml', 'tests/file.yml',
                     'nested/vendor/file.yml'):
            with self.subTest(name=name):
                self.assertEqual(self.temporary_scan('API_TOKEN: fake-only\n', name), [])
        self.assertEqual(self.temporary_scan('# @generated\nAPI_TOKEN: fake-only\n'), [])
        config = copy.deepcopy(CONFIG)
        config['exclude'].append('intentional.yml')
        self.assertEqual(self.temporary_scan('API_TOKEN: fake-only\n', 'intentional.yml', config), [])

    def test_secret_output_never_contains_value(self):
        source = 'API_TOKEN: fake-test-value-never-echo\n'
        findings = self.temporary_scan(source)
        self.assertEqual(findings[0]['line'], 1)
        self.assertEqual(findings[0]['kind'], 'token')
        self.assertEqual(findings[0]['message'], 'KIND=token')
        self.assertNotIn('fake-test-value-never-echo', json.dumps(findings))

    def test_secret_literal_in_environment_fallback_is_reported(self):
        findings = self.temporary_scan('API_TOKEN: "${API_TOKEN:-fake-test-only}"\n')
        self.assertEqual([item['rule'] for item in findings], ['hardcoded-secret'])
        self.assertNotIn('fake-test-only', json.dumps(findings))

    def test_python_literal_bindings_and_keywords(self):
        for source in ('api_token = "fake-only"\n', 'settings = {"api_token": "fake-only"}\n',
                       'connect(password="fake-only")\n'):
            with self.subTest(source=source):
                findings = self.temporary_scan(source, 'script.py')
                self.assertEqual([item['rule'] for item in findings], ['hardcoded-secret'])

    def test_multiline_dictionary_secret_has_literal_line_number(self):
        findings = self.temporary_scan('settings = {\n    "api_token": "fake-only"\n}\n', 'script.py')
        self.assertEqual(findings[0]['line'], 2)

    def test_python_reference_and_comparison_are_not_secret_literals(self):
        self.assertEqual(self.temporary_scan('secret_rule = rules["secret"]\nif token.type == 2:\n    launch()\n', 'script.py'), [])

    def test_stub_variants(self):
        for body in ('pass', '...', 'return None', 'return []', 'return {}', 'raise NotImplementedError("launch")'):
            with self.subTest(body=body):
                findings = self.temporary_scan('def launch():\n    ' + body + '\n', 'script.py')
                self.assertIn('stub-body', {item['rule'] for item in findings})

    def test_yaml_quoted_shell_quality_checks(self):
        for command, rule in [('launch || true', 'silent-fallback'), ('echo failed', 'generic-error')]:
            with self.subTest(command=command):
                findings = self.temporary_scan('command: "' + command + '"\n')
                self.assertIn(rule, {item['rule'] for item in findings})

    def test_python_silent_fallback_and_constant_dead_branch(self):
        source = 'def launch():\n    try:\n        run()\n    except RuntimeError:\n        return None\n'
        findings = self.temporary_scan(source, 'script.py')
        self.assertIn('silent-fallback', {item['rule'] for item in findings})
        findings = self.temporary_scan('if False:\n    run()\n', 'script.py')
        self.assertIn('dead-code', {item['rule'] for item in findings})

    def test_yaml_embedded_command_placeholder(self):
        findings = self.temporary_scan('command: echo "not implemented"\n')
        self.assertIn('stub-body', {item['rule'] for item in findings})

    def test_more_comment_hygiene_patterns(self):
        for comment, rule in [('SERVICES', 'comment-divider'), ('─── Header ───', 'comment-divider'),
                              ('End of function', 'comment-decoration'),
                              ('FIXME: validate the subnet', 'placeholder-marker'),
                              ('XXX: review configuration', 'placeholder-marker'),
                              ('1. Configure services', 'comment-step')]:
            with self.subTest(comment=comment):
                findings = self.temporary_scan('# ' + comment + '\nservices: {}\n')
                self.assertIn(rule, {item['rule'] for item in findings})

    def test_rules_can_be_tuned_without_code_changes(self):
        config = copy.deepcopy(CONFIG)
        rule = next(item for item in config['rules'] if item['id'] == 'comment-label')
        rule['patterns'] = ['^custom empty label$']
        rule['severity'] = 'error'
        findings = self.temporary_scan('# Custom empty label\nservices: {}\n', config=config)
        self.assertEqual(findings[0]['rule'], 'comment-label')
        self.assertEqual(findings[0]['severity'], 'error')
        rule['enabled'] = False
        self.assertEqual(self.temporary_scan('# Custom empty label\n', config=config), [])

    def test_symlink_sources_are_not_read(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'linked.yml').symlink_to(FIXTURES / 'hardcoded-secret.yml')
            self.assertEqual(antislop.scan(root, CONFIG), [])

    def run_cli(self, path, *options):
        return subprocess.run([sys.executable, str(ROOT / 'tools/antislop.py'), str(path), *options],
                              capture_output=True, text=True, check=False)

    def test_cli_exit_codes_text_json_and_redaction(self):
        cases = [('clean.yml', 0), ('comment-step.yml', 0), ('stub-body.py', 1),
                 ('hardcoded-secret.yml', 1)]
        with tempfile.TemporaryDirectory() as directory:
            for name, status in cases:
                with self.subTest(name=name):
                    path = Path(directory) / name
                    path.write_text((FIXTURES / name).read_text())
                    result = self.run_cli(path, '--json')
                    self.assertEqual(result.returncode, status, result.stderr)
                    self.assertIsInstance(json.loads(result.stdout), list)
                    text = self.run_cli(path)
                    self.assertEqual(text.returncode, status)
                    if name == 'hardcoded-secret.yml':
                        self.assertEqual(text.stdout, name + ':2:hardcoded-secret:KIND=token\n')
                        self.assertNotIn('fake-fixture-token-not-a-real-credential', result.stdout + text.stdout)

    def test_cli_reports_scan_failure_without_source(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'broken.py'
            path.write_text('password = "fake-unclosed-value\n')
            result = self.run_cli(path, '--json')
            self.assertEqual(result.returncode, 2)
            self.assertNotIn('fake-unclosed-value', result.stdout + result.stderr)
            self.assertEqual(self.run_cli(Path(directory) / 'missing').returncode, 2)


if __name__ == '__main__':
    unittest.main()
