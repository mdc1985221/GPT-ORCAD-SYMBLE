"""Project, extraction and layout model shared by desktop and CLI."""
import csv
import hashlib
import json
import math
import re
from collections import Counter, OrderedDict
from pathlib import Path
from templates import gen_sensor_symbol as generator

SIDES = ('TOP', 'BOT', 'LEFT', 'RIGHT')
SIDE_LABELS = {'TOP': '顶部', 'BOT': '底部', 'LEFT': '左侧', 'RIGHT': '右侧'}
TYPES = ('PWR', 'GND', 'NC', 'IN', 'OUT', 'IO', 'ANA', 'PASS')
DEFAULT_ENV = dict(allegro='D:/tools/pcb/bin/allegro.exe',tclsh='D:/tools/tcltk/8.4/bin/tclsh84.exe',
                   dll='D:/tools/capture/orDb_Dll_Tcl.dll', bin='D:/tools/bin',
                   src_lib='D:/tools/capture/library/MiscLinear.olb', src_part='LM555')
PIN_RE = re.compile(r'^(?:[A-Z]{1,3}[1-9]\d{0,3}|[1-9]\d{0,4}|EP\d*|PAD\d*)$')


class PinTableNotFound(ValueError):
    """The PDF opened, but no supported pin definitions were found."""


class PackageSelectionRequired(ValueError):
    def __init__(self, pages, *, options=None, selector='package'):
        self.selector = selector
        self.options = options if options is not None else [
            dict(name=name, page=next(page for page, package in pages.items() if package == name))
            for name in dict.fromkeys(pages.values())
        ]
        super().__init__('规格书包含多个引脚封装版本，请选择后继续。')


def natural(value):
    return tuple((1, int(x)) if x.isdigit() else (0, x.upper())
                 for x in re.split(r'(\d+)', str(value)) if x)


def pin_type(raw):
    text = re.sub(r'\s+', ' ', str(raw or '').strip().upper())
    if text in TYPES:
        return text
    io_code = re.fullmatch(r'(I\s*/\s*O|I|O|B)(?:\s*\(OPEN[ -]DRAIN\))?', text)
    if io_code:
        return {'I':'IN', 'O':'OUT', 'B':'IO', 'I/O':'IO'}[io_code[1].replace(' ', '')]
    chinese = {'地线': 'GND', '地': 'GND', '电源': 'PWR', '输入': 'IN',
               '输出': 'OUT', '输入/输出': 'IO', '模拟': 'ANA', '悬空': 'NC'}
    if text in chinese:
        return chinese[text]
    if 'GROUND' in text:
        return 'GND'
    if 'POWER' in text:
        return 'PWR'
    if re.search(r'\bNC\b|NOT CONNECT', text):
        return 'NC'
    if ('INPUT' in text and 'OUTPUT' in text) or text in ('I/O', 'I\\O'):
        return 'IO'
    if 'OUTPUT' in text:
        return 'OUT'
    if 'INPUT' in text:
        return 'IN'
    if 'ANALOG' in text:
        return 'ANA'
    return ''


def new_project():
    return dict(version=1, device='', footprint='', profile='auto', pitch=10,
                expected_count=None, sources=[], pins=[], reviewed=[], generated=None,
                parts={'A': '主单元'}, references=[])


def atomic_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + '.tmp')
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    temp.replace(path)


def artifact_hashes(root, files):
    root=Path(root).resolve()
    result={}
    for path in files:
        path=Path(path).resolve()
        if not path.is_relative_to(root):raise ValueError('库文件不在构建目录内')
        result[path.relative_to(root).as_posix()]=hashlib.sha256(path.read_bytes()).hexdigest()
    return result


def load_project(path):
    project = json.loads(Path(path).read_text(encoding='utf-8-sig'))
    if project.get('version') != 1 or not isinstance(project.get('pins'), list):
        raise ValueError('不是受支持的符号项目文件')
    if project.get('profile') not in ('auto', 'sensor', 'power', 'flash', 'generic', 'simple', 'connector'):
        raise ValueError('未知布局模板')
    if not isinstance(project.get('pitch'), int) or project['pitch'] < 10 or project['pitch'] % 10:
        raise ValueError('项目间距必须是正的 10 MIL 整数倍')
    for pin in project['pins']:
        if not all(isinstance(pin.get(k), str) for k in ('id', 'name', 'type', 'side', 'group')):
            raise ValueError('项目引脚数据损坏')
        pin.setdefault('part', 'A')
    project.setdefault('parts', {'A': '主单元'})
    project.setdefault('references', [])
    if project.get('symbol_layout'):
        try:
            section_layouts(project,DEFAULT_ENV)
        except (KeyError,TypeError,ValueError) as exc:
            raise ValueError('手动符号布局无效，请检查 10 MIL 格点、框尺寸和引脚重叠：'+str(exc)) from exc
    invalidate_legacy_pcb(project)
    return project


