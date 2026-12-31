"""Mechanical and pin evidence for GigaDevice GD5F1GM7 Rev 1.1."""
import re

from assistant_core import PackageSelectionRequired


PDF_SHA256 = '3954eb2f92cd0b936ac6981a08662a842b29d949a59b3a7cbf4ed120b5792d84'
PACKAGES = (
    ('WSON8 8x6 mm', 62, 'Y'),
    ('WSON8 6x5 mm', 63, 'W'),
    ('TFBGA24 6x8 mm', 64, 'B'),
)

WSON_PINS = (
    ('1','CS#','IN'), ('2','SO/SIO1','IO'), ('3','WP#/SIO2','IO'), ('4','VSS','GND'),
    ('5','SI/SIO0','IO'), ('6','SCLK','IN'), ('7','HOLD#/SIO3','IO'), ('8','VCC','PWR'),
)
BGA_SIGNALS = dict(zip(
    ('C2','D2','C4','B3','D3','B2','D4','B4','C3'),
    [(name,kind) for _,name,kind in WSON_PINS]+[('DQS','OUT')], strict=True))
BGA_IDS = [f'{row}{column}' for row in 'ABCDE' for column in range(1,6) if (row,column)!=('A',1)]
EXPOSED_PIN = ('9', 'EP', 'PASS')


def local_pins(path, package):
    _, page, code = select(package)
    records = [(ident,*BGA_SIGNALS.get(ident, ('NC','NC'))) for ident in BGA_IDS] if code=='B' else (*WSON_PINS, EXPOSED_PIN)
    pins = [dict(id=ident,name=name,type=kind,part='A',side='',group='',page=6,
                 source=str(path),raw=f'p6 Figure 2-1 · {ident} {name}; p7 electrical type',
                 confidence=1.0,conflicts=[]) for ident,name,kind in records]
    if code != 'B':
        pins[-1].update(page=page, raw=f'p{page} · D2/E2 裸露金属。9 为本库 EP 编号，原厂未标电气接法。')
    return pins


def select(package):
    normalized = re.sub(r'[^A-Z0-9]', '', (package or '').upper())
    for name, page, code in PACKAGES:
        aliases = {re.sub(r'[^A-Z0-9]', '', name.upper()), code}
        aliases.update(f'GD5F1GM7{voltage}E{code}IG' for voltage in 'UR')
        if code == 'B':
            aliases.add('TFBGA24')
        if normalized in aliases:
            return name, page, code
    raise PackageSelectionRequired({}, options=[dict(name=name, page=page) for name,page,_ in PACKAGES])


