"""Pin and footprint profiles checked against complete public datasheet revisions."""
from pathlib import Path

STM32_SHA256 = '0596dd57693c93d214c9cb69186429883c853bad8650926def57c1ed3cdf2e9f'
TPS548D22_SHA256 = '23a8bbb33834dd137a48f056a25fcfef07e96c3472f263d032c5992eb606a09f'
TP4056_SHA256 = '10cf357f93b118dfc2154080f76f2440516f7b1881821dbbebfaf6b70338e4bf'
AMS1117_SHA256 = '189a2651878a87d590b768eaa9b44217a3fdf460352ce6ecaff127221282a3f0'
ULN2803AT_SHA256 = 'bc4fdcf88f72c131febfb6a85970c3d29f97f85899c134faa7edd9fdaa61c793'
TPOWER_TP4056_SHA256 = '21da38db9ab8233cf6485296f4bc4b18cc1041934a4cd65079e3e7e63bdb8e19'

IMPORT_REQUIREMENTS = {
    ULN2803AT_SHA256: dict(device='ULN2803AT', package='TSSOP-20', order_page=11, pin_page=2,
                           ids=frozenset(str(number) for number in range(1, 21))),
    TPOWER_TP4056_SHA256: dict(device='TP4056', package='SOP8-PP', order_page=2, pin_page=2,
                              unresolved='TPOWER TP4056 V1.3 第 7 页画有底部散热焊盘。'
                              '请按同厂家资料核对散热焊盘的电气归属。'),
}


def lock_import_package(digest, selected=None):
    rule = IMPORT_REQUIREMENTS.get(digest)
    if not rule:
        return selected
    package = rule['package']
    if selected and ''.join(c for c in selected.upper() if c.isalnum()) not in {
            ''.join(c for c in value.upper() if c.isalnum())
            for value in (package, rule['device'] + package, rule['device'])}:
        raise ValueError(f"{rule['device']} 第 {rule['order_page']} 页订购表对应 {package}。"
                         '请使用该封装，或导入实际订货型号的规格书。')
    return package


def import_findings(project):
    """Recheck evidence on every build, including previously saved PDF drafts."""
    identifiers = {pin['id'] for pin in project['pins']}
    for source in project.get('sources', []):
        digest = source.get('sha256')
        rule = IMPORT_REQUIREMENTS.get(digest)
        if not rule:
            continue
        if rule.get('ids') and identifiers != rule['ids']:
            yield digest, (f"{rule['device']} 第 {rule['order_page']} 页订购表对应 {rule['package']}。"
                           f"第 {rule['pin_page']} 页要求完整的 1–20 脚，请按该封装重新提取。"), True
        if rule.get('ids') and identifiers == rule['ids']:
            nc = {pin['id'] for pin in project['pins'] if pin['type'] == 'NC'}
            selected = project.get('selected_package')
            try:
                lock_import_package(digest, selected)
            except ValueError as exc:
                yield digest, str(exc), True
            else:
                if nc != {'10', '11'}:
                    yield digest, 'ULN2803AT 的 TSSOP-20 只有 10、11 脚为 NC。请对照第 2 页修正。', True
        if rule.get('unresolved'):
            ep = next((pin for pin in project['pins']
                       if pin['id'] in ('EP', 'EPAD', 'PAD', '9')), None)
            if ep is None:
                yield digest, rule['unresolved'] + '核对后可通过补录 CSV 加入对应脚号。', True
            else:
                yield f"{digest}:{ep['id']}:{ep['name']}:{ep['type']}", rule['unresolved'], False


def result(path, device, footprint, records, sources, *, spec=None, notes=(), needs=()):
    pins = [
        dict(id=str(pid), name=name, type=kind, part='A', side='', group='', page=page,
             source=str(path.resolve()), raw=f'p{page} {pid} {name}', confidence=1.0, conflicts=[])
        for pid, name, kind, page in sorted(records, key=lambda row: str(row[0]).zfill(5))
    ]
    pcb = dict(device=device, footprint=footprint, spec=spec, confirmed=False,
               sources=sources, notes=list(notes), needs=list(needs))
    return dict(pins=pins, pcb=pcb)


