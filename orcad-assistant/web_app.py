"""Local HTML workspace; existing Python extraction/build engine is shared."""
import base64
import copy
import hashlib
import json
import os
import re
import secrets
import socket
import sys
import threading
import traceback
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import assistant_core as core
import build_pipeline
import pcb_workflow
import footprint_pipeline
import library_manager
import history_catalog
import datasheet_archive
import design_brief
import model3d_pipeline
import pdf_ai
import ai_package_geometry
import pdf_ai_settings
from urllib.parse import urlsplit, parse_qs, quote

BASE = Path(__file__).parent
STATE = BASE / 'workspace'
HISTORY_BASE = BASE.parent


def workspace_id():
    # The public health probe does not need to disclose the local directory.
    return hashlib.sha256(os.path.normcase(str(STATE.resolve())).encode('utf-8')).hexdigest()


def build_failure(error, retry_action):
    cause = error
    while not isinstance(cause, ModuleNotFoundError) and cause.__cause__ is not None:
        cause = cause.__cause__
    if isinstance(cause, ModuleNotFoundError) and cause.name:
        title = f'缺少 Python 依赖 {cause.name}'
        if getattr(sys, 'frozen', False):
            recovery = '请重新安装完整的打包版。重启后可通过「继续上次」恢复项目。'
        else:
            recovery = ('请在启动服务的 Python 环境安装项目依赖（python -m pip install -r requirements.txt）。'
                        '如需重启服务，打开网页后先点「继续上次」。')
        return dict(title=title, reason='', recovery=recovery, retry_action=retry_action)
    reason = str(error).strip().partition('\n')[0] or '请查看本地诊断日志。'
    return dict(title='生成未完成', reason=reason,
                recovery='根据原因核对项目参数或本机 Cadence 环境，修正后可再试。',
                retry_action=retry_action)


