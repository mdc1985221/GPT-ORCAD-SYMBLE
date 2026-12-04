"""Pin and footprint profiles checked against complete public datasheet revisions."""
from pathlib import Path

STM32_SHA256 = '0596dd57693c93d214c9cb69186429883c853bad8650926def57c1ed3cdf2e9f'
TPS548D22_SHA256 = '23a8bbb33834dd137a48f056a25fcfef07e96c3472f263d032c5992eb606a09f'
TP4056_SHA256 = '10cf357f93b118dfc2154080f76f2440516f7b1881821dbbebfaf6b70338e4bf'
AMS1117_SHA256 = '189a2651878a87d590b768eaa9b44217a3fdf460352ce6ecaff127221282a3f0'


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