def stm32_lqfp48(path, package):
    from assistant_core import PackageSelectionRequired
    from standard_smd import rect

    # DS5319 is shared by several densities and package codes.
    if package is None:
        raise PackageSelectionRequired({}, options=[dict(name='STM32F103C8T6 / LQFP48', page=26)])
    if package.upper() not in ('LQFP48', 'STM32F103C8T6 / LQFP48'):
        raise ValueError('请选择已核对的 STM32F103C8T6 / LQFP48 版本')

    # Figure 8 and Table 5, LQFP48/UFQFPN48 column. Pin 5/6 names include
    # the GPIO aliases in the pinout drawing, with the types from Table 5.
    names = ('VBAT PC13-TAMPER-RTC PC14-OSC32_IN PC15-OSC32_OUT PD0-OSC_IN PD1-OSC_OUT '
             'NRST VSSA VDDA PA0-WKUP PA1 PA2 PA3 PA4 PA5 PA6 PA7 PB0 PB1 PB2 PB10 PB11 '
             'VSS_1 VDD_1 PB12 PB13 PB14 PB15 PA8 PA9 PA10 PA11 PA12 PA13 VSS_2 VDD_2 '
             'PA14 PA15 PB3 PB4 PB5 PB6 PB7 BOOT0 PB8 PB9 VSS_3 VDD_3').split()
    special_types = {1:'PWR', 5:'IN', 6:'OUT', 8:'GND', 9:'PWR', 23:'GND',
                     24:'PWR', 35:'GND', 36:'PWR', 44:'IN', 47:'GND', 48:'PWR'}
    records = [(pid, name, special_types.get(pid, 'IO'), 26)
               for pid, name in enumerate(names, 1)]

    # Rotate Figure 63 to place pin 1 at the upper left as in Figure 8.
    pads = []
    for i in range(12):
        along = (i - 5.5) * .5
        for pid, x, y, width, height in (
            (i+1, -4.25, -along, 1.2, .3),
            (i+13, along, -4.25, .3, 1.2),
            (i+25, 4.25, along, 1.2, .3),
            (i+37, -along, 4.25, .3, 1.2),
        ):
            pads.append(dict(id=str(pid), xy=[x,y], mask_type='NSMD',
                             copper=[rect(x,y,width,height)],
                             mask=[rect(x,y,width+.10,height+.10)],
                             paste=[rect(x,y,width,height)]))
    sources = [
        dict(page=26, field='脚序', text='Figure 8 顶视；Table 5（第 28–33 页）核对引脚类型'),
        dict(page=101, field='机械', text='Table 61，本体标称 7 × 7 mm，总高最大 1.60 mm'),
        dict(page=102, field='铜焊盘', text='Figure 63，0.30 × 1.20 mm，节距 0.50 mm，外跨 9.70 mm'),
    ]
    notes = ['阻焊每边外扩 0.05 mm、锡膏初始等铜，属于工艺预设。']
    spec = dict(kind='polygon_smd', revision=1, family='qfp', name='STM32F103_LQFP48',
                package_label='ST STM32F103x8/xB · LQFP48', descr='DS5319 Rev 18 Figure 63',
                body=[7,7], height_min=0, height_max=1.6, courtyard_excess=.85,
                isolated_board_check=True, pads=sorted(pads,key=lambda pad:int(pad['id'])),
                render_silkscreen=True, silkscreen_segments=[[[-4.35,3.55],[-3.55,3.55]]],
                sources=sources, notes=notes, evidence=[
                    dict(kind='datasheet', field='pad.copper', value=[.3,1.2], unit='mm', page=102),
                    dict(kind='derived', field='pad.center_offset', value=4.25, unit='mm', page=102,
                         expression='(9.70 − 1.20) / 2'),
                    dict(kind='preset', field='mask.expansion_per_side', value=.05, unit='mm'),
                ])
    return result(path, 'STM32F103C8T6', spec['name'], records, sources, spec=spec, notes=notes)