def invalidate_legacy_pcb(project):
    """Numerical-only legacy verification did not establish physical units."""
    generated = project.get('generated') or {}
    report = generated.get('report', {})
    polygon=report.get('pcb',{})
    if polygon.get('kind') in ('polygon_smd', 'pth_connector') and polygon.get('revision')==1:
        if polygon.get('units')=='millimeters' and set(polygon.get('imports',[]))=={'millimeters','mils'}:
            return  # Polygon reports use independent vertex/import validation.
    if 'pcb' in report and report['pcb'].get('units') != 'millimeters':
        generated['report']['status'] = 'INVALID_UNITS'
        generated['report']['pcb']['status'] = 'INVALID_UNITS'
        generated.pop('archive', None)
        generated['warning'] = '旧版 PCB 使用 mil 数据库写入毫米数值，物理比例错误。请重新生成；勿使用旧 DRA/PSM/PAD。'
    elif 'pcb' in report and report['pcb'].get('pad_imports',{}).get('status') != 'PASS':
        report['status'] = 'REBUILD_PADSTACK'
        report['pcb']['status'] = 'REBUILD_PADSTACK'
        generated.pop('archive',None)
        generated['warning'] = '旧版通用 BALL20 名称可能命中 PCB 内的 0.2 mil 旧焊盘。请重新生成，使用新版独立命名 PAD，并更新已有 PCB 的封装实例。'
    elif 'pcb' in report and report['pcb'].get('drawing',{}).get('revision') not in (2, 3):
        report['status']='REBUILD_GEOMETRY'
        report['pcb']['status']='REBUILD_GEOMETRY'
        generated.pop('archive',None)
        generated['warning']='请重新生成以更新中心引线、脚号及 Place Bound 高度，并更新 PCB 中的旧封装实例。'


def source_record(path):
    path = Path(path).resolve()
    return dict(path=str(path), sha256=hashlib.sha256(path.read_bytes()).hexdigest())


def import_csv(path):
    pins = []
    with open(path, encoding='utf-8-sig', newline='') as stream:
        rows = list(csv.reader(stream))
    if not rows:
        raise ValueError('CSV 是空的')
    header = [x.strip().lower() for x in rows[0]]
    aliases = {'id': ('ball', 'pin', 'id', 'number', '脚号'),
               'name': ('name', '名称'), 'type': ('type', '类型'),
               'side': ('edge', 'side', '边'), 'group': ('group', '分组'), 'part': ('part','section','单元')}
    indexes = {key: next((header.index(a) for a in names if a in header), None)
               for key, names in aliases.items()}
    if indexes['id'] is None or indexes['name'] is None:
        indexes = dict(id=0, name=1, type=2, side=3, group=4, part=None)
    else:
        rows = rows[1:]
    for number, row in enumerate(rows, 2):
        if not row or row[0].startswith('#'):
            continue
        def cell(key):
            idx = indexes[key]
            return row[idx].strip() if idx is not None and idx < len(row) else ''
        if not cell('id') or not cell('name'):
            raise ValueError(f'CSV 第 {number} 行缺少脚号或名称')
        side = cell('side').upper()
        pins.append(dict(id=cell('id').upper(), name=cell('name'), type=pin_type(cell('type')), part=cell('part').upper() or 'A',
                         side=side if side in SIDES else '', group=cell('group'),
                         page=None, source=str(Path(path).resolve()), raw=', '.join(row),
                         confidence=1.0, conflicts=[]))
    if not pins:
        raise ValueError('CSV 中没有引脚')
    return pins


def positioned_signal_pins(page, number, path):
    """Read open-sided signal tables by geometry, independent of PDF text order."""
    horizontal = [s['bbox'] for b in page.get_text('dict')['blocks']
                  for line in b.get('lines', [])
                  if abs(line['dir'][0]-1)<.001 and abs(line['dir'][1])<.001
                  for s in line['spans']]
    words = [w for w in page.get_text('words') if any(
        r[0]-.1<=w[0] and r[1]-.1<=w[1] and w[2]<=r[2]+.1 and w[3]<=r[3]+.1
        for r in horizontal)]
    result = []
    for typ in page.search_for('pin type'):
        names = [r for r in page.search_for('signal name')
                 if abs(r.y0-typ.y0)<3 and r.x0<typ.x0]
        descriptions = [r for r in page.search_for('description')
                        if abs(r.y0-typ.y0)<3 and r.x0>typ.x0]
        identifiers = [r for r in page.search_for('pin number')
                       if abs(r.y0-typ.y0)<20 and names and r.x0<names[0].x0]
        if not names or not descriptions or not identifiers:
            continue
        name, desc = names[0], descriptions[0]
        left = min(r.x0 for r in identifiers)
        top = max(typ.y1, name.y1, desc.y1)
        # A subsequent table (e.g. pin states) must never supply signal rows.
        bottom = min([w[1] for w in words if w[4].lower()=='table' and w[1]>top]+[page.rect.height-35])
        ids = sorted([w for w in words if left-2<=w[0]<name.x0-4
                      and top<w[1]<bottom and PIN_RE.fullmatch(w[4])], key=lambda w:w[1])
        for i, ident in enumerate(ids):
            end = ids[i+1][1]-1 if i+1<len(ids) else bottom
            row = sorted([w for w in words if left-2<=w[0] and ident[1]-2<=w[1]<end],
                         key=lambda w:(round(w[1]/3),w[0]))
            pname = ''.join(w[4] for w in row if name.x0-2<=w[0]<typ.x0-4 and abs(w[1]-ident[1])<3)
            raw_type = ' '.join(w[4] for w in row if typ.x0-2<=w[0]<desc.x0-4 and abs(w[1]-ident[1])<3)
            resolved = 'NC' if pname.upper()=='NC' else pin_type(raw_type)
            if not re.fullmatch(r'[A-Za-z][\w/+.\-]*',pname) or not resolved:
                continue
            result.append(dict(id=ident[4],name=pname,type=resolved,part='A',side='',group='',
                page=number,bbox=[left,ident[1],page.rect.width,end],source=str(Path(path).resolve()),
                raw=' '.join(w[4] for w in row),confidence=.9,conflicts=[]))
    return result