def inspect_wson(text, name, page):
    from standard_smd import rect
    raw = text.split('Inch', 1)[0]
    if not all(word in raw for word in ('Bottom View', 'Top View', 'Dimensions', 'mm')):
        raise ValueError('WSON 机械图缺少顶视或毫米表')
    table = re.search(r'\bMin\s+(.*?)\bNom\s+(.*?)\bMax\s+(.*)', raw, re.S)
    if not table:
        raise ValueError('WSON 机械图缺少尺寸公差')
    symbols = ('A', 'A1', 'c', 'b', 'D', 'D2', 'E', 'E2', 'e', 'L')
    rows = [list(map(float, re.findall(r'\d+(?:\.\d+)?', row))) for row in table.groups()]
    if [len(row) for row in rows] != [10, 9, 9]:
        raise ValueError('WSON 机械图的尺寸表列数不一致')
    # The pitch cell spans all three rows. PDF text assigns it to the first row.
    pitch_value = rows[0][8]
    for row in rows[1:]:
        row.insert(8, pitch_value)
    low, nominal, high = [dict(zip(symbols,row)) for row in rows]
    width, height = nominal['D'], nominal['E']
    length, terminal_width, pitch = nominal['L'], nominal['b'], nominal['e']
    terminal_x = (width-length)/2
    pads, terminals = [], []
    for side, order in ((-1, (1,2,3,4)), (1, (8,7,6,5))):
        for index, ident in enumerate(order):
            x, y = side*terminal_x, (1.5-index)*pitch
            pads.append(dict(id=str(ident), xy=[x,y], mask_type='NSMD',
                             copper=[rect(x,y,length+.20,terminal_width+.10)],
                             mask=[rect(x,y,length+.30,terminal_width+.20)],
                             paste=[rect(x,y,length+.20,terminal_width+.10)]))
            terminals.append(dict(id=str(ident), outline=rect(x,y,length,terminal_width)))
    ep = rect(0,0,nominal['D2'],nominal['E2'])
    pads.append(dict(id=EXPOSED_PIN[0], xy=[0,0], mask_type='NSMD', copper=[ep],
                     mask=[rect(0,0,nominal['D2']+.10,nominal['E2']+.10)], paste=[ep]))
    terminals.append(dict(id=EXPOSED_PIN[0], outline=ep))
    sources = [dict(field=symbol, page=page, text=f'{low[symbol]:g} / {nominal[symbol]:g} / {high[symbol]:g} mm',
                    kind='datasheet', value=nominal[symbol], unit='mm') for symbol in symbols]
    sources[8]['text'] = f'{pitch_value:g} mm（共用单元格）'
    notes = [
        f'中心 EP 铜预览以机械图 D2 × E2 = {nominal["D2"]:g} × {nominal["E2"]:g} mm 为候选。'
        '脚号 9 为本库 EP 编号，原厂未标接法，请核对是否连接 VSS。',
        '规格书未列板端推荐图。外围铜尺寸、阻焊扩展及锡膏开口为工艺预设；中心锡膏覆盖率需核对。']
    spec = dict(kind='polygon_smd', family='leadless', revision=1,
                name='GD5F1GM7_WSON8_'+name.split()[1].upper(), package_label=name,
                descr='GigaDevice GD5F1GM7 Rev 1.1; top view, pin 1 upper left',
                body=[width,height], height_min=low['A'], height_max=high['A'], height_nominal=nominal['A'],
                courtyard_excess=.25, pads=pads, sources=sources, notes=notes,
                terminal_profile=dict(contours=terminals, total_height=nominal['A'],
                                      standoff=nominal['A1'], terminal_thickness=nominal['c'],
                                      documented=True,
                                      dimension_source=f'GD5F1GM7 Rev 1.1 p{page}',
                                      notice='端子按标称包络简化，中心裸露金属按尺寸矩形近似。'))
    return dict(device='GD5F1GM7', footprint=spec['name'], spec=spec, confirmed=False, sources=sources, notes=notes, needs=[],
                review_method='datasheet_candidate')


def inspect_bga(name, page):
    notes = ['第 6 页顶视图，A1 缺球，15 个实体 NC 球保留；第 64 页中心阵列间距 1.00 mm。',
             '规格书没有板端推荐尺寸。铜及锡膏 Ø0.32 mm 与阻焊每侧 +0.05 mm 为工艺预设。']
    sources = [
        dict(field='球位', page=6, text='Figure 2-1 顶视，A1 缺球'),
        dict(field='机械尺寸', page=page, text='D 6.00 / E 8.00 / e 1.00 / b 0.40 / A1 0.30 / A2 0.80 / A max 1.20 mm'),
        dict(field='总高', page=page, text='标称总高 = A1 0.30 + A2 0.80 = 1.10 mm'),
    ]
    spec = dict(name='GD5F1GM7_TFBGA24_6X8', package_label=name, descr='GD5F1GM7 Rev 1.1',
                package_family='bga', body=[6,8], pitch=[1,1], rows='ABCDE', cols=5, missing=['A1'],
                edge=dict(left_to_col1=1,right_to_colN=1,top_to_rowA=2,bottom_to_rowN=2),
                centers=dict(BGA=[0,0],OPT=[0,0]), ball_dia=.40,ball_height=.30,pad_dia=.32,paste_dia=.32,
                mask_margin=.05,height_nominal=1.10,height_max=1.20,courtyard_excess=.25,kicad_version=6,
                orientation_source='GD5F1GM7 Rev 1.1 p6 top view', notes=notes)
    return dict(spec=spec, confirmed=False, sources=sources, notes=notes, needs=[],
                review_method='datasheet_candidate')