class Workspace:
    def __init__(self, ai_settings_path=None):
        self.project = core.new_project()
        self.env = core.DEFAULT_ENV.copy()
        if (STATE / 'environment.json').exists():
            self.env.update(json.loads((STATE / 'environment.json').read_text(encoding='utf-8')))
        self.history = []
        self.job = dict(busy=False, message='准备就绪', error='',progress=0)
        self.reference = None
        self.pending_design_brief = None
        self.pending_pin_pdf = None
        self.pending_package_pdf = None
        self.pending_pin_package = None
        self.ai_api_key = os.environ.get('OPENAI_API_KEY', '').strip()
        self.ai_provider = 'openai'
        self.ai_model = pdf_ai.PROVIDERS[self.ai_provider]['model']
        self.ai_base = pdf_ai.PROVIDERS[self.ai_provider]['base']
        self.ai_settings_path = ai_settings_path
        self.ai_saved = None
        self.ai_settings_error = ''
        try:
            saved_ai = pdf_ai_settings.load(ai_settings_path)
            if saved_ai and saved_ai['provider'] in pdf_ai.PROVIDERS:
                self.ai_base = pdf_ai.normalize_base(saved_ai['base'])
                self.ai_provider, self.ai_model, self.ai_api_key = (
                    saved_ai['provider'], saved_ai['model'], saved_ai['key'])
                self.ai_saved = saved_ai
        except (OSError, ValueError, KeyError, TypeError):
            self.ai_settings_error = '无法读取当前 Windows 用户的 AI 配置，请重新设置。'
        self.lock = threading.RLock()
        self.library = library_manager.Library(STATE/'library',STATE/'output')
        history_roots=[('当前工作区',STATE/'output'),('历史验证样例',HISTORY_BASE/'review')]
        history_roots += [('旧 EXE · '+p.name,p/'workspace/output') for p in (HISTORY_BASE/'EXE').glob('*') if p.is_dir()]
        self.history_catalog=history_catalog.HistoryCatalog(history_roots)
        self.datasheets=datasheet_archive.Archive(STATE/'datasheets')

    def save(self):
        if self.project == core.new_project():
            return
        self.datasheets.capture(self.project)
        core.atomic_json(STATE / 'last-session.json', self.project)

    def snapshot(self):
        self.history.append(copy.deepcopy(self.project))
        self.history = self.history[-30:]

    def match_library_pdf(self, path, source, selection=None, package=None):
        matches = self.library.matching_pdf(source['sha256'])
        if package:
            matches = [(item, project) for item, project in matches
                       if package.casefold() in {
                           str(value).casefold() for value in
                           (item['device'], item['footprint'], project.get('selected_package'),
                            ((project.get('pcb') or {}).get('spec') or {}).get('package_label'))}]
        if selection:
            matches = [(item, project) for item, project in matches if item['id'] == selection]
            if not matches:
                raise ValueError('所选器件库版本已变化，请重新导入规格书。')
        if len(matches) > 1:
            options = [dict(name=item['id'], label=item['device'] + ' · ' + item['footprint'])
                       for item, _ in matches]
            with self.lock:
                self.pending_package_pdf = (path, dict(id=path.parent.name, name=path.name,
                                                      options=options, selector='library_item'))
            raise core.PackageSelectionRequired({}, options=options, selector='library_item')
        if not matches:
            return False
        item, project = matches[0]
        self.library.design_bytes(item['id'])
        project['sources'] = [source, *(entry for entry in project.get('sources', [])
                                       if entry.get('sha256') != source['sha256'])]
        project['library_category'] = item['category']
        with self.lock:
            self.snapshot()
            self.project = project
            self.reference = None
            self.pending_pin_pdf = self.pending_pin_package = self.pending_package_pdf = None
            self.job['matched_library_item'] = item['id']
        return True

    def view(self):
        with self.lock:
            core.invalidate_legacy_pcb(self.project)
            q = copy.deepcopy(self.project)
            pending = core.issues(q)
            q['device'] = q['device'] or 'DEVICE'
            q['footprint'] = q['footprint'] or 'PREVIEW'
            q['expected_count'] = None
            for pin in q['pins']:
                if pin['type'] not in core.TYPES:
                    pin['type'] = 'ANA'
            sections, error = [], ''
            if q['pins']:
                try:
                    for part, cfg, pins in core.section_layouts(q, self.env):
                        sections.append(dict(part=part, width=cfg['W'], height=cfg['H'], pins=pins))
                except ValueError as exc:
                    error = str(exc)
            pcb = self.project.get('pcb') or {}
            pcb_preview = []
            if pcb.get('spec'):
                try: pcb_preview = footprint_pipeline.geometry(pcb['spec'])
                except (ValueError, KeyError, TypeError): pass
            style=footprint_pipeline.presentation(pcb['spec']) if pcb_preview else None
            return dict(layout_template=core.layout_rule(self.project),pcb_preview=pcb_preview, pcb_presentation=style, project=self.project, issues=pending, sections=sections,
                        library_categories=library_manager.CATEGORIES, library_suggestion=library_manager.suggest_category(self.project),
                        job=self.job.copy(), reference=self.reference, preview_error=error, environment=self.env,
                        pdf_ai=dict(configured=bool(self.ai_api_key), provider=self.ai_provider,
                                    providers={key: {'label': value['label'], 'base': value['base'], 'model': value['model']}
                                               for key, value in pdf_ai.PROVIDERS.items()},
                                    model=self.ai_model, base=self.ai_base,
                                    persistent=self.ai_settings_path is not None,
                                    saved=bool(self.ai_saved and self.ai_saved.get('key')),
                                    settings_error=self.ai_settings_error,
                                    datasheets=self.datasheets.list(self.project) if self.project['pins'] else [],
                                    review_current=bool(self.project.get('ai_pdf_review')) and
                                    self.project['ai_pdf_review'].get('fingerprint') ==
                                    pdf_ai.review_fingerprint(pdf_ai.review_values(self.project))),
                        import_recovery=dict(id=self.pending_pin_pdf.parent.name, name=self.pending_pin_pdf.name,
                                             package=self.pending_pin_package) if self.pending_pin_pdf else None,
                        import_package=self.pending_package_pdf and self.pending_package_pdf[1],
                        pending_design_brief=self.pending_design_brief,
                        model3d_available=self.model3d_available(),model3d_item=getattr(self,'last_model3d_item',None),imported_library_item=getattr(self,'imported_library_item',None))

    def model3d_available(self):
        try:model3d_pipeline.runtime();return True
        except ValueError:return False

    def start(self, work, kind='import', retry_action=None):
        self.job = dict(busy=True, message='正在生成并验证…' if kind=='build' else '正在读取资料…', error='',progress=None,kind=kind)
        def progress(message):
            with self.lock:
                self.job['message'] = message
        def run():
            try:
                work(progress)
                with self.lock:
                    if kind != 'design-brief':
                        self.save()
                    messages = {'build': '生成并验证完成', 'ai-review': 'AI 核对完成', 'import': '资料已就绪，待生成',
                                'design-brief': '需求已整理，可核对后应用'}
                    message = '已匹配器件库完整版本' if self.job.get('matched_library_item') else messages[kind]
                    self.job.update(busy=False, message=message, progress=100 if kind=='build' else 0)
            except core.PackageSelectionRequired:
                with self.lock:
                    self.job.update(busy=False, message='请选择规格书封装版本', error='', progress=0)
            except Exception as exc:
                with self.lock:
                    error = str(exc)
                    if kind == 'build':
                        failure = build_failure(exc, retry_action)
                        self.job['failure'] = failure
                        error = failure['reason'] or failure['title']
                    self.job.update(busy=False, message='操作未完成，原项目已保留', error=error, progress=0)
                    core.atomic_json(STATE / 'last-web-error.json',
                                     dict(self.job, detail=str(exc), traceback=traceback.format_exc()))
        threading.Thread(target=run, daemon=True).start()

    def action(self, data):
        with self.lock:
            action = data['action']
            if self.job['busy']:
                raise ValueError('当前任务正在处理，请稍候')
            if action == 'design-brief-analyze':
                if not self.ai_api_key or data.get('send_pdf') is not True or data.get('base') != self.ai_base:
                    raise ValueError('请先配置 AI 并确认向当前接口提交资料。')
                instructions = str(data.get('instructions') or '').strip()
                if not 1 <= len(instructions) <= 10000:
                    raise ValueError('请填写 1～10000 字的生成需求。')
                project = copy.deepcopy(self.project)
                endpoint = self.ai_api_key, self.ai_model, self.ai_base, self.ai_provider
                records = design_brief.uploads(data.get('files', []))
                self.pending_design_brief = None
                self.design_brief_candidates = {}
                self.design_brief_pdfs = []

                def analyze_brief(progress):
                    progress('AI 正在对照资料、参考图和生成需求…')
                    result = design_brief.analyze(instructions, records, project, *endpoint)
                    candidates = {}
                    if not project['pins']:
                        from standard_smd import reviewed_pdf_project
                        for name, raw, mime in records:
                            if mime != 'application/pdf':
                                continue
                            folder = STATE / 'imports' / uuid.uuid4().hex
                            folder.mkdir(parents=True)
                            source = folder / name
                            source.write_bytes(raw)
                            try:
                                baseline = reviewed_pdf_project(source)
                            except core.PackageSelectionRequired:
                                continue
                            if baseline:
                                pcb_workflow.review_imported_parameters(baseline, baseline['sources'][0]['sha256'])
                                candidates.setdefault(baseline['device'], baseline)
                    with self.lock:
                        self.design_brief_candidates = candidates
                        self.design_brief_pdfs = [(name, raw) for name, raw, mime in records if mime == 'application/pdf']
                        self.pending_design_brief = dict(id=uuid.uuid4().hex, result=result,
                            files=[name for name,_,_ in records], instructions=instructions,
                            candidates=sorted(candidates),
                            fingerprint=model3d_pipeline.fingerprint(project))

                self.start(analyze_brief, kind='design-brief')
                return self.view()
            if action == 'design-brief-apply':
                pending = self.pending_design_brief
                if (not pending or data.get('id') != pending['id']
                        or model3d_pipeline.fingerprint(self.project) != pending['fingerprint']):
                    raise ValueError('当前项目已变化，请重新整理生成需求。')
                plan = design_brief.validate(data.get('plan'))
                source = self.project
                selection = data.get('device')
                if selection:
                    source = self.design_brief_candidates.get(selection)
                    if not source:
                        raise ValueError('请选择当前资料里已核对的器件。')
                if not source['pins']:
                    raise ValueError('请先导入基准规格书取得引脚和封装参数，再应用需求。')
                candidate = design_brief.arranged(source, plan, self.env)
                candidate['design_brief'].update(instructions=pending['instructions'], files=pending['files'])
                if candidate['device']:
                    original = {source['sha256'] for source in candidate['sources']}
                    for name, raw in self.design_brief_pdfs:
                        if hashlib.sha256(raw).hexdigest() not in original:
                            self.datasheets.attach(candidate, raw, name, 'design_brief', 'reference')
                self.snapshot()
                self.project = candidate
                self.pending_design_brief = None
                self.design_brief_candidates = {}
                self.design_brief_pdfs = []
                self.save()
                return self.view()
            if action=='datasheet-attach':
                if data.get('history'):
                    project=self.history_catalog.get(data['id'])
                elif data.get('id'):project=self.library.project(data['id'])
                else:project=self.project
                self.datasheets.attach(project,base64.b64decode(data['content'],validate=True),data['name'])
                return self.view()
            if action=='datasheet-backfill':
                self.datasheet_backfill=self.datasheets.backfill(self.library,self.history_catalog)
                return self.view()
            if action in ('pdf-ai-config', 'pdf-ai-test'):
                provider = str(data.get('provider', self.ai_provider))
                if provider not in pdf_ai.PROVIDERS:
                    raise ValueError('请选择支持的 AI 服务类型。')
                model = str(data.get('model', self.ai_model)).strip()
                provider_changed = provider != self.ai_provider
                provider_base = pdf_ai.PROVIDERS[provider]['base']
                submitted_base = str(data.get('base', provider_base if provider_changed else self.ai_base))
                api_base = pdf_ai.normalize_base(submitted_base)
                key = str(data.get('key', '')).strip() or (
                    self.ai_api_key if provider == self.ai_provider and api_base == self.ai_base else '')
                if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_./:-]{0,127}', model):
                    raise ValueError('请输入有效的模型 ID。')
                if not key:
                    raise ValueError('请为当前 AI 服务输入对应的 API 密钥。')
                if key and not re.fullmatch(r'[!-~]{1,1024}', key):
                    raise ValueError('API 密钥格式有误，请检查是否包含空格。')
                if action == 'pdf-ai-test':
                    pdf_ai.test_connection(key, model, api_base, provider)
                settings = dict(provider=provider, model=model, base=api_base, key=key)
                try:
                    if self.ai_settings_path is not None:
                        # Applying an unchanged form should keep the encrypted config intact.
                        if self.ai_saved != settings or not self.ai_settings_path.is_file():
                            pdf_ai_settings.save(self.ai_settings_path, settings)
                        self.ai_saved = settings
                except OSError:
                    raise ValueError('Windows AI 配置保存失败，请检查当前用户的本机配置目录。') from None
                self.ai_api_key, self.ai_model, self.ai_base, self.ai_provider = key, model, api_base, provider
                self.ai_settings_error = ''
                return self.view()
            if action in ('import-pdf-ai', 'upload-pdf-ai', 'review-pdf-ai', 'select-pdf-ai-package'):
                if data.get('send_pdf') is not True or data.get('base', pdf_ai.API_BASE) != self.ai_base:
                    raise ValueError('请先确认发送本次 PDF 到当前配置的 AI 接口。')
                if not self.ai_api_key:
                    raise ValueError('请先在「AI PDF 设置」配置 API 密钥。')
                key, model, api_base, provider = self.ai_api_key, self.ai_model, self.ai_base, self.ai_provider
                if action == 'review-pdf-ai':
                    digest = data.get('sha256')
                    record = next((item for item in self.datasheets.list(self.project)
                                   if item['sha256'] == digest and item['available']), None)
                    if not self.project['pins'] or not record:
                        raise ValueError('请先为当前器件关联并选择原版 PDF 规格书。')
                    values = pdf_ai.review_values(self.project)

                    def review_work(progress):
                        progress('AI 正在对照规格书和当前器件参数…')
                        checks = pdf_ai.review(self.datasheets.pdf(digest), values, key, model, api_base, provider)
                        with self.lock:
                            self.project['ai_pdf_review'] = dict(
                                sha256=digest, name=record['name'], model=model,
                                fingerprint=pdf_ai.review_fingerprint(values), findings=checks)

                    self.start(review_work, kind='ai-review')
                    return self.view()

                package = str(data.get('package') or '').strip()
                if len(package) > 100 or re.search(r'[\x00-\x1f]', package):
                    raise ValueError('请填写规格书中的封装代号，最多 100 个字符。')
                if action == 'select-pdf-ai-package':
                    if not self.pending_package_pdf:
                        raise ValueError('没有待选择封装的 PDF')
                    path, choices = self.pending_package_pdf
                    if (choices['selector'] != 'ai-package' or data.get('id') != choices['id']
                            or package not in {option['name'] for option in choices['options']}):
                        raise ValueError('封装选项已变化，请从当前页面选择')
                    self.pending_package_pdf = None
                    self.pending_pin_pdf, self.pending_pin_package = path, package
                elif action == 'upload-pdf-ai':
                    name = Path(data['name'].replace('\\', '/')).name
                    raw = base64.b64decode(data['content'], validate=True)
                    if Path(name).suffix.lower() != '.pdf' or not raw.startswith(b'%PDF-') or len(raw) > pdf_ai.MAX_PDF_BYTES:
                        raise ValueError('请选择 45 MB 以内的 PDF 规格书。')
                    folder = STATE / 'imports' / uuid.uuid4().hex
                    folder.mkdir(parents=True)
                    path = folder / name
                    path.write_bytes(raw)
                    self.pending_package_pdf = None
                    self.pending_pin_pdf, self.pending_pin_package = path, package
                else:
                    path = self.pending_pin_pdf
                    if not path or data.get('id') != path.parent.name:
                        raise ValueError('待补录 PDF 已变化，请从当前页面继续。')
                    package = package or self.pending_pin_package

                def work(progress):
                    progress('正在核对规格书版本及可用模板…')
                    try:
                        from standard_smd import reviewed_pdf_project
                        from gd5f1gm7 import EXPOSED_PIN, PDF_SHA256, local_pins, select
                        from reviewed_ic import lock_import_package
                        source = core.source_record(path)
                        selected_package = lock_import_package(source['sha256'], package)
                        if source['sha256'] == PDF_SHA256:
                            select(package)
                        verified = reviewed_pdf_project(path, package or None)
                        if verified:
                            pcb_workflow.review_imported_parameters(verified, verified['sources'][0]['sha256'])
                            with self.lock:
                                self.snapshot()
                                self.project = verified
                                self.reference = None
                                self.pending_pin_pdf = self.pending_pin_package = self.pending_package_pdf = None
                            return
                        if source['sha256'] != PDF_SHA256 and self.match_library_pdf(path, source, package=selected_package):
                            return
                        progress('AI 正在提取引脚、PCB 焊盘与 3D 机械参数…')
                        result = pdf_ai.extract(path, key, model, selected_package, api_base, provider)
                        from reviewed_ic import ULN2803AT_SHA256, profile as reviewed_profile
                        if source['sha256'] == ULN2803AT_SHA256:
                            result['pins'] = reviewed_profile(path, source['sha256'], result['package'])['pins']
                        if source['sha256'] == PDF_SHA256:
                            checked = local_pins(path, package)
                            found = {pin['id'] for pin in result['pins']}
                            expected = {pin['id'] for pin in checked}
                            if found not in (expected, expected-{EXPOSED_PIN[0]}):
                                raise ValueError('AI 提取的脚号与规格书第 6 页不一致，可用「导入资料」读取已核对的版本')
                            result['pins'] = checked
                            result['expected_count'] = len(checked)
                    except core.PackageSelectionRequired as exc:
                        if exc.selector == 'library_item':
                            raise
                        with self.lock:
                            self.pending_package_pdf = (path, dict(id=path.parent.name, name=path.name,
                                                                 options=exc.options, selector='ai-package'))
                        raise
                    project = core.new_project()
                    project.update(device=result['device'], expected_count=result['expected_count'],
                                   pins=result['pins'], sources=[source], ai_extraction=source['sha256'])
                    if selected_package or result['package']:
                        project['selected_package'] = selected_package or result['package']
                    if not all(pin['side'] for pin in project['pins']):
                        core.auto_layout(project)
                    pcb = pcb_workflow.inspect_pdf(path, result['pins'], package=project.get('selected_package'))
                    if pcb.get('device'):
                        project['device'] = pcb['device']
                    if pcb.get('spec'):
                        pcb['spec'] = pcb_workflow.prepare_build_spec(pcb['spec'])
                        pcb['notes'] = pcb['spec'].get('notes', pcb.get('notes', []))
                        project['footprint'] = pcb['spec']['name']
                    pcb['confirmed'] = False
                    pcb['notes'] = list(pcb.get('notes', []))
                    pcb['notes'].extend(
                        f"AI 尺寸线索，待核对 · 第 {row['page']} 页 · {row['field']} {row['text']}"
                        for row in result['dimensions']
                    )
                    project['pcb'] = pcb
                    if source['sha256'] == PDF_SHA256:
                        project['reviewed'].extend(item['key'] for item in core.issues(project)
                                                   if item['key'].startswith(('coverage:', 'ai-extraction:')))
                    pcb_workflow.review_imported_parameters(project, source['sha256'])
                    if source['sha256'] != PDF_SHA256 or not pcb.get('spec'):
                        ai_package_geometry.apply_candidate(project, result)
                    pcb_workflow.offer_documented_model(project)
                    with self.lock:
                        self.snapshot()
                        self.project = project
                        self.reference = None
                        self.pending_pin_pdf = self.pending_pin_package = self.pending_package_pdf = None

                self.start(work)
                return self.view()
            elif action in ('import', 'reference', 'import-package'):
                package = data.get('package')
                template = data.get('template')
                library_item = None
                if action == 'import-package':
                    if not self.pending_package_pdf:
                        raise ValueError('没有待选择封装的 PDF')
                    path, choices = self.pending_package_pdf
                    selection = data.get(choices['selector'])
                    if (choices['selector'] == 'ai-package' or data.get('id') != choices['id']
                            or selection not in {option['name'] for option in choices['options']}):
                        raise ValueError('封装选项已变化，请从当前页面选择')
                    if choices['selector'] == 'template':
                        template = selection
                    elif choices['selector'] == 'library_item':
                        library_item = selection
                    else:
                        package = selection
                    suffix = '.pdf'
                else:
                    suffix = Path(data['name']).suffix.lower()
                allowed = ('.png','.jpg','.jpeg','.bmp','.webp') if action=='reference' else ('.pdf','.csv','.json')
                if suffix not in allowed:
                    raise ValueError('不支持的文件类型')
                recovery_pdf = None
                if 'pin_pdf_id' in data:
                    if (action != 'import' or suffix != '.csv' or not self.pending_pin_pdf
                            or data['pin_pdf_id'] != self.pending_pin_pdf.parent.name):
                        raise ValueError('待补引脚的 PDF 已变化，请从当前页面重新选择 CSV')
                    recovery_pdf = self.pending_pin_pdf
                    package = self.pending_pin_package
                if action != 'import-package':
                    folder = STATE / 'imports' / uuid.uuid4().hex
                    folder.mkdir(parents=True)
                    path = folder / Path(data['name'].replace('\\','/')).name
                    path.write_bytes(base64.b64decode(data['content'], validate=True))
                if action=='reference':
                    part = data.get('part','A')
                    pins = copy.deepcopy([p for p in self.project['pins'] if p.get('part','A')==part])
                    if not pins:
                        raise ValueError('先导入引脚，再识别截图')
                    def work(progress):
                        from reference_layout import analyze
                        result = analyze(path, pins, progress)
                        with self.lock:
                            self.reference = dict(result=result,part=part)
                    self.start(work)
                else:
                    if recovery_pdf is None:
                        self.pending_pin_pdf = None
                    if action == 'import':
                        self.pending_package_pdf = None
                    def work(progress):
                        from reviewed_ic import lock_import_package
                        selected_package = package
                        if suffix=='.json':
                            project = core.load_project(path)
                            pcb_workflow.enrich_project(project)
                        else:
                            project = None
                            if suffix=='.pdf':
                                source = core.source_record(path)
                                selected_package = lock_import_package(source['sha256'], package)
                                if library_item and self.match_library_pdf(path, core.source_record(path),
                                                                           selection=library_item):
                                    return
                                from standard_smd import reviewed_pdf_project
                                try:
                                    project = reviewed_pdf_project(path, template)
                                except core.PackageSelectionRequired as exc:
                                    with self.lock:
                                        self.pending_package_pdf = (path, dict(id=path.parent.name, name=path.name,
                                                                               options=exc.options, selector=exc.selector))
                                    raise
                                if project is None and not package:
                                    from gd5f1gm7 import PDF_SHA256
                                    if source['sha256'] != PDF_SHA256 and self.match_library_pdf(path, source, package=selected_package):
                                        return
                            if project is None:
                                try:
                                    pins = core.extract_pdf(path,progress,package=selected_package) if suffix=='.pdf' else core.import_csv(path)
                                except core.PackageSelectionRequired as exc:
                                    with self.lock:
                                        self.pending_package_pdf = (path, dict(id=path.parent.name, name=path.name,
                                                                               options=exc.options, selector=exc.selector))
                                    raise
                                except core.PinTableNotFound:
                                    with self.lock:
                                        self.pending_package_pdf = None
                                        self.pending_pin_pdf = path
                                        self.pending_pin_package = selected_package
                                    raise
                                project = core.new_project()
                                project.update(device=path.stem.split('_')[0],pins=pins,sources=[core.source_record(path)])
                                if recovery_pdf:
                                    project['device'] = recovery_pdf.stem
                                    project['sources'].insert(0, core.source_record(recovery_pdf))
                                    project['expected_count'] = len(pins)
                                if selected_package:
                                    project['selected_package'] = selected_package
                                project['parts'] = {p.get('part','A'):'导入单元' for p in pins}
                                if suffix != '.pdf' or not all(p.get('side') for p in pins):
                                    core.auto_layout(project)
                                if suffix=='.pdf' or recovery_pdf:
                                    progress('正在读取 PCB 尺寸及来源…')
                                    project['pcb'] = pcb_workflow.inspect_pdf(recovery_pdf or path,pins,package=selected_package)
                                    if project['pcb'].get('device'):
                                        project['device'] = project['pcb']['device']
                                        project['footprint'] = project['pcb']['footprint']
                                        project['expected_count'] = len(pins)
                                    if project['pcb'].get('spec'):
                                        project['footprint'] = project['pcb']['spec']['name']
                                        if project['footprint']!='DEVICE':
                                            project['device'] = project['pcb']['spec'].get('device', project['pcb'].get('device', project['footprint']))
                                        project['expected_count'] = len(pins)
                                        manufacturer = project['pcb']['spec'].get('manufacturer')
                                        if manufacturer:
                                            project['manufacturer'] = manufacturer
                            pcb = project.get('pcb')
                            if pcb and pcb.get('spec'):
                                from polygon_smd import with_rounded_pads
                                pcb['spec'] = with_rounded_pads(pcb['spec'])
                                pcb['notes'] = pcb['spec'].get('notes', pcb.get('notes', []))
                            if suffix == '.pdf':
                                source = next((s for s in project['sources'] if Path(s['path']) == path.resolve()), None)
                                if source:
                                    pcb_workflow.review_imported_parameters(project, source['sha256'])
                            pcb_workflow.offer_documented_model(project)
                            if suffix == '.pdf':
                                from gd5f1gm7 import PDF_SHA256
                                if source and source['sha256'] == PDF_SHA256:
                                    project['reviewed'].extend(item['key'] for item in core.issues(project)
                                                               if item['key'].startswith('coverage:'))
                        with self.lock:
                            self.snapshot()
                            self.project = project
                            self.reference = None
                            self.pending_pin_pdf = None
                            self.pending_package_pdf = None
                    self.start(work)
            elif action in ('dismiss-import-recovery', 'dismiss-import-package'):
                self.pending_pin_pdf = None
                self.pending_package_pdf = None
            elif action in ('build','build-all'):
                project = copy.deepcopy(self.project)
                env = self.env.copy()
                final_review = data.get('final_pdf_review')
                if final_review:
                    digest = final_review.get('sha256')
                    record = next((item for item in self.datasheets.list(project)
                                   if item['sha256'] == digest and item['available']), None)
                    if not self.ai_api_key or not record or final_review.get('base') != self.ai_base:
                        raise ValueError('AI 接口或规格书关联已变化，请重新确认最终核对')
                    review_endpoint = (self.ai_api_key, self.ai_model, self.ai_base, self.ai_provider)
                pending = core.issues(project)
                if pending:
                    raise ValueError(pending[0]['text'])
                if action=='build-all':
                    spec = pcb_workflow.prepare_build_spec(pcb_workflow.check(project))
                    project['pcb']['spec'] = spec
                    project['pcb']['notes'] = spec.get('notes', project['pcb'].get('notes', []))
                    pcb_workflow.offer_documented_model(project)
                if action=='build-all' and (project.get('model3d') or {}).get('enabled'):
                    options = project['model3d']
                    model3d_pipeline.plan(project['pcb']['spec'],options)
                    if options.get('review_method') == 'automatic' and not self.model3d_available():
                        project['model3d'] = dict(options, enabled=False)
                    else:
                        model3d_pipeline.runtime()
                def work(progress):
                    builder = pcb_workflow.build if action=='build-all' else build_pipeline.build
                    result = builder(project,env,STATE/'output',progress)
                    try:
                        progress('正在整理设计用库并分类入库…')
                        result['library_item']=self.library.add(project,result)['id']
                        options=project.get('model3d') or {}
                        if action=='build-all' and options.get('enabled'):
                            model=model3d_pipeline.build(project['pcb']['spec'],options,Path(result['directory'])/'model3d',progress)
                            result['model3d']=model
                            result['library_item']=self.library.with_model(result['library_item'],model,options)['id']
                            import shutil
                            shutil.make_archive(result['directory'],'zip',result['directory'])
                    except (ValueError,OSError,KeyError) as exc:
                        result['library_error']='库文件已生成，入库未完成：'+str(exc)
                    review_record = None
                    if final_review:
                        progress('AI 正在对照原规格书和最终回读结果…')
                        review_project = dict(project, generated=result, model3d_generated=result.get('model3d'))
                        values = pdf_ai.review_values(review_project)
                        try:
                            findings = pdf_ai.review(self.datasheets.pdf(digest), values, *review_endpoint)
                            review_record = dict(sha256=digest, name=record['name'], model=review_endpoint[1],
                                                 fingerprint=pdf_ai.review_fingerprint(values), findings=findings)
                        except (ValueError,OSError) as exc:
                            result['ai_review_error'] = str(exc)
                    with self.lock:
                        if action=='build-all':
                            self.project['pcb'] = project['pcb']
                        self.project['generated'] = result
                        if action=='build-all':
                            if result.get('model3d'):
                                self.project['model3d_generated'] = result['model3d']
                            else:
                                self.project.pop('model3d_generated', None)
                        if review_record:
                            self.project['ai_pdf_review'] = review_record
                            self.job['ai_final_review'] = True
                self.start(work,kind='build',retry_action=action)
            elif action=='model3d-build':
                item_id=data.get('id')
                project=self.library.project(item_id) if item_id else copy.deepcopy(self.project)
                from reviewed_ic import import_findings
                blocker = next((message for _, message, blocking in import_findings(project) if blocking), None)
                if blocker:
                    raise ValueError(blocker)
                options=data['options'];spec=(project.get('pcb') or {}).get('spec')
                if not spec:raise ValueError('请先补齐 PCB 机械参数，再生成 3D')
                model3d_pipeline.plan(spec,options)
                def work(progress):
                    model=model3d_pipeline.build(spec,options,STATE/'output'/('model3d-'+uuid.uuid4().hex[:12]),progress)
                    if item_id:
                        item=self.library.with_model(item_id,model,options)
                        with self.lock:self.last_model3d_item=item['id']
                    else:
                        current=project.get('generated') or {}
                        attached=self.library.with_model(current['library_item'],model,options) if current.get('library_item') else None
                        with self.lock:
                            self.snapshot()
                            self.project['model3d']=dict(options,enabled=True)
                            self.project['model3d_generated']=model
                            if attached:self.project['generated']['library_item']=attached['id']
                self.start(work,kind='build')
            elif action=='model3d-config':
                options=data['options']
                if options.get('enabled'):model3d_pipeline.plan(self.project['pcb']['spec'],options)
                self.project['model3d']=options
                self.save()
            elif action=='environment':
                for key in core.DEFAULT_ENV:
                    self.env[key] = str(data['values'].get(key,self.env[key]))
                core.atomic_json(STATE/'environment.json',self.env)
            elif action=='undo':
                if self.history:
                    self.project = self.history.pop()
                    self.save()
            elif action=='library-add':
                item=self.library.add(self.project,self.project.get('generated') or {},data.get('category'))
                self.project['generated']['library_item']=item['id']
                self.save()
            elif action=='library-classify':
                self.library.classify(data['id'],data['category'])
            elif action=='library-category':
                self.project['library_category']=self.library._category(data['category'])
                self.save()
            elif action=='library-scan':
                self.library_scan=self.library.scan_history()
            elif action=='library-import-history':
                record=self.history_catalog.get(data['id'])
                item=self.library.import_history(record)
                self.datasheets.capture(self.library.project(item['id']))
                self.imported_library_item=item['id']
            else:
                candidate = copy.deepcopy(self.project)
                if action=='new':
                    candidate = core.new_project()
                elif action=='resume':
                    last_session = STATE/'last-session.json'
                    if not last_session.is_file():
                        raise ValueError('暂无已保存的项目。请先导入资料或打开器件。')
                    candidate = core.load_project(last_session)
                    pcb_workflow.enrich_project(candidate)
                elif action=='demo':
                    path = BASE/'examples'/'GC4693_ballmap.csv'
                    candidate = core.new_project()
                    candidate.update(device='GC4693',footprint='CSP35',expected_count=35,pins=core.import_csv(path))
                    core.auto_layout(candidate)
                elif action=='pcb':
                    spec = data['spec']
                    footprint_pipeline.geometry(spec)
                    pcb = candidate.setdefault('pcb',{})
                    if spec.get('family')=='connector' and data.get('confirmed') and not (spec.get('orientation_confirmed') and spec.get('process_accepted')):raise ValueError('连接器需确认脚号方向与工艺边界')
                    confirmed = bool(data.get('confirmed'))
                    pcb.update(spec=spec, confirmed=confirmed,
                               needs=[] if confirmed else list(spec.get('unresolved', pcb.get('needs', []))))
                    pcb.pop('review_method', None)
                    pcb.pop('model3d_review_note', None)
                    if confirmed:
                        pcb['review_method'] = 'manual'
                    candidate['footprint'] = spec['name']
                    options = candidate.get('model3d')
                    if options and options.get('enabled'):
                        try:
                            model3d_pipeline.plan(spec, options)
                        except ValueError:
                            candidate.pop('model3d')
                elif action=='metadata':
                    for key in ('device','footprint','profile'):
                        if key in data:
                            candidate[key] = str(data[key])
                    if 'expected_count' in data:
                        value = data['expected_count']
                        candidate['expected_count'] = int(value) if value else None
                    if data.get('relayout'):
                        core.auto_layout(candidate)
                    if 'library_category' in data:
                        candidate['library_category']=self.library._category(data['library_category'])
                elif action=='library-open':
                    candidate=self.library.project(data['id'])
                    candidate['library_category']=self.library.get(data['id'])['category']
                    self.reference=None
                elif action=='relayout':
                    core.auto_layout(candidate)
                elif action=='symbol-geometry':
                    core.edit_symbol_geometry(candidate,self.env,data)
                elif action=='split':
                    core.split_parts(candidate,int(data.get('maximum',64)))
                elif action=='merge':
                    candidate['parts'] = {'A':'主单元'}
                    for pin in candidate['pins']:
                        pin['part'] = 'A'
                    core.auto_layout(candidate)
                elif action=='edit':
                    pin = next(p for p in candidate['pins'] if p['id']==data['id'])
                    values = data['values']
                    if any(k in values and str(values[k]).strip()!=pin[k] for k in ('side','part')):
                        candidate.pop('symbol_layout',None)
                    for key in ('name','type','side','group','part'):
                        if key in values:
                            pin[key] = str(values[key]).strip()
                    if pin['type'] not in core.TYPES or pin['side'] not in core.SIDES or pin['part'] not in candidate['parts']:
                        raise ValueError('请选择有效的类型、位置和 PART')
                elif action=='move':
                    candidate.pop('symbol_layout',None)
                    pin = next(p for p in candidate['pins'] if p['id']==data['id'])
                    if data['side'] not in core.SIDES:
                        raise ValueError('位置无效')
                    candidate['pins'].remove(pin)
                    pin['side'] = data['side']
                    target = next((i for i,p in enumerate(candidate['pins']) if p['id']==data.get('before')),len(candidate['pins']))
                    candidate['pins'].insert(target,pin)
                elif action=='confirm':
                    issue = next(i for i in core.issues(candidate) if i['key']==data['key'])
                    if issue['blocking']:
                        raise ValueError('此项需要修正，不能直接确认')
                    candidate['reviewed'].append(issue['key'])
                elif action=='apply-reference':
                    from reference_layout import apply
                    if not self.reference:
                        raise ValueError('没有待应用的截图结果')
                    candidate.pop('symbol_layout',None)
                    apply(candidate,self.reference['result'],self.reference['part'])
                    self.reference = None
                else:
                    raise ValueError('未知操作')
                self.snapshot()
                candidate['generated'] = None
                candidate.pop('model3d_generated',None)
                self.project = candidate
                self.save()
                if action in ('new', 'resume', 'demo', 'library-open'):
                    self.pending_pin_pdf = None
                    self.pending_package_pdf = None
            if action not in ('import','import-package','select-pdf-ai-package','reference','build','build-all','model3d-build'):
                self.job = dict(busy=False,message='资料已就绪，待生成' if self.project['pins'] else '准备就绪',error='',progress=0)
            return self.view()