def tps548d22(path):
    from standard_smd import rounded_land

    groups = [
        (range(1,4), 'NU', 'NC'), ([4], 'EN_UVLO', 'IN'), ([5], 'BOOT', 'PWR'),
        (range(6,13), 'SW', 'IO'), (range(13,21), 'PGND', 'GND'),
        (range(21,27), 'PVIN', 'PWR'), ([27], 'NC', 'NC'), ([28], 'VDD', 'PWR'),
        ([29], 'DRGND', 'GND'), ([30], 'AGND', 'GND'), ([31], 'BP', 'OUT'),
        ([32], 'FSEL', 'IN'), ([33], 'VSEL', 'IN'), ([34], 'MODE', 'IN'),
        ([35], 'PGOOD', 'OUT'), ([36], 'ILIM', 'IO'), ([37], 'RESV_TRK', 'NC'),
        ([38], 'RSN', 'IN'), ([39], 'RSP', 'IN'), ([40], 'VOSNS', 'IN'),
    ]
    records = [(pin, name, kind, 3) for ids, name, kind in groups for pin in ids]
    records.append((41, 'THERMAL_PAD', 'GND', 42))
    pads = []
    for start, count, side in ((1,12,'left'), (13,8,'bottom'), (21,12,'right'), (33,8,'top')):
        for i in range(count):
            along = (i - (count-1)/2) * .5
            x, y, w, h = {
                'left':(-2.4,-along,.60,.25), 'bottom':(along,-3.4,.25,.60),
                'right':(2.4,along,.60,.25), 'top':(-along,3.4,.25,.60),
            }[side]
            copper = rounded_land(x,y,w,h,.05)
            pads.append(dict(id=str(start+i), xy=[x,y], mask_type='NSMD',
                             copper=[copper], paste=[copper],
                             mask=[rounded_land(x,y,w+.10,h+.10,.10)]))
    thermal = rounded_land(0,0,3.3,5.3,.05)
    pads.append(dict(id='41', xy=[0,0], mask_type='NSMD', copper=[thermal],
                     mask=[rounded_land(0,0,3.4,5.4,.10)],
                     paste=[rounded_land(x,y,1.43,1.08,.05)
                            for y in (-1.92,-.64,.64,1.92) for x in (-.815,.815)]))
    sources = [
        dict(page=3, field='脚序', text='RVF 顶视及功能表。NU 与 RESV_TRK 按不接处理'),
        dict(page=41, field='机械', text='RVF0040A，本体 5 × 7 mm，最大高度 1.52 mm'),
        dict(page=42, field='铜焊盘', text='40 脚 0.60 × 0.25 mm，外围排中心距 4.8 × 6.8 mm，41 脚热盘 3.3 × 5.3 mm'),
        dict(page=43, field='锡膏', text='8 窗，X 1.43 × Y 1.08 mm，2 列 × 4 行'),
    ]
    notes = ['阻焊外扩 0.05 mm，热盘圆角为预设。散热过孔按 PCB 叠层和工艺另行设计。']
    spec = dict(kind='polygon_smd', family='qfn', revision=1, name='TPS548D22_RVF0040A',
                package_label='TI TPS548D22RVFR · RVF0040A', descr='TI 4222989/B',
                body=[5,7], height_min=1.32, height_max=1.52, courtyard_excess=.30,
                isolated_board_check=True, pads=pads, sources=sources, notes=notes,
                render_silkscreen=True, silkscreen_segments=[[[-3.0,2.71],[-3.0,2.94]]])
    return result(path, 'TPS548D22RVFR', spec['name'], records, sources, spec=spec, notes=notes)


