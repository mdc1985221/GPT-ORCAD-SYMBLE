"""Source-locked SC465SL CSP-70, also the datum for the three-device layout."""
import json
from pathlib import Path
import re

DATASHEET = '7681e1b20219a9b7f9e60e8637ad2779bbdc556ffb88301267d82af082f6ee28'
GUIDE = 'da0977d8af6ace7b1ee87902a1b51dec122e49aa24384bbd5cb57755d92c71ff'
DIGESTS = {DATASHEET, GUIDE}
FOOTPRINT = 'SC465SL_CSP70_COMPAT'


def project(path, selector=None):
    import assistant_core as core

    source = core.source_record(path)
    digest = source['sha256']
    if digest not in DIGESTS:
        return None
    if selector and re.sub('[^A-Z0-9]', '', str(selector).upper()) not in {
            'SC465SL', 'CSP', 'CSP70', '70PINCSP', 'SC465SLCS3NNH0', 'SC465SLCS3NFH0',
            FOOTPRINT.replace('_', '')}:
        raise ValueError('此版本的 SC465SL 为 70-pin CSP，请核对封装选项。')
    data = json.loads((Path(__file__).parent / 'templates/footprint/sc465sl.json').read_text(encoding='utf8'))
    mechanical_page = 48 if digest == DATASHEET else 10
    guide = digest == GUIDE
    notes = [
        'A1 左上。机械图背视水平镜像为 PCB 顶视，边距左 S3、右 S1、上 S2、下 S4。',
        '以 SC465SL 本体中心为原点，BGA 与光学中心同点 (+0.0400, +0.0742) mm。',
        '铜盘按球径 1:1 的工艺候选取 Ø0.300 mm。阻焊每侧 0.0508 mm、锡膏 Ø0.300 mm。需板厂及钢网验收。',
        '3D 采用标称总高 0.715 mm、球高 0.150 mm、玻璃 0.300 mm、玻璃下方至晶圆 0.0435 mm。',
        '感光区按手册 2560 × 1440 有效像素及 2.9 μm 像素间距计算，外圈按 2576 × 1456 阵列表示。',
        '图示边缘小方块、细框与背面方向标记为外观近似。',
    ]
    sources = [
        dict(page=mechanical_page, field='本体／高度／焊球及玻璃', text='A 8.650；B 5.650；C 0.715/0.660/0.770；SΦ 0.300；C1 0.150；C3 0.300；C5 0.0435 mm'),
        dict(page=mechanical_page + 1, field='球距及顶视边距', text='J1 0.700；J2 0.600；S3 0.865；S1 0.785；S2 0.9508；S4 1.0992 mm'),
        dict(page=9 if guide else 10, field='顶视球图', text='A–G / 1–11，70 球，7 空位含 D4/D5/D7/D8/E6/E8/E9'),
    ]
    spec = dict(name=FOOTPRINT, device='SC465SL', manufacturer='SmartSens', descr='SC465SL CSP-70 baseline, PCB top view, mm',
                package_family='sensor', package_label='CSP-70', body=[8.650, 5.650], pitch=[.700, .600],
                rows='ABCDEFG', cols=11, missing=['D4','D5','D7','D8','E6','E8','E9'],
                ball_dia=.300, pad_dia=.300, ball_height=.150, mask_margin=.0508, paste_dia=.300,
                courtyard_excess=.25, kicad_version=6, height_nominal=.715, height_min=.660, height_max=.770,
                edge=dict(left_to_col1=.865, right_to_colN=.785, top_to_rowA=.9508, bottom_to_rowN=1.0992),
                centers=dict(BGA=[.0400,.0742], OPT=[.0400,.0742]), glass_thickness=.300,
                top_to_wafer=.3435, sensor_array=[7.424,4.176], die_size=[7.4704,4.2224],
                source_pdf_sha256=digest, sources=sources, notes=notes,
                orientation_source='SC465SL Figure 5-1: A1 upper left, S3 left, S1 right',
                appearance_profile=dict(revision=1, accuracy='appearance_only', notice=notes[-1],
                    perimeter_frames=[[.055,.067,.969,.901],[.042,.046,.978,.915]],
                    edge_features=[[x,y,x+.009,y+.014] for y in (.019,.963)
                                   for x in (.045,.062,.080,.180,.195,.210,.275,.290,.360,.410,.485,.625,.640,.724,.825,.852,.938)],
                    back_marker=[[.37,.50],[.40,.50],[.37,.53]]))
    result = core.new_project()
    pins = [dict(id=pin, name=name, type=typ, part='A', side='', group='',
                 page=page-int(guide), source='SC465SL 引脚表', raw=f'{pin} {name}')
            for pin,(name,typ,page) in data.items()]
    result.update(device='SC465SL', manufacturer='SmartSens', footprint=FOOTPRINT,
                  library_category='ic-sensor', profile='sensor', pitch=20, expected_count=70,
                  pins=pins, sources=[source], selected_package='CSP-70',
                  template_match=dict(status='confirmed', sha256=digest, candidates=['SC465SL']),
                  pcb=dict(spec=spec, confirmed=False, notes=notes, sources=sources, needs=[]))
    arrange(result)
    return result


DVDD = 'A10 B1 G6 A5 A8 E4 D1 E7 F1'
DOVDD = 'A3 A2 F6'
AVDD = 'C2 B10 F11 C11 B8'
GND = 'G11 B11 E5 E11 E1 C1 C8 C9 C10 D2 A11 D3 D6 D9 D10 D11 B2 G1 F9 B5 A1'
MIPI = 'G5 F5 G7 F7 G4 F4 G8 F8 G3 F3'


def arrange(project, compatible=False):
    """Order the four sides like the application diagram, on the 10 MIL grid."""
    top = [(DVDD, 90), (DOVDD + (' E3' if compatible else ''), 420),
           (AVDD + (' C5' if compatible else ''), 610)]
    left = [('B4 C4 A4 C7 A7 B7 C3', 50), ('F10 G10 E10 A9', 360)]
    bottom = [(GND, 70), ('C6 B6 A6' if compatible else 'B6 A6', 760)]
    right = [(MIPI, 90), ('E2 F2 G2 B3 B9 G9' if compatible else 'B9 B3 C5 C6 E2 E3 F2 G2 G9', 430)]
    layout, pins = {}, {p['id']: p for p in project['pins']}
    for side, groups in (('TOP',top),('LEFT',left),('BOT',bottom),('RIGHT',right)):
        for ids,start in groups:
            for offset,pin in enumerate(ids.split(),start=0):
                layout[pin] = dict(side=side, offset=start+offset*30)
                pins[pin].update(side=side, group=pins[pin]['name'])
    assert layout.keys() == pins.keys()
    project['symbol_layout'] = dict(frame=[900,730], pins=layout)