def serve(port=8765, open_browser=True):
    workspace = Workspace(ai_settings_path=pdf_ai_settings.user_path())
    token = secrets.token_urlsafe(24)
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, value, status=200):
            raw = json.dumps(value,ensure_ascii=False).encode('utf-8')
            self.send_response(status)
            self.send_header('Content-Type','application/json; charset=utf-8')
            self.send_header('Cache-Control','no-store')
            self.send_header('Content-Length',str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            url=urlsplit(self.path);query=parse_qs(url.query)
            if self.path=='/health':
                self.reply({'application':'symbol-studio','workspace_id':workspace_id(),'pcb_unit_validation':3,'pcb_drawing_validation':2,'pcb_orientation_validation':1})
            elif self.path=='/':
                raw = (BASE/'web'/'index.html').read_text(encoding='utf-8').replace('__TOKEN__',token).encode('utf-8')
                self.send_response(200)
                self.send_header('Content-Type','text/html; charset=utf-8')
                self.send_header('Cache-Control','no-store')
                self.end_headers()
                self.wfile.write(raw)
            elif self.path=='/pcb-preview.js':
                raw=(BASE/'web'/'pcb-preview.js').read_bytes()
                self.send_response(200)
                self.send_header('Content-Type','text/javascript; charset=utf-8')
                self.send_header('Cache-Control','no-store')
                self.end_headers()
                self.wfile.write(raw)
            elif url.path in ('/library.js','/library.css','/model3d.js','/history.js','/datasheets.js','/design-brief.js'):
                raw=(BASE/'web'/url.path[1:]).read_bytes()
                self.send_response(200)
                self.send_header('Content-Type','text/javascript; charset=utf-8' if url.path.endswith('.js') else 'text/css; charset=utf-8')
                self.send_header('Cache-Control','no-store');self.end_headers();self.wfile.write(raw)
            elif url.path.startswith('/api/library') and self.headers.get('X-Workspace-Token')==token:
                try:
                    with workspace.lock:
                        if url.path=='/api/library/history':
                            payload=workspace.history_catalog.list(query.get('refresh',['0'])[0]=='1')
                            for i in payload['items']:i['datasheets']=workspace.datasheets.list(workspace.history_catalog.get(i['id']))
                            self.reply(payload);return
                        if url.path=='/api/library/datasheet':
                            raw=workspace.datasheets.pdf(query.get('sha',[''])[0])
                            self.send_response(200);self.send_header('Content-Type','application/pdf')
                            self.send_header('Content-Disposition','inline; filename="datasheet.pdf"')
                            self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw);return
                        if url.path=='/api/library/datasheets':
                            ident=query.get('id',[''])[0]
                            if query.get('history',['0'])[0]=='1':project=workspace.history_catalog.get(ident)
                            else:project=workspace.library.project(ident) if ident else workspace.project
                            self.reply(dict(items=workspace.datasheets.list(project)));return
                        if url.path=='/api/library/history/item':
                            self.reply(workspace.history_catalog.detail(query.get('id',[''])[0]));return
                        if url.path=='/api/library/history/mesh':
                            self.reply(workspace.history_catalog.mesh(query.get('id',[''])[0]));return
                        if url.path=='/api/library/history/download':
                            raw=workspace.history_catalog.download(query.get('id',[''])[0],query.get('source',['0'])[0]=='1')
                            self.send_response(200);self.send_header('Content-Type','application/zip')
                            self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw);return
                        if url.path=='/api/library':
                            from catalogue_cache import current_items
                            items=current_items(workspace.library,workspace.datasheets,
                                                refresh=query.get('refresh')==['1'])
                            extra={}
                            if os.environ.get('SYMBOL_RUST_CATALOG')=='1':
                                import subprocess
                                try:
                                    from catalog_index import native_ids
                                    extra['preferred_ids']=native_ids(items,timeout=2)
                                except (ImportError, OSError, ValueError, subprocess.SubprocessError):
                                    extra['catalog_fallback']=True
                            self.reply(dict(items=items,categories=library_manager.CATEGORIES,
                                library_path=str(workspace.library.root),
                                scan=getattr(workspace,'library_scan',None),**extra));return
                        item_id=query.get('id',[''])[0]
                        if url.path=='/api/library/item':self.reply(workspace.library.detail(item_id));return
                        if url.path=='/api/library/mesh':self.reply(workspace.library.model_mesh(item_id));return
                        if url.path!='/api/library/download':raise ValueError('器件库操作无效')
                        raw=workspace.library.design_bytes(item_id,query.get('source',['0'])[0]=='1')
                    self.send_response(200);self.send_header('Content-Type','application/zip')
                    self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
                except (ValueError,OSError,KeyError,TypeError) as exc:self.reply({'error':str(exc)},400)
            elif url.path in ('/api/model3d/download','/api/model3d/mesh') and self.headers.get('X-Workspace-Token')==token:
                try:
                    with workspace.lock:
                        g=workspace.project.get('model3d_generated') or {}
                        folder=workspace.library._source(Path(g.get('directory',''))/'model3d.json').parent
                        spec=workspace.project['pcb']['spec'];options=workspace.project['model3d']
                        report=model3d_pipeline.verify(folder,model3d_pipeline.plan(spec,options))
                        if url.path.endswith('/mesh'):
                            self.reply(json.loads((folder/'mesh.json').read_text(encoding='utf8')));return
                        variant=query.get('variant',['complete'])[0]
                        filename=(report.get('inspection') or {}).get('step') if variant=='inspection' else report['step']
                        if not filename:raise ValueError('该旧模型没有隐藏玻璃检查版，请重新生成 STEP')
                        raw=(folder/filename).read_bytes()
                    self.send_response(200);self.send_header('Content-Type','application/step')
                    self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
                except (ValueError,OSError,KeyError) as exc:self.reply({'error':str(exc)},400)
            elif url.path=='/api/download' and self.headers.get('X-Workspace-Token')==token:
                with workspace.lock:
                    generated = workspace.project.get('generated') or {}
                    core.invalidate_legacy_pcb(workspace.project)
                    if query.get('full',['0'])[0]!='1':
                        try:
                            item=workspace.library.get(generated['library_item']) if generated.get('library_item') else workspace.library.add(workspace.project,generated)
                            raw=workspace.library.design_bytes(item['id'],query.get('source',['0'])[0]=='1')
                        except (ValueError,OSError,KeyError) as exc:
                            self.reply({'error':str(exc)},400);return
                        self.send_response(200);self.send_header('Content-Type','application/zip')
                        self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw);return
                    file = Path(generated.get('archive','')).resolve()
                    allowed = (STATE/'output').resolve()
                    if not file.is_relative_to(allowed) or file.suffix!='.zip' or not file.is_file():
                        self.reply({'error':'尚无可下载的联合生成结果'},404)
                        return
                    raw = file.read_bytes()
                self.send_response(200)
                self.send_header('Content-Type','application/zip')
                self.send_header('Content-Length',str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
            elif self.path=='/api/state' and self.headers.get('X-Workspace-Token')==token:
                self.reply(workspace.view())
            else:
                self.reply({'error':'Not found'},404)

        def do_POST(self):
            if self.path!='/api/action' or self.headers.get('X-Workspace-Token')!=token:
                self.reply({'error':'Unauthorized'},403)
                return
            try:
                length = int(self.headers.get('Content-Length',0))
                if length>90*1024*1024:
                    raise ValueError('文件过大，请使用小于 60 MB 的资料')
                data = json.loads(self.rfile.read(length))
                self.reply(workspace.action(data))
            except Exception as exc:
                self.reply({'error':str(exc)},400)
    class LocalServer(ThreadingHTTPServer):
        if sys.platform == 'win32':
            allow_reuse_address = False

        def server_bind(self):
            if sys.platform == 'win32':
                self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            super().server_bind()

    try:
        server = LocalServer(('127.0.0.1',port),Handler)
    except OSError:
        from urllib.request import urlopen
        try:
            with urlopen(f'http://127.0.0.1:{port}/health',timeout=2) as response:
                existing = json.load(response)
            if existing.get('application') != 'symbol-studio':
                raise ValueError('端口被其他程序使用')
        except Exception:
            raise RuntimeError(f'端口 {port} 不可用，请使用 --port 指定其他端口')
        if open_browser:
            webbrowser.open(f'http://127.0.0.1:{port}/')
        return
    url = f'http://127.0.0.1:{server.server_port}/'
    print('Symbol Studio: '+url,flush=True)
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__=='__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--no-browser',action='store_true')
    parser.add_argument('--port',type=int,default=8765)
    args = parser.parse_args()
    serve(args.port,not args.no_browser)