def chinese_signal_pins(page, number, path):
    """Use the number column, not the adjacent table row index."""
    result=[];words=page.get_text('words')
    for header in page.search_for('信号名'):
        ids=[r for label in ('编号', '序号') for r in page.search_for(label) if abs(r.y0-header.y0)<3]
        types=[r for r in page.search_for('引脚类型') if abs(r.y0-header.y0)<3]
        if not ids or not types:continue
        start=ids[0].x0;name_x=header.x0;type_x=types[0].x0
        bottom=min([r.y0 for r in page.search_for('Top View') if r.y0>header.y1]+[page.rect.height-55])
        candidates=sorted([w for w in words if start-3<=w[0]<name_x-4 and w[1]>header.y1
                           and w[1]<bottom and PIN_RE.fullmatch(w[4])],key=lambda w:w[1])
        for idx,w in enumerate(candidates):
            end=candidates[idx+1][1]-1 if idx+1<len(candidates) else min(w[3]+30,page.rect.height-55)
            row=[v for v in words if w[1]-2<=v[1]<end]
            names=sorted([v for v in row if (ids[0].x1+name_x)/2<=v[0]<type_x-5 and abs(v[1]-w[1])<4],key=lambda v:v[0])
            types_raw=[v[4] for v in row if type_x-2<=v[0]<types[0].x1+10 and abs(v[1]-w[1])<4]
            name=''.join(v[4] for v in names)
            if not re.fullmatch(r'[A-Za-z][\w/+.\-]*',name):continue
            raw=' '.join(v[4] for v in row);typ=pin_type(' '.join(types_raw))
            if name.upper()=='NC' or (name.upper()=='RESERVED' and re.search(r'\bNC\b',raw)):typ='NC'
            result.append(dict(id=w[4],name=name,type=typ,part='A',side='',group='',page=number,
                source=str(Path(path).resolve()),raw=raw,confidence=.9,conflicts=[]))
    return result


