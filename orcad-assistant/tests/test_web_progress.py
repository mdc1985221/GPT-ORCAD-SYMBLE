import base64
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import web_app


class WebProgressTests(unittest.TestCase):
    def test_new_project_keeps_saved_draft_after_restart(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(web_app, 'STATE', Path(folder)):
            workspace = web_app.Workspace()
            with self.assertRaisesRegex(ValueError, '暂无已保存'):
                workspace.action({'action': 'resume'})
            before = workspace.action({'action': 'demo'})['project']
            self.assertTrue(before['pins'])
            self.assertFalse(workspace.action({'action': 'new'})['project']['pins'])
            restarted = web_app.Workspace()
            after = restarted.action({'action': 'resume'})['project']
            self.assertEqual(after['pins'], before['pins'])

    def test_pdf_package_choice_reuses_upload_and_filters_pins(self):
        import fitz

        with fitz.open() as document:
            for section, signal in [('1.3.1. CSP', 'VDD'), ('1.3.2. PLCC', 'VSS')]:
                page = document.new_page()
                page.insert_text((40, 50), f'{section}\nPin Descriptions\n1 {signal} Power')
            pdf = document.tobytes()
        with tempfile.TemporaryDirectory() as folder, patch.object(web_app, 'STATE', Path(folder)), patch.object(
            web_app.threading, 'Thread', side_effect=lambda target, daemon: SimpleNamespace(start=target)
        ):
            workspace = web_app.Workspace()
            workspace.action({'action': 'demo'})
            previous = workspace.project
            uploaded = workspace.action(dict(action='import', name='variants.pdf', content=base64.b64encode(pdf).decode()))
            pending = uploaded['import_package']
            self.assertEqual(pending['options'], [dict(name='CSP', page=1), dict(name='PLCC', page=2)])
            self.assertIs(workspace.project, previous)
            with self.assertRaisesRegex(ValueError, '封装选项已变化'):
                workspace.action(dict(action='import-package', id='stale', package='PLCC'))
            result = workspace.action(dict(action='import-package', id=pending['id'], package='PLCC'))
            self.assertFalse(result['job']['error'])
            self.assertEqual(result['project']['selected_package'], 'PLCC')
            self.assertEqual([(p['name'], p['page']) for p in result['project']['pins']], [('VSS', 2)])
            self.assertIsNone(result['project']['pcb']['spec'])
            self.assertIn('PLCC', result['project']['pcb']['needs'][0])
            self.assertIsNone(result['import_package'])
            self.assertEqual(len(list((Path(folder) / 'imports').iterdir())), 1)

    def run_job(self, kind, work):
        workspace = web_app.Workspace()
        with patch.object(workspace, 'save'), patch.object(web_app.core, 'atomic_json'), patch.object(
            web_app.threading, 'Thread', side_effect=lambda target, daemon: SimpleNamespace(start=target)
        ):
            workspace.start(work, kind=kind)
        return workspace.job

    def test_import_completion_is_waiting_for_generation(self):
        job = self.run_job('import', lambda progress: None)
        self.assertEqual(job['progress'], 0)
        self.assertIn('待生成', job['message'])
        self.assertFalse(job['busy'])

    def test_only_successful_generation_reaches_100(self):
        job = self.run_job('build', lambda progress: progress('正在验证'))
        self.assertEqual(job['progress'], 100)
        self.assertEqual(job['message'], '生成并验证完成')

    def test_generation_failure_does_not_reach_100(self):
        def fail(progress):
            raise ValueError('验证失败')
        job = self.run_job('build', fail)
        self.assertEqual(job['progress'], 0)
        self.assertEqual(job['error'], '验证失败')

    def test_wrapped_missing_dependency_has_recovery_and_keeps_diagnostics_local(self):
        def fail(progress):
            try:
                raise ModuleNotFoundError("No module named 'olefile'", name='olefile')
            except ModuleNotFoundError as cause:
                raise RuntimeError('生成失败\n诊断文件：private-build-directory') from cause

        workspace = web_app.Workspace()
        with patch.object(web_app.core, 'atomic_json') as log, patch.object(
            web_app.threading, 'Thread', side_effect=lambda target, daemon: SimpleNamespace(start=target)
        ):
            workspace.start(fail, kind='build', retry_action='build-all')
        self.assertEqual(workspace.job['error'], '缺少 Python 依赖 olefile')
        self.assertEqual(workspace.job['failure']['retry_action'], 'build-all')
        self.assertIn('继续上次', workspace.job['failure']['recovery'])
        self.assertNotIn('private-build-directory', str(workspace.job))
        self.assertIn('private-build-directory', log.call_args.args[1]['traceback'])

    def test_new_project_clears_previous_completion(self):
        workspace = web_app.Workspace()
        workspace.job.update(progress=100, message='生成并验证完成')
        with patch.object(workspace, 'save'):
            workspace.action({'action': 'new'})
        self.assertEqual(workspace.job['progress'], 0)
        self.assertEqual(workspace.job['message'], '准备就绪')

    def test_pin_csv_recovery_uses_only_the_current_failed_pdf(self):
        import fitz

        def upload(name, raw, **options):
            return workspace.action(dict(action='import', name=name,
                                         content=base64.b64encode(raw).decode('ascii'), **options))

        with fitz.open() as document:
            document.new_page().insert_text((36, 48), 'Synthetic passive datasheet')
            pdf = document.tobytes()
        with tempfile.TemporaryDirectory() as folder, patch.object(web_app, 'STATE', Path(folder)), patch.object(
            web_app.threading, 'Thread', side_effect=lambda target, daemon: SimpleNamespace(start=target)
        ):
            workspace = web_app.Workspace()
            workspace.action({'action': 'demo'})
            previous = workspace.project
            first = upload('FIRST.pdf', pdf)['import_recovery']
            second = upload('CURRENT.pdf', pdf)['import_recovery']
            self.assertIs(workspace.project, previous)
            pins = b'pin,name,type\n1,ONE,PASS\n2,TWO,PASS\n'
            with self.assertRaisesRegex(ValueError, 'PDF 已变化'):
                upload('pins.csv', pins, pin_pdf_id=first['id'])
            failed = upload('pins.csv', b'pin,name,type\n1,,PASS\n', pin_pdf_id=second['id'])
            self.assertTrue(failed['job']['error'])
            self.assertEqual(failed['import_recovery'], second)
            self.assertIs(workspace.project, previous)
            recovered = upload('pins.csv', pins, pin_pdf_id=second['id'])
            project = recovered['project']
            self.assertEqual(project['device'], 'CURRENT')
            self.assertEqual([pin['id'] for pin in project['pins']], ['1', '2'])
            self.assertIsNone(recovered['import_recovery'])
            self.assertFalse(project.get('pcb', {}).get('spec'))
            records = workspace.datasheets.list(project)
            self.assertEqual([record['name'] for record in records], ['CURRENT.pdf'])
            self.assertEqual(workspace.datasheets.pdf(records[0]['sha256']), pdf)
