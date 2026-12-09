import base64
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import fitz
import web_app
import pdf_ai


class PdfAiTests(unittest.TestCase):
    def test_recovery_sends_only_the_confirmed_pdf_and_preserves_review(self):
        with fitz.open() as doc:
            doc.new_page().insert_text((40, 50), 'Synthetic fixture without a local pin table')
            pdf = doc.tobytes()
        output = dict(status='ok', device='AI_FIXTURE', package='TEST', pin_count=2, pins=[
            dict(id='1', name='IN', electrical_type='IN', page=1, evidence='1 IN'),
            dict(id='2', name='OUT', electrical_type='UNKNOWN', page=1, evidence='2 OUT'),
        ], dimensions=[dict(field='Width', value_with_unit='2.0 mm', page=1)])

        def response(request, timeout):
            self.assertEqual(timeout, 120)
            self.assertEqual(request.full_url, 'https://api.openai.com/v1/responses')
            data = json.loads(request.data)
            self.assertFalse(data['store'])
            content = data['input'][0]['content'][0]
            self.assertEqual(base64.b64decode(content['file_data'].split(',')[1]), pdf)
            return io.StringIO(json.dumps(dict(status='completed', output=[
                dict(type='message', content=[dict(type='output_text', text=json.dumps(output))]),
            ])))

        with tempfile.TemporaryDirectory() as folder, patch.object(web_app, 'STATE', Path(folder)), patch.object(
            web_app.threading, 'Thread', side_effect=lambda target, daemon: SimpleNamespace(start=target)
        ), patch.object(pdf_ai, 'urlopen', side_effect=response) as remote:
            work = web_app.Workspace()
            work.action(dict(action='demo'))
            original = work.project
            work.action(dict(action='pdf-ai-config', key='fixture-token'))
            pending = work.action(dict(action='import', name='fixture.pdf', content=base64.b64encode(pdf).decode()))
            ident = pending['import_recovery']['id']
            remote.assert_not_called()
            with self.assertRaisesRegex(ValueError, '确认发送'):
                work.action(dict(action='import-pdf-ai', id=ident))
            output['pins'][1]['id'] = '1'
            result = work.action(dict(action='import-pdf-ai', id=ident, send_pdf=True))
            self.assertTrue(result['job']['error'])
            self.assertEqual(result['import_recovery']['id'], ident)
            self.assertIs(work.project, original)
            output['pins'][1]['id'] = '2'
            result = work.action(dict(action='import-pdf-ai', id=ident, send_pdf=True))
            self.assertFalse(result['job']['error'])
            self.assertIsNone(result['import_recovery'])
            self.assertEqual(result['project']['device'], 'AI_FIXTURE')
            self.assertEqual({pin['id']: pin['page'] for pin in result['project']['pins']}, {'1': 1, '2': 1})
            self.assertTrue(any(issue['key'] == 'type:2' and issue['blocking'] for issue in result['issues']))
            self.assertTrue(any(issue['key'].startswith('ai-extraction:') for issue in result['issues']))
            self.assertIn('Width 2.0 mm', '\n'.join(result['project']['pcb']['notes']))
            self.assertFalse(result['project']['pcb']['confirmed'])
            self.assertNotIn('fixture-token', json.dumps(result))
            self.assertNotIn('fixture-token', (Path(folder) / 'last-session.json').read_text(encoding='utf8'))