def extract_pdf(path, progress=lambda msg: None, package=None):
    from gd5f1gm7 import PDF_SHA256, local_pins
    if Path(path).is_file() and hashlib.sha256(Path(path).read_bytes()).hexdigest() == PDF_SHA256:
        return local_pins(path, package)
    from reviewed_lga import project as reviewed_lga_project
    reviewed_lga = reviewed_lga_project(path, package) if Path(path).is_file() else None
    if reviewed_lga:
        return reviewed_lga['pins']
    """Text tables first. Preserve page, bbox and conflicting observations."""
    from connector_profile import profile as connector_profile
    connector=connector_profile(path) if Path(path).is_file() else None
    if connector:return connector['pins']
    from polygon_smd import profile as polygon_profile
    reviewed=polygon_profile(path, package) if Path(path).is_file() else None
    if reviewed:return reviewed['pins']
    import pdfplumber
    observations = []
    text_pages = 0
    table_count = 0
    with pdfplumber.open(path) as pdf:
        previous = None
        for number, page in enumerate(pdf.pages, 1):
            page_start = len(observations)
            progress(f'正在读取规格书：第 {number} / {len(pdf.pages)} 页')
            tables = page.find_tables({'snap_tolerance': 4})
            table_count += len(tables)
            for table in tables:
                rows = table.extract()
                if not rows:
                    continue
                columns = None
                start = 0
                for index, row in enumerate(rows[:3]):
                    head = [re.sub(r'\s+', ' ', c or '').strip().lower() for c in row]
                    head = [re.sub(r'(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])', '', c) for c in head]
                    def locate(pattern):
                        return next((i for i, c in enumerate(head) if re.fullmatch(pattern, c)), None)
                    ident = locate(r'(?:pin|pad|ball)(?:\s*(?:no\.?|number|#|num\.?))?\.?|引脚(?:编号|号)?|管脚(?:编号|号)?|球号|编号')
                    name = locate(r'(?:pin |signal |pad |ball )?name|signal|symbol|引脚名称|信号名称|信号名|管脚名称')
                    typ = locate(r'(?:pin |signal )?type|i\s*/\s*o(?:\s*type)?|io|类型|引脚类型')
                    if ident is not None and name is not None:
                        columns = (ident, name, typ)
                        previous = (columns, len(row), number)
                        start = index + 1
                        break
                # A headerless continuation must begin with a pin row.
                # Equal column counts alone also match unrelated tables.
                if columns is None and previous and previous[2] in (number - 1, number):
                    cols, width, _ = previous
                    ident, name, _ = cols
                    first = next((row for row in rows if any((cell or '').strip() for cell in row)), [])
                    if (len(first) == width
                            and PIN_RE.fullmatch(re.sub(r'\s+', '', first[ident] or '').upper())
                            and (first[name] or '').strip()):
                        columns = cols
                if columns is None:
                    continue
                ident, name, typ = columns
                for row in rows[start:]:
                    if max(ident, name) >= len(row):
                        continue
                    pid = re.sub(r'\s+', '', row[ident] or '').upper()
                    pname = re.sub(r'\s+', '', row[name] or '')
                    if not PIN_RE.fullmatch(pid) or not pname or pname == '\\':
                        continue
                    raw_type = row[typ] if typ is not None and typ < len(row) else ''
                    resolved_type = pin_type(raw_type)
                    if not resolved_type and pname.upper() == 'NC':
                        resolved_type = 'NC'
                    observations.append(dict(id=pid, name=pname, type=resolved_type, part='A',
                        side='', group='', page=number, bbox=list(table.bbox),
                        source=str(Path(path).resolve()), raw=' | '.join(c or '' for c in row),
                        confidence=0.9, conflicts=[]))
            # Text fallback restricted to pin-description pages; never replace table results.
            text = page.extract_text() or ''
            if text.strip():
                text_pages += 1
            if len(observations) == page_start and re.search(r'pin descriptions?|pad configuration|pin assignment|引脚说明|引脚描述', text, re.I):
                for line in text.splitlines():
                    match = re.match(r'^\s*([A-Z]{1,3}\d+|\d+|EP)\s+([A-Za-z][\w/+.\-]*)\s+(.+)$', line)
                    if match and PIN_RE.fullmatch(match[1]):
                        typ = pin_type(match[3])
                        if typ:
                            observations.append(dict(id=match[1], name=match[2], type=typ, part='A',
                                side='', group='', page=number, source=str(Path(path).resolve()),
                                raw=line, confidence=0.65, conflicts=[]))
    # PDF line art and watermarks can merge cells. Parse vertically stored
    # description tables using native text order, only after an explicit header.
    import fitz
    from contextlib import nullcontext
    with (fitz.open(path) if Path(path).is_file() else nullcontext([])) as native:
        package_pages={};current=None
        for number,page in enumerate(native,1):
            text=page.get_text()
            section=re.search(r'^\s*1\.3\.[12]\.[ \t]*(CSP|PLCC)[ \t]*$',text,re.I|re.M)
            if section:current=section[1].upper()
            if current:package_pages[number]=current
        available=set(package_pages.values())
        if len(available)>1 and package is None:
            raise PackageSelectionRequired(package_pages)
        if package and available and package.upper() not in available:raise ValueError('规格书中没有所选封装版本')
        for number, page in enumerate(native, 1):
            chinese=chinese_signal_pins(page,number,path)
            if chinese:
                observations=[p for p in observations if p['page']!=number]
                observations.extend(chinese)
            positioned = positioned_signal_pins(page, number, path)
            if positioned:
                replaced = {p['id'] for p in positioned}
                observations = [p for p in observations if p['page']!=number or p['id'] not in replaced]
                observations.extend(positioned)
            text = page.get_text()
            header = re.search(r'Pin\s+Name\s+Type\s+A/D\s+Description', text)
            if not header:
                continue
            body = text[header.end():]
            # NC rows may leave A/D empty; bidirectional types also use a
            # backslash in manufacturer PDFs. Do not require the A/D cell.
            pattern = r'(?m)^([A-Z]{1,3}[1-9]\d*)[ \t]*\n\s*([A-Za-z][\w/+.\-]*)[ \t]*\n\s*(Ground|Power(?:/NC)?|Input\s*[/\\]\s*Output|Input(?:/NC)?|Output|NC)[ \t]*\n'
            matches = list(re.finditer(pattern, body))
            if not matches:
                continue
            observations = [p for p in observations if p['page'] != number]
            for index, match in enumerate(matches):
                raw = body[match.start():matches[index+1].start() if index+1<len(matches) else len(body)].strip()
                typ = pin_type(match[3])
                # Explicit model-specific NC instruction overrides a shared-family label.
                nc_model = re.search(r'NC for ([A-Z]+[0-9]+)', raw)
                if nc_model and re.search(r'\b'+re.escape(nc_model[1])+r'\b', text[:header.start()]):
                    typ = 'NC'
                observations.append(dict(id=match[1], name=match[2], type=typ, part='A',
                    side='', group='', page=number, source=str(Path(path).resolve()),
                    raw=raw, confidence=.9, conflicts=[]))
        if package and package_pages:
            observations=[p for p in observations if package_pages.get(p['page'])==package.upper()]
        if package and package_pages and 'SC8238' in native[0].get_text():
            expected = {'CSP': {f'{row}{col}' for row in 'ABCDEF' for col in range(1, 8)} - {'B4'},
                        'PLCC': {str(pin) for pin in range(1, 49)}}.get(package.upper())
            if expected and {pin['id'] for pin in observations} != expected:
                raise PinTableNotFound(f'SC8238 {package} 引脚表未提取完整，请核对后补充 CSV。')
    found = OrderedDict()
    for pin in observations:
        old = found.get(pin['id'])
        if old is None:
            found[pin['id']] = pin
        elif (old['name'], old['type']) != (pin['name'], pin['type']):
            old['conflicts'].append(dict(name=pin['name'], type=pin['type'], page=pin['page'], raw=pin['raw']))
    if not found:
        reason = ('未检测到可提取的文字，可能是扫描件；当前尚不支持扫描 PDF 的引脚表 OCR。'
                  if not text_pages else
                  'PDF 中有文字，但未识别到受支持的引脚表结构；这不代表它是扫描件。')
        raise PinTableNotFound(f'未能提取引脚表：{Path(path).name}\n\n{reason}\n'
                         f'检测结果：{text_pages} 个页面含文字，{table_count} 个候选表格。\n\n'
                         '请提供这份 PDF 以适配格式，或暂时导入含脚号、名称、类型的 CSV。')
    return list(found.values())


def high_speed(name):
    return bool(re.fullmatch(r'(?:M\d+(?:C|D\d+)[PN]|MD(?:[PN]\d*|\d+[PN])|MC[PN]|MIPI\w*|D[0-9]+[PN]|CLK[PN]|CK[PN])', name.upper().removesuffix('/NC')))


def signal_order(pin):
    name = pin['name'].upper().removesuffix('/NC')
    port = re.fullmatch(r'M(\d+)(C|D(\d+))([PN])', name)
    if port:
        return (-1, int(port[1]), -1 if port[2] == 'C' else int(port[3]), 0 if port[4] == 'N' else 1)
    clock = bool(re.match(r'^(?:MC[PN]|CLK[PN]|CK[PN])$', name))
    pair = re.match(r'^(.*?)([PN])(?:_?(\d+))?$', name)
    pair2 = re.match(r'^(MD)([PN])(\d+)$', name)
    lane = re.match(r'^(?:MD|D)(\d+)([PN])$', name)
    if lane:
        return (1, natural(lane[1]), 0 if lane[2] == 'N' else 1, natural(pin['id']))
    if pair2:
        return (1, natural(pair2[3]), 0 if pair2[2] == 'N' else 1, natural(pin['id']))
    if pair:
        return (0 if clock else 2, natural(pair[1] + (pair[3] or '')), 0 if pair[2] == 'N' else 1, natural(pin['id']))
    priorities = {'RESET': 0, 'RST': 0, 'XSHUTDOWN': 1, 'PWDN': 2, 'MCLK': 3, 'INCLK': 3, 'SCL': 4, 'SBCL': 4, 'SDA': 5, 'SBDATA': 5}
    return (3, ((1, priorities.get(name, 10)),) + natural(name), 0, natural(pin['id']))