def profile(path, digest, package):
    if digest == ULN2803AT_SHA256:
        lock_import_package(digest, package)
        records = [(n, f'{n}B', 'IN', 2) for n in range(1, 9)]
        records += [(n, f'{n - 12}C', 'OUT', 2) for n in range(13, 21)]
        records += [(9, 'GND', 'GND', 2), (10, 'NC', 'NC', 2),
                    (11, 'NC', 'NC', 2), (12, 'COM', 'PASS', 2)]
        reviewed = result(path, 'ULN2803AT', 'ULN2803AT_TSSOP20', records,
                          [dict(page=11, field='订购型号', text='UMW ULN2803AT → TSSOP-20'),
                           dict(page=2, field='引脚表', text='TSSOP-20，10/11 为 NC'),
                           dict(page=10, field='封装外形', text='TSSOP-20 机械图')],
                          needs=['核对第 10 页机械图及 TSSOP-20 板端推荐焊盘。'])
        for pin in reviewed['pins']:
            pin['side'] = {'IN': 'LEFT', 'OUT': 'RIGHT', 'PASS': 'TOP'}.get(pin['type'], 'BOT')
        return reviewed
    if digest == '22d204da3174d3ebe8bc299e7993c140903591e67e633723d2baf931c14948c5':
        names = 'SCL CS7 CS2 VCC CS6 SDA GND GND GND CS0 INTN CS5 CS4 CS3 CS1'.split()
        kinds = {'SCL': 'IN', 'VCC': 'PWR', 'GND': 'GND', 'INTN': 'OUT'}
        records = [(f'{row}{col}', name, kinds.get(name, 'IO'), 3)
                   for (row, col), name in zip(((row, col) for row in 'ABC' for col in range(1, 6)),
                                               names, strict=True)]
        spec = dict(name='AW93208CSR_WLCSP15', descr='AW93208CSR V1.1 WLCSP15',
                    package_family='bga',
                    body=[1.75, 1.19], pitch=[.35, .35], rows='ABC', cols=5, missing=[],
                    edge=dict(left_to_col1=.175, right_to_colN=.175,
                              top_to_rowA=.245, bottom_to_rowN=.245),
                    centers=dict(BGA=[0, 0], OPT=[0, 0]), ball_dia=.21, ball_height=.16,
                    pad_dia=.18, mask_margin=.05, paste_dia=.18,
                    height_nominal=.57, height_max=.608, courtyard_excess=.25, kicad_version=6)
        sources = [
            dict(page=3, field='引脚与方向', text='PIN DEFINITION 与顶视图，A1 左上'),
            dict(page=25, field='机械尺寸', text='1.750 × 1.190 mm，球径 0.210 mm，最大高度 0.608 mm'),
            dict(page=26, field='焊盘', text='15 个 Ø0.180 mm 圆焊盘，双向节距 0.350 mm'),
        ]
        reviewed = result(path, 'AW93208CSR', spec['name'], records, sources, spec=spec,
                          notes=['采用 NSMD，阻焊每边外扩取图示上限 0.05 mm，锡膏等铜为工艺预设。'])
        # Figure 25 shows the host on the left and the electrodes on the right.
        # Its single GND net is represented by all three physical ground balls.
        by_id = {pin['id']: pin for pin in reviewed['pins']}
        groups = [
            ('LEFT', '电源与地', ('A4', 'B2', 'B3', 'B4')),
            ('LEFT', '主机接口', ('A1', 'B1', 'C1')),
            ('RIGHT', '触摸通道', ('B5', 'C5', 'A3', 'C4', 'C3', 'C2', 'A5', 'A2')),
        ]
        reviewed['pins'] = [dict(by_id[pid], side=side, group=group)
                            for side, group, ids in groups for pid in ids]
        sources.append(dict(page=22, field='符号布局', text='Figure 25，主机接口在左，CS0–CS7 在右'))
        return reviewed
    if digest == STM32_SHA256:
        return stm32_lqfp48(path, package)
    if digest == TPS548D22_SHA256:
        return tps548d22(path)
    if digest == TP4056_SHA256:
        names = [('TEMP','IN'), ('PROG','ANA'), ('GND','GND'), ('VCC','PWR'),
                 ('BAT','OUT'), ('STDBY','OUT'), ('CHRG','OUT'), ('CE','IN'), ('EP','GND')]
        return result(path, 'TP4056_42_ESOP8', 'TP4056_ESOP8_EP',
                      [(n if n<9 else 'EP', name, typ, 7 if n<9 else 13)
                       for n,(name,typ) in enumerate(names,1)],
                      [dict(page=14, field='机械', text='ESOP8 机械端子；第 13 页要求散热盘焊接至 PCB 地')],
                      needs=['待核对 ESOP8 板端铜图、裸露散热焊盘及钢网工艺。'])
    if digest == AMS1117_SHA256:
        from assistant_core import PackageSelectionRequired
        if package is None:
            raise PackageSelectionRequired({}, options=[dict(name='SOT-223', page=1)])
        if package.upper() != 'SOT-223':
            raise ValueError('请选择已核对的 SOT-223 版本')
        return result(path, 'AMS1117_3V3', 'AMS1117_SOT223',
                      [(1,'GND','GND',1),(2,'VOUT','OUT',1),(3,'VIN','PWR',1)],
                      [dict(page=1, field='SOT-223', text='固定输出版，2 脚与散热片同为 VOUT'),
                       dict(page=7, field='机械', text='SOT-223 三引脚和散热片机械尺寸')],
                      needs=['待核对 SOT-223 板端推荐铜图及 VOUT 散热片的 PCB 焊盘编号。'])
    return None
