import base64
import io
import json
from pathlib import Path
import tempfile
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import fitz
import web_app
import pdf_ai
import ai_package_geometry


class PdfAiTests(unittest.TestCase):
    def test_reviewed_order_code_locks_ai_package_and_rejects_wrong_pin_count(self):
        import hashlib
        import reviewed_ic

        raw = b'%PDF-test'
        digest = hashlib.sha256(raw).hexdigest()
        rule = reviewed_ic.IMPORT_REQUIREMENTS[reviewed_ic.ULN2803AT_SHA256]
        wrong_count = dict(status='ok', device='ULN2803AT', package='TSSOP-20', pin_count=18,
                           dimensions=[], pins=[
                               dict(id=str(n), name='TEST', electrical_type='IN', page=2, evidence='fixture')
                               for n in range(1, 19)])
        with tempfile.TemporaryDirectory() as folder, patch.dict(reviewed_ic.IMPORT_REQUIREMENTS, {digest: rule}), \
             patch.object(pdf_ai, '_read_document', return_value=(wrong_count, 12)) as read:
            path = Path(folder) / 'renamed.pdf'
            path.write_bytes(raw)
            with self.assertRaisesRegex(ValueError, '第 11 页'):
                pdf_ai.extract(path, 'fixture-token', 'fixture-model', package='SOP-18')
            read.assert_not_called()
            with self.assertRaisesRegex(ValueError, '引脚表不完整'):
                pdf_ai.extract(path, 'fixture-token', 'fixture-model')
            self.assertIn('User-selected package: TSSOP-20', read.call_args.args[1])

    def test_saved_tpower_project_requires_exposed_pad_and_review(self):
        import assistant_core as core
        from reviewed_ic import TPOWER_TP4056_SHA256

        project = core.new_project()
        project['sources'] = [dict(path='renamed.pdf', sha256=TPOWER_TP4056_SHA256)]
        def finding():
            return next(issue for issue in core.issues(project)
                        if issue['key'].startswith('datasheet-preflight:'))
        self.assertTrue(finding()['blocking'])
        project['pins'] = [dict(id='EP', name='EP', type='PASS', side='BOT')]
        issue = finding()
        self.assertFalse(issue['blocking'])
        project['reviewed'].append(issue['key'])
        project['pins'][0]['type'] = 'GND'
        self.assertNotEqual(finding()['key'], issue['key'])

    def test_sparse_drawings_use_ocr_and_keep_native_text(self):
        with fitz.open() as document:
            page = document.new_page()
            title = 'Manufacturer and part number for PCB drawing'
            page.insert_text((50, 50), title)
            for x in range(25):
                page.draw_line((x + 10, 60), (x + 10, 100))
            raw = document.tobytes()
        with patch.object(pdf_ai.sys, 'platform', 'win32'), \
             patch.object(pdf_ai, '_ocr_pdf_pages', return_value={0: 'Pin 1 IN'}) as ocr:
            count, extracted = pdf_ai._pdf_text(raw)
        self.assertEqual(ocr.call_args.args[1], [0])
        self.assertEqual(count, 1)
        self.assertIn(f'PDF 第 1 页 · OCR ---\n{title}\nPin 1 IN', extracted)

    def test_long_pdf_prioritizes_application_and_package_over_adjacent_pages(self):
        with fitz.open() as document:
            for number in range(30):
                page = document.new_page(width=1000, height=2000)
                heading = {12: 'Application circuit', 26: 'Packaging Mechanical'}.get(number, 'Reference')
                page.insert_text((10, 10), heading + '\n' + ('x' * 100 + '\n') * 110, fontsize=8)
            count, text = pdf_ai._pdf_text(document.tobytes())
        self.assertEqual(count, 30)
        self.assertIn('PDF 第 13 页 ---\nApplication circuit', text)
        self.assertIn('PDF 第 27 页 ---\nPackaging Mechanical', text)
        self.assertLessEqual(len(text), 240_000)

    def test_scanned_pages_keep_page_numbers_and_ocr_source(self):
        with fitz.open() as document:
            document.new_page().insert_text((50, 50), 'Native text')
            page = document.new_page()
            image = document[0].get_pixmap()
            page.insert_image(page.rect, pixmap=image)
            raw = document.tobytes()
        with patch.object(pdf_ai, '_ocr_pdf_pages', return_value={1: 'Pin 1 IN'}) as ocr:
            count, extracted = pdf_ai._pdf_text(raw)
        self.assertEqual(ocr.call_args.args[1], [1])
        self.assertEqual(count, 2)
        self.assertIn('PDF 第 1 页 ---\nNative text', extracted)
        self.assertIn('PDF 第 2 页 · OCR ---\nPin 1 IN', extracted)

    @unittest.skipUnless(sys.platform == 'win32', 'Requires Windows DPAPI')
    def test_windows_encrypted_settings_restore_in_new_workspace(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(web_app,'STATE',Path(folder)):
            settings = Path(folder)/'ai-settings.dpapi'
            configured = web_app.Workspace(ai_settings_path=settings)
            configured.action(dict(action='pdf-ai-config',provider='deepseek',model='deepseek-chat',
                                   key='persistence-fixture-key'))
            self.assertNotIn(b'persistence-fixture-key', settings.read_bytes())
            restarted = web_app.Workspace(ai_settings_path=settings)
            self.assertEqual(restarted.ai_api_key, 'persistence-fixture-key')
            state = restarted.view()['pdf_ai']
            self.assertEqual(state['provider'], 'deepseek')
            self.assertTrue(state['configured'])
            self.assertTrue(state['saved'])
            self.assertNotIn('persistence-fixture-key',json.dumps(state))
            encrypted = settings.read_bytes()
            with patch.object(pdf_ai, 'test_connection') as verify:
                restarted.action(dict(action='pdf-ai-test', provider='deepseek', key=''))
            self.assertEqual(verify.call_args.args[0], 'persistence-fixture-key')
            self.assertEqual(settings.read_bytes(), encrypted)
            with self.assertRaises(ValueError):
                restarted.action(dict(action='pdf-ai-config', provider='deepseek',
                                      base='https://example.com/v1', key=''))
            self.assertEqual(settings.read_bytes(), encrypted)

    def test_structured_dimensions_enable_a_reviewable_pcb_and_step_candidate(self):
        project = dict(device='TEST', pins=[dict(id='A1'),dict(id='A2'),dict(id='B1')], pcb=dict(spec=None))
        geometry = dict(body=[2000,2000], height_max=[900], height_nominal=[800],
                        pitch=[500,500], bga_center=[0,0], ball_dia=[240],
                        ball_height=[180], pad_dia=[200])
        result = dict(package='BGA3', page_count=2, lands=[], terminals=[], geometry=[
            dict(field=field, values=values, unit='um', page=2, evidence='Dimension table')
            for field, values in geometry.items()])
        ai_package_geometry.apply_candidate(project, result)
        pcb = project['pcb']
        self.assertEqual(pcb['spec']['body'], [2,2])
        self.assertEqual(pcb['spec']['missing'], ['B2'])
        self.assertFalse(pcb['confirmed'])
        self.assertEqual(project['model3d']['total_height'], .8)
        self.assertFalse(project['model3d']['confirmed'])
        self.assertTrue(any(entry['kind']=='preset' for entry in pcb['spec']['evidence']))

    def test_ai_land_contours_require_page_evidence_and_match_pin_ids(self):
        project=dict(device='TEST',pins=[dict(id='1'),dict(id='2')],pcb=dict(review_method='datasheet_candidate',
            spec=dict(kind='polygon_smd',revision=1,name='TEST',family='leadless',body=[2,1],
                      height_max=1,pads=[],sources=[],notes=[],terminal_profile={'contours':[]})))
        land=lambda ident,x:dict(id=ident,center=[x,0],
            copper=[[[x-.2,-.15],[x+.2,-.15],[x+.2,.15],[x-.2,.15]]],
            mask=[],paste=[],page=1,evidence='Recommended copper land')
        result=dict(page_count=1,package='TEST',geometry=[],lands=[land('1',-.5),land('2',.5)],terminals=[])
        ai_package_geometry.apply_candidate(project,result)
        self.assertEqual({pad['id'] for pad in project['pcb']['spec']['pads']},{'1','2'})
        self.assertFalse(project['pcb']['confirmed'])
        project['pcb']['spec']['name']='TEST2'
        project['pcb']['review_method']='datasheet_candidate'
        result['lands'][0]['page']=0
        ai_package_geometry.apply_candidate(project,result)
        self.assertTrue(any('PCB 焊盘缺少' in note for note in project['pcb']['notes']))

    def test_final_review_includes_native_readback_and_is_stored_after_build(self):
        with fitz.open() as doc:
            doc.new_page()
            raw=doc.tobytes()
        with tempfile.TemporaryDirectory() as folder, patch.object(web_app,'STATE',Path(folder)), patch.object(
            web_app.threading,'Thread',side_effect=lambda target,daemon:SimpleNamespace(start=target)
        ), patch.object(web_app.core,'issues',return_value=[]), patch.object(
            web_app.pcb_workflow,'check',side_effect=lambda project:project['pcb']['spec']), patch.object(
            web_app.pcb_workflow,'prepare_build_spec',side_effect=lambda spec:spec), patch.object(
            pdf_ai,'review',return_value=[dict(page=1,result='match',field='PCB check',
            current='PASS',documented='PASS',evidence='Package drawing')]) as review, patch.object(
            web_app.pcb_workflow,'build',return_value=dict(report=dict(status='PASS',pcb=dict(status='PASS',pins=8)),
                directory='fixture',archive='fixture.zip',library_item='fixture-id')
        ), patch.object(web_app.library_manager.Library,'add',return_value=dict(id='fixture-id')):
            work=web_app.Workspace()
            work.action(dict(action='pdf-ai-config',provider='openai',key='fixture-token'))
            path=Path(folder)/'fixture.pdf';path.write_bytes(raw)
            project=core_project=dict(version=1,device='FIXTURE',footprint='FIXTURE',profile='generic',
                pitch=10,expected_count=1,sources=[dict(path=str(path),sha256='fixture')],
                pins=[dict(id='1',name='IN',type='IN',side='LEFT',group='',part='A')],
                parts={'A':'Main'},reviewed=[],generated=None,
                pcb=dict(confirmed=True,spec=dict(kind='polygon_smd',name='FIXTURE',body=[1,1],
                    height_max=1, pads=[dict(id='1',role='electrical',xy=[0,0],copper=[[[0,0],[.1,0],[0,.1]]],
                        mask=[[[0,0],[.1,0],[0,.1]]],paste=[[[0,0],[.1,0],[0,.1]]])],needs=[])))
            work.project=project
            digest=work.datasheets.attach(work.project,raw,'fixture.pdf')
            result=work.action(dict(action='build-all',final_pdf_review=dict(sha256=digest,
                base=work.ai_base)))
            self.assertFalse(result['job']['busy'])
            review.assert_called_once()
            self.assertEqual(work.project['ai_pdf_review']['findings'][0]['result'],'match')
            reviewed_values=review.call_args.args[1]
            self.assertIn('local_readback',reviewed_values)

    def test_ai_package_selection_reuses_uploaded_pdf(self):
        with fitz.open() as doc:
            doc.new_page()
            doc.new_page()
            raw = doc.tobytes()
        ambiguous = dict(status='ambiguous_package', packages=[
            dict(name='WSON8', page=1), dict(name='TFBGA24', page=2),
            dict(name='wson8', page=2), dict(name='Invalid', page=9)])
        selected = dict(status='ok', device='TEST', package='WSON8', pin_count=1,
                        pins=[dict(id='1', name='IN', electrical_type='IN', page=1, evidence='1 IN')],
                        dimensions=[])
        with tempfile.TemporaryDirectory() as folder, patch.object(web_app, 'STATE', Path(folder)), patch.object(
            web_app.threading, 'Thread', side_effect=lambda target, daemon: SimpleNamespace(start=target)
        ), patch.object(pdf_ai, '_read_document', side_effect=[(ambiguous, 2), (selected, 2)]) as read:
            work = web_app.Workspace()
            work.action(dict(action='pdf-ai-config', key='fixture-token'))
            original = work.project
            result = work.action(dict(action='upload-pdf-ai', name='fixture.pdf',
                                      content=base64.b64encode(raw).decode(), send_pdf=True))
            pending = result['import_package']
            self.assertEqual(pending['options'], ambiguous['packages'][:2])
            self.assertFalse(result['job']['error'])
            self.assertIs(work.project, original)
            request = dict(action='select-pdf-ai-package', id=pending['id'], send_pdf=True)
            with self.assertRaisesRegex(ValueError, '选项已变化'):
                work.action(dict(request, package='OTHER'))
            result = work.action(dict(request, package='WSON8'))
            self.assertIsNone(result['import_package'])
            self.assertEqual(result['project']['selected_package'], 'WSON8')
            self.assertEqual(result['project']['pins'][0]['id'], '1')
            self.assertEqual([call.args[0] for call in read.call_args_list], [raw, raw])
            self.assertIn('User-selected package: WSON8', read.call_args.args[1])

    def test_provider_connection_uses_provider_specific_protocol(self):
        with patch.object(pdf_ai,'urlopen') as open_request:
            open_request.return_value.__enter__.return_value=io.StringIO(json.dumps(
                dict(choices=[dict(message=dict(content='OK'))])))
            pdf_ai.test_connection('fixture-token','deepseek-chat',
                                   'https://api.deepseek.com/','deepseek')
            request=open_request.call_args.args[0]
            self.assertEqual(request.full_url,'https://api.deepseek.com/chat/completions')
            self.assertEqual(request.get_header('Authorization'),'Bearer fixture-token')
            self.assertEqual(json.loads(request.data)['model'],'deepseek-chat')
        with patch.object(pdf_ai,'urlopen') as open_request:
            open_request.return_value.__enter__.return_value=io.StringIO(json.dumps(
                dict(content=[dict(type='text',text='OK')])))
            pdf_ai.test_connection('fixture-token','claude-sonnet-4-5',
                                   'https://api.anthropic.com/v1/','anthropic')
            request=open_request.call_args.args[0]
            self.assertEqual(request.full_url,'https://api.anthropic.com/v1/messages')
            self.assertEqual(request.get_header('X-api-key'),'fixture-token')
            self.assertEqual(request.get_header('Anthropic-version'),'2023-06-01')

    def test_deepseek_provider_selection_uses_standard_preset(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(web_app, 'STATE', Path(folder)):
            work=web_app.Workspace()
            with patch.object(pdf_ai,'test_connection') as connect:
                state=work.action(dict(action='pdf-ai-test',provider='deepseek',
                    key='fixture-token',base='https://api.deepseek.com',model='deepseek-chat'))
            connect.assert_called_once_with('fixture-token','deepseek-chat',
                                            'https://api.deepseek.com/','deepseek')
            self.assertEqual(state['pdf_ai']['provider'],'deepseek')
            self.assertEqual(state['pdf_ai']['base'],'https://api.deepseek.com/')
            self.assertNotIn('fixture-token',json.dumps(state))

    def test_new_provider_requires_its_own_key(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(web_app, 'STATE', Path(folder)):
            work = web_app.Workspace()
            work.action(dict(action='pdf-ai-config', key='first-provider'))
            with self.assertRaisesRegex(ValueError, '对应的 API 密钥'):
                work.action(dict(action='pdf-ai-config', base='https://example.com/v1'))
            with self.assertRaisesRegex(ValueError, 'HTTPS'):
                work.action(dict(action='pdf-ai-config', base='http://example.com/v1', key='second-provider'))
            with patch.object(pdf_ai, 'test_connection') as connection:
                work.action(dict(action='pdf-ai-test', base='https://example.com/v1', key='second-provider'))
                connection.assert_called_once_with('second-provider', pdf_ai.DEFAULT_MODEL, 'https://example.com/v1/', 'openai')
            self.assertNotIn('second-provider', json.dumps(work.view()))

    def test_review_rejects_invalid_physical_page(self):
        result = dict(findings=[dict(field='Body height', current='1.0 mm', documented='0.8 mm',
                                     result='difference', page=2, evidence='height 0.8 mm')])
        with patch.object(pdf_ai, '_read_document', return_value=(result, 1)):
            with self.assertRaisesRegex(ValueError, '页码'):
                pdf_ai.review(b'', {}, 'fixture-token', pdf_ai.DEFAULT_MODEL)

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

    def test_deepseek_uses_chat_completions_with_pdf_page_text(self):
        with fitz.open() as doc:
            page=doc.new_page()
            page.insert_text((40, 50), '1 IN\n2 OUT\nBody height 0.8 mm')
            raw=doc.tobytes()
        output = dict(status='ok',device='DEEPSEEK_FIXTURE',package='DFN2',pin_count=2,pins=[
            dict(id='1',name='IN',electrical_type='IN',page=1,evidence='1 IN'),
            dict(id='2',name='OUT',electrical_type='OUT',page=1,evidence='2 OUT')],
            dimensions=[dict(field='Height',value_with_unit='0.8 mm',page=1)])
        def response(request, timeout):
            self.assertEqual(request.full_url,'https://api.deepseek.com/chat/completions')
            self.assertEqual(request.get_header('Authorization'),'Bearer fixture-token')
            payload=json.loads(request.data)
            self.assertEqual(payload['model'],'deepseek-chat')
            self.assertEqual(payload['response_format'],dict(type='json_object'))
            self.assertIn('PDF 第 1 页',payload['messages'][1]['content'])
            return io.StringIO(json.dumps(dict(choices=[dict(message=dict(content=json.dumps(output)))])))
        with tempfile.TemporaryDirectory() as folder, patch.object(pdf_ai,'urlopen',side_effect=response):
            path=Path(folder)/'fixture.pdf';path.write_bytes(raw)
            result=pdf_ai.extract(path,'fixture-token','deepseek-chat',api_base='https://api.deepseek.com/',provider='deepseek')
        self.assertEqual(result['device'],'DEEPSEEK_FIXTURE')

    def test_anthropic_uses_native_pdf_document_block(self):
        with fitz.open() as doc:
            doc.new_page().insert_text((40, 50),'fixture')
            raw=doc.tobytes()
        output=dict(status='ok',device='ANTHROPIC_FIXTURE',package='PKG',pin_count=1,pins=[
            dict(id='1',name='IN',electrical_type='IN',page=1,evidence='1 IN')],dimensions=[])
        def response(request, timeout):
            self.assertEqual(request.full_url,'https://api.anthropic.com/v1/messages')
            self.assertEqual(request.get_header('X-api-key'),'fixture-token')
            payload=json.loads(request.data)
            self.assertEqual(payload['messages'][0]['content'][0]['type'],'document')
            return io.StringIO(json.dumps(dict(content=[dict(type='text',text=json.dumps(output))])))
        with patch.object(pdf_ai,'urlopen',side_effect=response):
            result, pages=pdf_ai._read_document(raw,'return schema',pdf_ai._SCHEMA,'fixture-token',
                'claude-sonnet-4-5','https://api.anthropic.com/v1/','anthropic')
        self.assertEqual((result['device'],pages),('ANTHROPIC_FIXTURE',1))