LAYOUT_PROFILES={'auto':'自动推荐','sensor':'图像传感器','power':'电源管理','flash':'Flash 存储器','generic':'通用 IC','simple':'按脚号排列','connector':'连接器 · 奇左偶右'}


def recommended_profile(project):
    names={p.get('name','').upper() for p in project['pins']}
    identity=' '.join(str(project.get(k,'')) for k in ('device','footprint'))
    if ((project.get('pcb') or {}).get('spec') or {}).get('family')=='connector' or (names and all(p.get('type')=='PASS' for p in project['pins'])):return 'connector'
    flash_names = {token for name in names for token in re.findall(r'[A-Z0-9]+', name)}
    flash_identity = re.search(r'\b(?:FLASH|SPI[- ]?(?:NAND|NOR)|W25[QN]|GD25|GD5F|MX25|MT25|AT25|EN25|XT25|BY25|FM25|IS25|S25FL|S25FS|N25Q|M25P)', identity, re.I)
    serial_flash = ({'CS', 'VCC', 'VSS'} <= flash_names
                    and bool(flash_names & {'SCK', 'SCLK'})
                    and bool(flash_names & {'SI', 'SIO0', 'SO', 'SIO1', 'IO0', 'IO1'}))
    if flash_identity or serial_flash:return 'flash'
    regulator = (names & {'VIN', 'IN', 'PVIN'} and names & {'SW', 'LX', 'PH'}
                 and names & {'FB', 'VFB', 'VSENSE'})
    if re.search(r'TPS54\d+',identity,re.I) or regulator:return 'power'
    if any(high_speed(n) for n in names) or re.search(r'\b(?:GC\d{4}|SC\d{4}|OS04A10|IMX\d+)\b',identity,re.I):return 'sensor'
    return 'generic'


def effective_profile(project):
    chosen=project.get('profile','sensor')
    if chosen not in LAYOUT_PROFILES:raise ValueError('未知符号布局模板')
    return recommended_profile(project) if chosen=='auto' else chosen


def layout_rule(project):
    chosen=effective_profile(project)
    rules={'sensor':'上电源 · 下 GND｜左控制 · 右 MIPI',
           'power':'上供电 · 下地｜左控制 · 右输出/反馈',
           'flash':'左侧 CS、SO、WP、VSS 与 EPAD｜右侧 VCC、HOLD、SCK、SI',
           'generic':'上电源 · 下地｜左输入/双向 · 右输出',
           'simple':'按脚号两侧排列｜EP 单独置底','connector':'奇数左 · 偶数右｜按脚号由上到下'}
    return dict(profile=chosen,label=LAYOUT_PROFILES[chosen],recommended=LAYOUT_PROFILES[recommended_profile(project)],rule=rules[chosen])


def auto_layout(project):
    project.pop('symbol_layout',None)
    pins = project['pins']
    profile=effective_profile(project)
    if profile=='connector':
        for p in pins:
            p.update(side='LEFT' if int(p['id'])%2 else 'RIGHT',group='连接器')
        # Capture/SVG use +Y down: ascending IDs must be placed first.
        pins.sort(key=lambda p:(SIDES.index(p['side']),int(p['id'])))
        return
    if profile == 'flash':
        def flash_side_rank(pin):
            name = pin['name'].upper()
            tokens = set(re.findall(r'[A-Z0-9]+', name))
            pin_id = pin['id'].upper()
            if tokens & {'EP', 'EPAD', 'THERMAL', 'THERMALPAD', 'EXPOSEDPAD'} or pin_id.startswith(('EP', 'PAD')):
                return 'LEFT', 50
            if tokens & {'CS', 'CSN', 'CHIPSELECT', 'CHIPSELECTN'}:
                return 'LEFT', 0
            if tokens & {'SO', 'SIO1', 'IO1', 'DO', 'DATAOUT'}:
                return 'LEFT', 10
            if tokens & {'WP', 'WPN', 'SIO2', 'IO2', 'WRITEPROTECT'}:
                return 'LEFT', 20
            if tokens & {'VSS', 'GND', 'VSS1', 'VSS2'}:
                return 'LEFT', 30
            if tokens & {'VCC', 'VDD', 'VCCQ', 'VDDQ'}:
                return 'RIGHT', 0
            if tokens & {'HOLD', 'HOLDN', 'RESET', 'RESETN', 'SIO3', 'IO3'}:
                return 'RIGHT', 10
            if tokens & {'SCK', 'SCLK', 'CLK', 'CLOCK'}:
                return 'RIGHT', 20
            if tokens & {'SI', 'SIO0', 'IO0', 'DI', 'DATAIN'}:
                return 'RIGHT', 30
            if pin['type'] == 'NC' or name == 'NC':
                return 'BOT', 0
            return ('RIGHT', 40) if pin['type'] in ('OUT', 'IO') else ('LEFT', 40)
        for pin in pins:
            side, rank = flash_side_rank(pin)
            pin.update(side=side, group='Flash')
            pin['_flash_rank'] = rank
        pins.sort(key=lambda pin:(SIDES.index(pin['side']), pin.pop('_flash_rank'),
                                  natural(pin['id'])))
        return
    if profile == 'simple':
        exposed = [p for p in pins if re.fullmatch(r'(?:EP|PAD)\d*', p['id'])]
        ordered = sorted([p for p in pins if p not in exposed], key=lambda p: natural(p['id']))
        half = math.ceil(len(ordered) / 2)
        left = ordered[:half][::-1]
        right = ordered[half:]
        for p in left:
            p.update(side='LEFT', group='引脚')
        for p in right:
            p.update(side='RIGHT', group='引脚')
        for p in exposed:
            p.update(side='BOT', group='裸露焊盘')
        project['pins'] = left + right + exposed
        return
    if profile in ('power','generic'):
        for p in pins:
            typ=p['type'];name=p['name'].upper()
            if typ in ('GND','NC'):
                side='BOT';group=name if typ=='GND' else 'NC'
            elif typ=='PWR' or (profile=='power' and name in ('BP5','VCC','VREG','VDD','INTVCC')):
                side='TOP';group=name
            elif profile=='power' and re.fullmatch(r'(?:SW|LX|PH)(?:[0-9]+)?',name):side='RIGHT';group='开关输出'
            elif profile=='power' and name in ('FB','VSENSE','VFB'):side='RIGHT';group='反馈'
            elif typ=='OUT':side='RIGHT' if profile=='generic' else 'LEFT';group='输出' if profile=='generic' else '控制与状态'
            else:side='LEFT';group='输入与双向' if profile=='generic' else '控制与状态'
            p.update(side=side,group=group)
        pins.sort(key=lambda p:(SIDES.index(p['side']),
            ({'VIN':0,'BP5':1,'BOOT':2}.get(p['group'],1) if profile=='power' and p['side']=='TOP' else 0 if p['group']=='开关输出' else 1 if p['group']=='反馈' else 0),
            natural(p['group']),natural(p['id'])))
        return
    for p in pins:
        typ = p['type']
        side = 'TOP' if typ == 'PWR' else 'BOT' if typ in ('GND', 'NC') else 'RIGHT' if high_speed(p['name']) else 'LEFT'
        group = re.sub(r'_\d+$', '', p['name']) if typ in ('PWR', 'GND') else 'NC' if typ == 'NC' else 'MIPI' if side == 'RIGHT' else '信号'
        p.update(side=side, group=group)
    pins.sort(key=lambda p: (SIDES.index(p['side']),
                            (1 if p['type'] == 'NC' else 0),
                            natural(p['group']), signal_order(p)))


