"""Sugestão localizada de extração somente em edições integradas."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from isolated_profile import isolate_preferences
from baliza import hook_runtime, placement, preference, review, structure
from baliza.__main__ import main
from baliza.git_scope import git
from baliza.portable import Project


def router(count=18):
    template = """    if route == 'private{}' and method == 'GET':
        value = read()
        if not value:
            raise LookupError()
        write(value)
        record(value)
        update(value)
        refresh()
        count = 1
        return count
"""
    return 'def dispatch(route, method):\n' + ''.join(template.format(i) for i in range(count))


class DispatchHint(unittest.TestCase):
    def setUp(self):
        isolate_preferences(self)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.source = self.root / 'api.py'
        self.source.write_bytes(b'# start\n')
        git(self.root, 'init', '-q', '--template=')
        git(self.root, 'config', 'core.autocrlf', 'false')
        self.commit()

    def commit(self):
        git(self.root, 'add', 'api.py')
        git(self.root, '-c', 'core.hooksPath=unused', '-c', 'user.name=Test',
            '-c', 'user.email=test@example.invalid', '-c', 'commit.gpgsign=false', 'commit', '-qm', 'base')
        self.ref = git(self.root, 'rev-parse', 'HEAD').decode().strip()

    def integrate(self):
        preference.update(self.root, answer='sim')
        with redirect_stdout(StringIO()):
            self.assertEqual(main(['--root', str(self.root), 'integrate', '--auto', '--apply']), 0)

    def hints(self, source, *, editing=True):
        self.source.write_bytes(source.encode())
        project = Project(self.root, persist=False)
        rows, partial = review.changed(project, {'api.py'}, self.ref, editing=editing)
        self.assertFalse(partial)
        return [r for r in review.hints(rows) if r.get('dispatch')]

    def test_single_hint_uses_actual_branch_lines_and_ignores_line_shifts(self):
        self.integrate()
        with patch.object(placement, 'language', return_value='en'):
            row, = self.hints(router())
            self.assertIn('dispatch() handles 18 cases for route', row['note'])
            self.assertIn('172–181', row['note'])
            self.assertNotIn('private', row['note'])
            self.assertEqual(row['severity'], 'aviso')
            self.assertLessEqual(len(hook_runtime.describe([row]).encode()), 300)
            event = dict(session_id='edit')
            self.assertTrue(hook_runtime.edit_changes(self.root, self.ref, event, [row]))
            later = self.hints('# moved\n' + router(19))
            self.assertEqual(hook_runtime.edit_changes(self.root, self.ref, event, later), [])
            generic = dict(row, dispatch=False, note='complexidade estimada')
            self.assertEqual(hook_runtime.edit_changes(self.root, self.ref, event, [generic]), [])
            self.assertEqual(self.hints(router(), editing=False), [])

    def test_unregistered_or_disabled_integration_stays_generic(self):
        self.assertEqual(self.hints(router()), [])
        preference.update(self.root, answer='sim')
        self.assertEqual(self.hints(router()), [])
        self.integrate()
        preference.update(self.root, answer='não')
        self.assertEqual(self.hints(router()), [])

    def test_no_new_hint_for_old_function_padding_delegate_or_decrease(self):
        self.integrate()
        self.source.write_bytes(router().encode())
        self.commit()
        self.assertFalse(self.hints('# move\n' + router()))
        self.assertFalse(self.hints(router(17)))
        self.assertFalse(self.hints(router() + '    if route == "proxy": return delegate()\n'))
        self.assertTrue(self.hints(router(19)))

    def test_delegates_generated_duplicates_and_ambiguous_selectors(self):
        self.integrate()
        delegates = 'def dispatch(route):\n' + ''.join(
            f'    if route == {i}:\n        return forward({i})\n' for i in range(40))
        self.assertFalse(self.hints(delegates))
        self.assertFalse(self.hints('# @generated\n'+router()))
        self.assertFalse(self.hints(router()+'def dispatch(route): pass\n'))
        self.assertFalse(structure._inline_cases(router().replace(' and ', ' or '), 'dispatch'))

    def test_priorities_preserve_errors_and_validation(self):
        self.integrate()
        row, = self.hints(router())
        size = dict(path='api.py', rule='tamanho', severity='aviso', note='720 linhas')
        dense = dict(row, rule='codigo_compactado', dispatch=False)
        self.assertIn('[complexidade]', hook_runtime.describe([size, dense, row]))
        self.assertIn('[codigo_compactado]', hook_runtime.describe([size, dense]))
        for higher in [dict(size, rule='lacuna_teste', category='validation'),
                       dict(size, rule='teto_linhas', severity='erro')]:
            message = hook_runtime.describe([row, higher])
            self.assertIn(higher['rule'], message)
            self.assertNotIn('complexidade', message)