def issues(project):
    from reviewed_ic import import_findings

    result = []
    def add(key, text, pin='', blocking=False):
        result.append(dict(key=key, text=text, pin=pin, blocking=blocking))
    if not project['pins']:
        add('empty', '先导入规格书或引脚表', blocking=True)
    for key, message, blocking in import_findings(project):
        add('datasheet-preflight:' + key, message, blocking=blocking)
    ids = Counter(p['id'] for p in project['pins'])
    for pin in project['pins']:
        pid = pin['id']
        if not re.fullmatch(r'[A-Z]{1,2}',pin.get('part','A')):
            add('part-format:' + pid, f'{pid}：PART 名请使用 A～Z 或 AA～ZZ', pid, True)
        if pin.get('part', 'A') not in project.get('parts', {'A': '主单元'}):
            add('part:' + pid, f'{pid}：所属 PART 不存在', pid, True)
        if ids[pid] > 1:
            add('duplicate:' + pid, f'{pid}：脚号重复，请修正', pid, True)
        if not PIN_RE.fullmatch(pid):
            add('id:' + pid, f'{pid}：请核对脚号格式', pid, True)
        if not pin['name'].strip() or re.search(r'[\x00-\x1f|]', pin['name']):
            add('name:' + pid, f'{pid}：名称为空或含控制字符 / 分隔符', pid, True)
        if pin['type'] not in TYPES:
            add('type:' + pid, f'{pid}：请选择电气类型', pid, True)
        if pin['side'] not in SIDES:
            add('side:' + pid, f'{pid}：请选择位置', pid, True)
        if pin.get('conflicts'):
            signature = hashlib.sha256(json.dumps([pin['name'], pin['type'], pin['conflicts']], ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:12]
            add(f'conflict:{pid}:{signature}', f'{pid}：规格书出现不同定义，请对照原文', pid)
        if pin.get('confidence', 1) < 0.8:
            add('confidence:' + pid + ':' + pin['name'], f'{pid}：来自文本行推断，请核对原文', pid)
    for reference in project.get('references', []):
        add('reference:' + reference['id'], f'截图布局：匹配 {reference["matched"]} 脚，未匹配 {reference["unmatched"]} 脚；请检查预览后确认')
    if project.get('ai_extraction'):
        add('ai-extraction:' + project['ai_extraction'], 'AI 补录的引脚请逐项对照原规格书页码、名称和电气类型')
    expected = project.get('expected_count')
    if expected and expected != len(project['pins']):
        add(f'count:{expected}:{len(project["pins"])}', f'预期 {expected} 脚，当前 {len(project["pins"])} 脚，请核对空白球位 / EP', blocking=True)
    for source in project.get('sources', []):
        if source['path'].lower().endswith('.pdf'):
            signature = hashlib.sha256(json.dumps([(p['id'], p['name'], p['type']) for p in project['pins']], ensure_ascii=False).encode()).hexdigest()[:12]
            add('coverage:' + source['sha256'] + ':' + signature,
                '请确认规格书的引脚总数及空白球位；文字抽取无法独立证明没有漏脚')
    reviewed = set(project.get('reviewed', []))
    return [r for r in result if r['blocking'] or r['key'] not in reviewed]


def config(project, env):
    device = project['device'].strip()
    if not re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]{0,79}', device) or device.endswith('.'):
        raise ValueError('器件名请使用字母、数字、下划线、短横线或点（最多 80 字符）')
    if device.upper().split('.')[0] in {'CON', 'PRN', 'AUX', 'NUL', *('COM' + str(i) for i in range(1, 10)), *('LPT' + str(i) for i in range(1, 10))}:
        raise ValueError('器件名不能使用 Windows 保留名称')
    if not project['footprint'].strip():
        raise ValueError('请填写 PCB 封装名；不确定时可先预览')
    blocking = [i for i in issues(project) if i['blocking']]
    if blocking:
        raise ValueError(blocking[0]['text'])
    groups = {}
    for side in SIDES:
        collected = []
        # Preserve explicit list order (including drag edits); separate consecutive groups.
        for pin in (p for p in project['pins'] if p['side'] == side):
            label = pin['group'] or '引脚'
            if collected and collected[-1][0] == label:
                collected[-1][1].append(pin['id'])
            else:
                collected.append((label, [pin['id']]))
        groups[side] = collected
    pitch = int(project['pitch'])
    if pitch < 10 or pitch % 10:
        raise ValueError('间距必须是正的 10 MIL 整数倍')
    def span(side):
        return max(0, sum(len(g[1]) for g in groups[side]) - 1 + max(0, len(groups[side]) - 1)) * pitch
    # Label lengths require room along the inside normal, not wider pin spacing.
    horizontal = max((len(p['name']) for p in project['pins'] if p['side'] in ('LEFT', 'RIGHT')), default=4) * 6
    vertical = max((len(p['name']) for p in project['pins'] if p['side'] in ('TOP', 'BOT')), default=4) * 6
    margin_y = math.ceil(max(60, vertical + 40) / 10) * 10
    margin_x = math.ceil(max(60, horizontal + 40) / 10) * 10
    round20 = lambda n: math.ceil(n / 20) * 20
    width = round20(max(260, max(span('TOP'), span('BOT')) + 2 * margin_x, 2 * horizontal + 120))
    height = round20(max(260, max(span('LEFT'), span('RIGHT')) + 2 * margin_y, 2 * vertical + 120))
    flash = effective_profile(project) == 'flash'
    if flash and not groups['TOP'] and not groups['BOT']:
        labels = [max((len(pin['name']) for pin in project['pins'] if pin['side'] == side), default=0)
                  for side in ('LEFT', 'RIGHT')]
        width = round20(max(140, 7 * sum(labels) + 30))
        margin_y = 30
        height = round20(max(100, max(span('LEFT'), span('RIGHT')) + 2 * margin_y + pitch))
    manual=project.get('symbol_layout',{})
    if manual:
        width,height=manual['frame']
        if any(not isinstance(v,int) or isinstance(v,bool) or v<100 or v>32760 or v%10 for v in (width,height)):
            raise ValueError('外框宽高必须是 100～32760 MIL 内的 10 MIL 整数倍')
    return dict(device=device, part_suffix='Normal', out_lib=device + '.OLB',
                pcb_footprint=project['footprint'].strip(), ref_des='U',
                src_lib=env['src_lib'].replace('\\', '/'), src_part=env['src_part'],
                dll_path=env['dll'].replace('\\', '/'), tcl_pkg='DboTclWriteBasic',
                layout_style='grouped', MASTER={p['id']: (
                    manual.get('names',{}).get(p['id'],{}).get('resolved',p['name'])
                    if manual.get('names',{}).get(p['id'],{}).get('base')==p['name'] else p['name'],p['type']) for p in project['pins']},
                W=width, H=height, Y0=margin_y, PITCH=pitch, GAP=1,PIN_LENGTH=project.get('symbol_pin_length',30),
                ALIGN_SIDE_TOP=flash,
                REF_POS=(width // 2, -20 if flash else -40 if project.get('symbol_graphics') else height // 2 - 20),
                VAL_POS=(width // 2, height + 20 if flash else -20 if project.get('symbol_graphics') else height // 2 + 20),
                DROP_BALLS=set(), DROP_NC=False,
                MANUAL_PINS={p['id']:manual['pins'][p['id']] for p in project['pins']} if manual else {}, **groups)


def layout(project, env):
    cfg = config(project, env)
    return cfg, generator.build(cfg, dry_run=True)


def part_ids(project):
    used = {p.get('part', 'A') for p in project['pins']}
    return [key for key in project.get('parts', {'A': '主单元'}) if key in used] or ['A']


def subproject(project, part):
    import copy
    result = copy.deepcopy(project)
    result['pins'] = [p for p in result['pins'] if p.get('part', 'A') == part]
    result['expected_count'] = None
    result['references'] = []
    return result


def split_parts(project, maximum=64):
    project.pop('symbol_layout',None)
    if maximum < 8 or maximum > 500:
        raise ValueError('每个 PART 的脚数上限请设为 8～500')
    buckets = OrderedDict()
    for pin in project['pins']:
        category = '电源与地' if pin['type'] in ('PWR','GND','NC') else '高速接口' if high_speed(pin['name']) else '控制与信号'
        buckets.setdefault(category, []).append(pin)
    parts = {}
    count = 0
    for category, pins in buckets.items():
        chunks = []
        for pin in pins:
            if not chunks or len(chunks[-1]) >= maximum:
                # Never split an adjacent differential pair between two parts.
                paired = bool(chunks and re.sub(r'[PN](?=\d*$)', '', pin['name']) == re.sub(r'[PN](?=\d*$)', '', chunks[-1][-1]['name']))
                if not paired:
                    chunks.append([])
            chunks[-1].append(pin)
        for index, chunk in enumerate(chunks):
            label = chr(65 + count) if count < 26 else 'A' + chr(65 + count - 26)
            if count >= 52:
                raise ValueError('当前最多支持 52 个 PART')
            parts[label] = category + (f' {index+1}' if len(chunks)>1 else '')
            for pin in chunk:
                pin['part'] = label
            count += 1
    project['parts'] = parts or {'A':'主单元'}


def section_layouts(project, env):
    # Resolve names globally before splitting, so duplicate power pins remain unique.
    naming_project=dict(project)
    if len(part_ids(project)) > 1:
        naming_project.pop('symbol_layout',None)
    _, all_pins = layout(naming_project, env)
    names = {p[0]: p[1] for p in all_pins}
    for pin in project['pins']:
        saved=project.get('symbol_layout',{}).get('names',{}).get(pin['id'],{})
        if saved.get('base')==pin['name']:names[pin['id']]=saved['resolved']
    sections = []
    for section in part_ids(project):
        part = subproject(project, section)
        for pin in part['pins']:
            pin['name'] = names[pin['id']]
        cfg = config(part, env)
        cfg['device'] = project['device'] + ' ' + section
        cfg['package_name'] = project['device']
        cfg['out_lib'] = project['device'] + '.OLB'
        sections.append((section, cfg))
    width = max(cfg['W'] for _, cfg in sections)
    height = max(cfg['H'] for _, cfg in sections)
    for _, cfg in sections:
        ref_y, value_y = (-20,height+20) if cfg.get('ALIGN_SIDE_TOP') else (height//2-20,height//2+20)
        cfg.update(W=width, H=height, REF_POS=(width//2,ref_y), VAL_POS=(width//2,value_y))
    return [(section, cfg, generator.build(cfg, dry_run=True)) for section, cfg in sections]


def edit_symbol_geometry(project, env, data):
    """Freeze current section coordinates; edits remain on Capture's 10 mil grid."""
    sections=section_layouts(project,env)
    if not project.get('symbol_layout'):
        positions={};names={};base_names={p['id']:p['name'] for p in project['pins']}
        for _,cfg,pins in sections:
            for pid,name,_,x,y,hx,hy in pins:
                side='TOP' if hy<y else 'BOT' if hy>y else 'LEFT' if hx<x else 'RIGHT'
                positions[pid]=dict(side=side,offset=x if side in ('TOP','BOT') else y)
                names[pid]=dict(base=base_names[pid],resolved=name)
        project['symbol_layout']=dict(frame=[sections[0][1]['W'],sections[0][1]['H']],pins=positions,names=names)
    manual=project['symbol_layout']
    def grid(value):
        if isinstance(value,bool):raise ValueError('请输入有效的 MIL 数值')
        value=float(value)
        if not math.isfinite(value):raise ValueError('请输入有效的 MIL 数值')
        return math.floor(value/10+.5)*10
    if 'frame' in data:
        manual['frame']=[grid(v) for v in data['frame']]
        if len(manual['frame'])!=2:raise ValueError('外框需要宽和高')
    moves=data.get('moves', [data] if 'id' in data else [])
    if not isinstance(moves,list) or len({m['id'] for m in moves})!=len(moves):
        raise ValueError('批量移动的引脚不能重复')
    for move in moves:
        pin=next(p for p in project['pins'] if p['id']==move['id'])
        if move['side'] not in SIDES:raise ValueError('引脚方向无效')
        manual['pins'][pin['id']]=dict(side=move['side'],offset=grid(move['offset']))
        pin['side']=move['side']
    # Validate every section before accepting the transaction, including shrinking.
    section_layouts(project,env)


def export_svg(cfg, pins, path, graphics=None):
    from html import escape
    w, h = cfg['W'], cfg['H']
    lines = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="-100 -100 {w+200} {h+200}">',
             '<rect x="-100" y="-100" width="100%" height="100%" fill="#f8fafc"/>',
             '' if graphics else f'<rect width="{w}" height="{h}" fill="white" stroke="#344862"/>']
    if graphics:
        lines.extend(f'<line x1="{x}" y1="{y}" x2="{a}" y2="{b}" stroke="#344862" stroke-width="1.5"/>' for x,y,a,b in graphics['segments'])
        lines.extend(f'<text data-package-size="true" x="{t["x"]}" y="{t["y"]}" dominant-baseline="central" text-anchor="middle" font-family="Arial,sans-serif" font-size="{t["height"]}" fill="#344862">{escape(str(t["text"]))}</text>' for t in graphics.get('texts',[]))
    for pid, name, typ, x, y, hx, hy in pins:
        lines.append(f'<line x1="{x}" y1="{y}" x2="{hx}" y2="{hy}" stroke="#2563eb"/>')
        rotate = -90 if x == hx else 0
        tx = x + 5 if x == 0 else x - 5 if x == w else x
        ty = y + 8 if y == 0 else y - 8 if y == h else y
        anchor = 'end' if x == w or y == 0 else 'start'
        if not graphics or graphics.get('pin_names_visible',True):
            lines.append(f'<text x="{tx}" y="{ty}" font-family="sans-serif" font-size="6" text-anchor="{anchor}" transform="rotate({rotate},{tx},{ty})">{escape(name)}</text>')
        nx, ny = (x - 3, (y + hy) / 2) if x == hx else ((x + hx) / 2, y - 3)
        lines.append(f'<text x="{nx}" y="{ny}" text-anchor="middle" transform="rotate({rotate},{nx},{ny})" font-family="sans-serif" font-size="5" fill="#64748b">{escape(pid)}</text>')
    lines.append(f'<text x="{w/2}" y="{-45 if graphics else h/2}" text-anchor="middle" font-family="sans-serif" font-size="12">{escape(cfg["device"])}</text></svg>')
    Path(path).write_text('\n'.join(lines), encoding='utf-8')
