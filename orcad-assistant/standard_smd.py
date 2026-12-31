"""Reviewed SMD recipes with separate manufacturer dimensions and process presets."""
import copy,hashlib,json,math
from pathlib import Path
BASE=Path(__file__).parent

# Appearance parameters measured from the corresponding generic KiCad STEP.
# Manufacturer dimensions still define the body envelope, standoff and lead span.
GULLWING_APPEARANCE = {
    'SOT23_3_CASE318': dict(seating_length=.20, inner_radius=.08, draft_deg=8, top_setback=.025),
    'SOIC8_D0008A': dict(seating_length=.35, inner_radius=.10, draft_deg=9, top_setback=.075),
    'SOIC16_RW16': dict(seating_length=.60, inner_radius=.12, draft_deg=8, top_setback=.075),
    'SOT23_6_SY8703': dict(seating_length=.38, inner_radius=.04, draft_deg=8, top_setback=.045),
    'SOT23_5_ETA3418': dict(seating_length=.35, inner_radius=.04, draft_deg=8, top_setback=.045),
    'SOP8_CJQ4459A': dict(seating_length=.45, inner_radius=.08, draft_deg=8, top_setback=.075),
}

# The dimension letters are tied to this drawing revision. Other inductor
# PDFs can use different conventions for their land-pattern dimensions.
SHC1040_SOURCE = {
    'file': 'SHC1040-1R5M.pdf',
    'sha256': 'b20775f06037d7687271ffb2262496669f0aba7e736366d91bf59ea3cd1c19e1',
    'mechanical_page': 1,
    'land_page': 1,
}


def shc1040_recipe():
    """Reviewed SHC1040 values, derivations and appearance/process presets."""
    f, g, h = 13.0, 4.0, 6.0
    notes = (
        '第 1 页推荐焊盘 F=13、G=4、H=6 mm，铜焊盘各 (F−H)/2 × G，'
        '内间距为 H。图中两个端子无编号，本项目约定 PCB 顶视左 1、右 2。'
        '机械图 A=10.1±0.3、B=11.6 Max、C=4.0 Max、D=6.0±0.5、E=2.5±0.5 mm。'
        '3D 以 B 和 C 的最大值作为包络，以 A、D、E 的标称值建模。'
        '端子金属厚度和外壳圆角为外观近似。'
    )
    source = SHC1040_SOURCE['file']
    evidence = [
        dict(kind='datasheet', page=1,
             field=('land.' if symbol in ('F', 'G', 'H') else 'mechanical.')+symbol,
             value=value, tolerance=tolerance, unit='mm', source=source)
        for symbol, value, tolerance in [
            ('A', 10.1, [-.3, .3]), ('B', 11.6, 'max'), ('C', 4.0, 'max'),
            ('D', 6.0, [-.5, .5]), ('E', 2.5, [-.5, .5]),
            ('F', 13.0, None), ('G', 4.0, None), ('H', 6.0, None),
        ]
    ]
    evidence += [
        dict(kind='derived', page=1, field='pad.width', value=(f-h)/2, unit='mm',
             expression='(F-H)/2', depends_on=['F', 'H'], source=source),
        dict(kind='derived', page=1, field='pad.height', value=g, unit='mm',
             expression='G', depends_on=['G'], source=source),
        dict(kind='derived', page=1, field='pad.center_offset', value=(h+(f-h)/2)/2,
             unit='mm', expression='(H+pad.width)/2', depends_on=['H', 'pad.width'], source=source),
        dict(kind='derived', page=1, field='body_max', value=[11.6, 10.4], unit='mm',
             expression='[B max,A max]', depends_on=['A', 'B'], source=source),
        dict(kind='preset', page=None, field='terminal.thickness', value=.15, unit='mm',
             source='appearance approximation'),
        dict(kind='preset', page=None, field='body.corner_radius', value=.35, unit='mm',
             source='appearance approximation'),
        dict(kind='preset', page=None, field='mask.expansion_per_side', value=.05, unit='mm',
             source='tool process preset'),
        dict(kind='preset', page=None, field='paste.inset_per_side', value=.03, unit='mm',
             source='tool process preset'),
        dict(kind='preset', page=None, field='silkscreen.line_width', value=.10, unit='mm',
             source='tool process preset'),
        dict(kind='preset', page=None, field='silkscreen.minimum_clearance', value=.20, unit='mm',
             source='tool process preset'),
    ]
    return dict(
        device='SHC1040-1R5M', footprint='SHC1040_1R5M', manufacturer='',
        category='inductor', style='molded_inductor', source=SHC1040_SOURCE, notes=notes,
        body=[11.6, 10.1], body_max=[11.6, 10.4], model_height=4.0,
        height_min=0, height_max=4.0, pad=[(f-h)/2, g], gap=h,
        terminal=dict(bottom_length=2.5, width=6.0, thickness=.15),
        package_label='贴片功率电感', reviewed_needs=[], evidence=evidence,
        pin_page=1, pin_raw='机械图及推荐焊盘图，脚号按顶视左右约定',
    )


def reviewed_pdf_candidates(path):
    """Return every reviewed recipe for this exact PDF content; never use its filename."""
    digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    reviewed = [json.loads((BASE / 'templates/standard_smd' / name).read_text(encoding='utf8'))
                for name in ('adum3160.json', 'sy8703abc.json', 'eta3418s2f.json', 'cjq4459a.json')]
    return [recipe for recipe in [shc1040_recipe(), *reviewed, *catalog()]
            if recipe['source'].get('sha256') == digest]


def reviewed_pdf_project(path, selector=None):
    """Build only a unique exact-hash match; keep ambiguous candidates unconfirmed."""
    path = Path(path)
    candidates = reviewed_pdf_candidates(path)
    if not candidates:
        from reviewed_lga import project as reviewed_lga_project
        from sc465sl import project as sc465sl_project
        return reviewed_lga_project(path, selector) or sc465sl_project(path, selector)
    selected = candidates
    if selector:
        wanted = str(selector).strip().casefold()
        selected = [recipe for recipe in candidates if wanted in {
            str(value).strip().casefold() for value in
            [recipe['device'], recipe.get('footprint', recipe['device']+'_'+recipe.get('package', 'RF')),
             *recipe.get('selectors', [])]
        }]
    names = ', '.join(recipe['device'] for recipe in candidates)
    # A family datasheet may include other orderable parts outside our catalog.
    if len(selected) != 1 or (not selector and selected[0]['style'] == 'gullwing'
                              and not selected[0].get('single_package_pdf')):
        if selector and not selected:
            raise ValueError('所选模板与已核对 PDF 不匹配。候选：'+names)
        from assistant_core import PackageSelectionRequired
        choices = [dict(name=r['device'], page=r['source']['land_page']) for r in candidates]
        raise PackageSelectionRequired({}, options=choices, selector='template')
    recipe = selected[0]
    spec = specification(recipe, path)
    if recipe.get('package_label'):
        spec['package_label'] = recipe['package_label']
    if 'evidence' in recipe:
        spec['evidence'] = copy.deepcopy(recipe['evidence'])
    spec['needs'] = copy.deepcopy(recipe.get('reviewed_needs', spec['needs']))
    result = project(recipe, spec)
    result['pcb']['sources'] = spec['sources']
    result['template_match'] = dict(status='confirmed', sha256=spec['source_pdf_sha256'],
                                    selector=selector, candidates=[r['device'] for r in candidates])
    if recipe['style'] != 'gullwing':
        for pin in result['pins']:
            pin.update(page=recipe.get('pin_page', recipe['source']['land_page']), source=spec['source_pdf'],
                       raw=recipe.get('pin_raw', '已核对两端贴片模板；脚号与极性见规则说明'))
    return result

def catalog():
    directory = BASE / 'templates/standard_smd'
    return [
        recipe
        for name in ('catalog.json', 'gullwing.json', 'compact.json')
        for recipe in json.loads((directory / name).read_text(encoding='utf8'))['parts']
    ]

def download_sources(folder,progress=print,devices=None):
    """Only a previously reviewed PDF revision can drive these recipes."""
    import urllib.request
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
    recipes = catalog()
    if devices and set(devices) - {r['device'] for r in recipes}:
        raise ValueError('包含未知贴片规则，请用 --list 查看')
    sources = {
        r['source']['file']: r['source']
        for r in recipes
        if 'file' in r['source'] and (not devices or r['device'] in devices)
    }
    for filename,source in sources.items():
        path=folder/filename
        if path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest()==source['sha256']:continue
        progress('下载原厂资料：'+filename)
        with urllib.request.urlopen(source['url'],timeout=40) as response:raw=response.read(60*1024*1024+1)
        if not raw.startswith(b'%PDF-') or len(raw)>60*1024*1024 or hashlib.sha256(raw).hexdigest()!=source['sha256']:
            raise ValueError('原厂资料版本发生变化或下载异常，须重新核对尺寸后更新规则：'+filename)
        tmp=path.with_suffix('.pdf.downloading');tmp.write_bytes(raw);tmp.replace(path)
    return folder

def rect(x,y,w,h):
    return [[round(x-w/2,6),round(y-h/2,6)],[round(x+w/2,6),round(y-h/2,6)],
            [round(x+w/2,6),round(y+h/2,6)],[round(x-w/2,6),round(y+h/2,6)]]


def rounded_land(x, y, width, height, radius):
    if radius == 0:
        return rect(x, y, width, height)
    corners = ((1, 1), (-1, 1), (-1, -1), (1, -1))
    vertices = []
    for quadrant, (sx, sy) in enumerate(corners):
        cx = x + sx * (width / 2 - radius)
        cy = y + sy * (height / 2 - radius)
        for step in range(7):
            angle = (quadrant + step / 6) * math.pi / 2
            vertices.append([round(cx + radius * math.cos(angle), 6),
                             round(cy + radius * math.sin(angle), 6)])
    return vertices


def inductor_silkscreen(body_max, pads):
    """Round the two ends of each rail and stop above or below the pads."""
    # Keep 0.20 mm between the 0.10 mm stroke edge and the pad openings.
    # The extra 0.001 mm covers coordinate quantization in native files.
    pad_edge = max(abs(y) for pad in pads for layer in ('copper', 'mask')
                   for contour in pad[layer] for _, y in contour)
    gap_edge = pad_edge + .251
    half_x = body_max[0] / 2 + .20
    half_y = max(body_max[1] / 2 + .20, gap_edge + .20)
    radius = min(.50, half_x / 2, (half_y - gap_edge) / 2)
    right = [(half_x, gap_edge)]
    for step in range(7):
        angle = step * math.pi / 12
        right.append((half_x - radius + radius * math.cos(angle),
                      half_y - radius + radius * math.sin(angle)))
    upper = right + [(-x, y) for x, y in reversed(right)]
    return [
        [[round(x, 5), round(sign * y, 5)], [round(end_x, 5), round(sign * end_y, 5)]]
        for sign in (1, -1)
        for (x, y), (end_x, end_y) in zip(upper, upper[1:])
    ]


def gullwing_specification(recipe, source, name):
    land = recipe['land']
    axis_x = recipe['terminal']['axis'] == 'x'
    pads = []
    width, height = land['size']
    radius = land['radius']
    expansion = land['mask_expansion']
    inset = land['paste_inset']
    for row in land['rows']:
        for number, along in zip(row['pins'], row['along'], strict=True):
            x, y = (row['across'], along) if axis_x else (along, row['across'])
            pads.append(dict(
                id=number, xy=[x, y], mask_type='NSMD',
                copper=[rounded_land(x, y, width, height, radius)],
                mask=[rounded_land(x, y, width + 2*expansion, height + 2*expansion,
                                   radius + expansion if radius else 0)],
                paste=[rounded_land(x, y, width - 2*inset, height - 2*inset,
                                    max(0, radius - inset))],
            ))
    pads.sort(key=lambda pad: int(pad['id']))
    # Draw only the ends away from the terminal rows, plus a pin-1 corner mark.
    half_x, half_y = (size / 2 for size in recipe['body_max'])
    if axis_x:
        lines = [[[-half_x, y], [half_x, y]] for y in (-half_y-.12, half_y+.12)]
        mark = [-half_x-.36, half_y+.12]
    else:
        lines = [[[x, -half_y], [x, half_y]] for x in (-half_x-.12, half_x+.12)]
        mark = [-half_x-.04, -.975]
    lines.append([[mark[0], mark[1]-.12], [mark[0], mark[1]+.12]])
    from shapely.geometry import LineString, Polygon
    for segment in lines:
        ink = LineString(segment).buffer(.05)
        if any(ink.distance(Polygon(pad['copper'][0])) < .20 for pad in pads):
            raise ValueError('丝印到铜焊盘的间距小于 0.20 mm')
    body_x, body_y = (dimension / 2 for dimension in recipe['body'])
    bevel = min(1, min(recipe['body']) / 4)
    pin1_above = pads[0]['xy'][1] > 0
    assembly = [[-body_x, -body_y], [body_x, -body_y], [body_x, body_y], [-body_x, body_y]]
    if pin1_above:
        assembly[-1:] = [[-body_x + bevel, body_y], [-body_x, body_y - bevel]]
    else:
        assembly[0:1] = [[-body_x, -body_y + bevel], [-body_x + bevel, -body_y]]
    notes = [recipe['notes'], '阻焊每侧扩 0.05 mm，丝印及装配边界为工具预设。']
    ref_y = round(max(v[1] for pad in pads for v in pad['mask'][0]) + .83, 4)
    citation = recipe['source']
    land_is_preset = recipe.get('land_is_preset', False)
    sources = [
        dict(page=citation['mechanical_page'], field='mechanical', text=recipe['notes']),
        dict(page=citation['land_page'], field='copper',
             text=f'{width} × {height} mm, R{radius} mm' +
             ('（工艺预设，非规格书推荐值）' if land_is_preset else '')),
    ]
    if 'stencil_page' in citation:
        sources.append(dict(page=citation['stencil_page'], field='paste',
                            text='TI 0.125 mm 钢网示例，开口同铜焊盘。'))
    else:
        notes.append('无器件专属锡膏开口尺寸，本模板每边内缩 0.03 mm。')
    if radius:
        notes.append(f'R{radius:g} mm 圆角用每象限六段折线表示。')
    evidence = [
        dict(kind='preset' if land_is_preset else 'datasheet', field='pad.copper',
             value=[width, height], unit='mm', page=citation['land_page'],
             source='tool process preset' if land_is_preset else citation['file']),
        dict(kind='preset', field='mask.expansion_per_side', value=expansion,
             unit='mm', source='tool process preset'),
    ]
    if 'stencil_page' in citation:
        evidence.append(dict(kind='datasheet', field='pad.paste', value=[width, height],
                             unit='mm', page=citation['stencil_page'], source=citation['file']))
    else:
        evidence.append(dict(kind='preset', field='paste.inset_per_side', value=inset,
                             unit='mm', source='tool process preset'))
    return dict(
        kind='polygon_smd', family='standard_smd', revision=1, name=name, label=recipe['device'],
        manufacturer=recipe['manufacturer'], body=recipe['body'], body_max=recipe['body_max'],
        height_min=recipe['height_min'], height_nominal=recipe['model_height'],
        height_max=recipe['height_max'], height_selection=recipe['height_selection'],
        courtyard_excess=.25, pads=pads, silkscreen_segments=lines,
        assembly_outline=assembly, ref_position=[0, ref_y],
        sources=sources, evidence=evidence, notes=notes, needs=['目标工程连线、DRC 与装配工艺须验收。'],
        source_pdf=str(source), source_pdf_sha256=citation['sha256'], standard_recipe=copy.deepcopy(recipe),
    )

def specification(recipe,source):
    from footprint_naming import validate
    citation = recipe['source']
    compact = recipe.get('compact_land')
    reference = recipe.get('reference_land')
    if 'file' in citation:
        source = Path(source).resolve()
        if hashlib.sha256(source.read_bytes()).hexdigest() != citation['sha256']:
            raise ValueError('规格书版本与核对过的贴片规则不一致')
    elif not (compact or reference) or source is not None:
        raise ValueError('缺少规格书或紧凑焊盘预设')
    name = recipe.get('footprint', recipe['device'] + '_' + recipe.get('package', 'RF'))
    validate(name)
    if recipe['style'] == 'gullwing':
        return gullwing_specification(recipe, source, name)
    pw,ph=recipe['pad'];gap=recipe['gap'];offset=(gap+pw)/2
    if min(pw,ph,gap,recipe['model_height'])<=0:raise ValueError('贴片尺寸无效')
    land = compact or reference
    mask_expansion = 2 * land['mask_per_edge'] if land else .10
    paste_inset = 2 * compact['paste_per_edge'] if compact else .06
    pads=[]
    for pid,x in [('1',-offset),('2',offset)]:
        if reference:
            radius = min(pw, ph) * reference['corner_ratio']
            copper = rounded_land(x, 0, pw, ph, radius)
            mask = rounded_land(x, 0, pw + mask_expansion, ph + mask_expansion, radius + mask_expansion/2)
            paste_width, paste_height = reference['paste']
            paste_x = math.copysign(reference['paste_center'], x)
            paste = rounded_land(paste_x, 0, paste_width, paste_height,
                                 min(paste_width, paste_height) * reference['corner_ratio'])
        else:
            copper = rect(x, 0, pw, ph)
            mask = rect(x, 0, pw + mask_expansion, ph + mask_expansion)
            paste = rect(x, 0, pw - paste_inset, ph - paste_inset)
        pads.append(dict(id=pid, xy=[x,0], copper=[copper], mask=[mask], paste=[paste], mask_type='NSMD'))
    lines=[]
    if gap>.4:
        y=max(recipe['body'][1],ph+.1)/2+.2
        lines=[[[(-gap/2+.15),y],[(gap/2-.15),y]],[[(-gap/2+.15),-y],[(gap/2-.15),-y]]]
    if recipe['category']=='diode':
        x=-(gap+2*pw)/2-.25;lines.append([[x,-ph/2-.15],[x,ph/2+.15]])
    notes=['铜焊盘尺寸来自对应原厂推荐图；矩形铜角、阻焊每侧+0.05mm、锡膏每边内缩0.03mm、丝印及Courtyard为工具工艺预设，尚待板厂与装配验收。',recipe['notes']]
    inductor = recipe['category'] == 'inductor'
    if inductor:
        lines = inductor_silkscreen(recipe['body_max'], pads)
        silk_note = '电感丝印为上下两条圆角轮廓，左右焊盘处断开。线宽 0.10 mm，与铜和阻焊开口净距至少 0.20 mm。'
        notes.append(silk_note)
    if compact:
        half_x, half_y = (size / 2 for size in recipe['body'])
        for pad in pads:
            for layer in ('copper', 'mask', 'paste'):
                if any(abs(x) > half_x or abs(y) > half_y for x, y in pad[layer][0]):
                    raise ValueError('紧凑焊盘轮廓超出标称本体投影')
    if land:
        return dict(
            kind='polygon_smd', family='standard_smd', revision=1, name=name,
            label=recipe['device'], manufacturer=recipe['manufacturer'], body=recipe['body'],
            body_max=recipe['body_max'], height_min=recipe['height_min'],
            height_nominal=recipe['model_height'], height_max=recipe['height_max'],
            height_selection='process_preset', courtyard_excess=.15, pads=pads,
            silkscreen_segments=lines if inductor else [], render_silkscreen=inductor,
            ref_on_assembly=bool(compact),
            sources=[dict(field='mechanical context', text=citation['url']),
                     dict(field='custom copper/mask/paste', text=recipe['notes'])],
            notes=[recipe['notes'], silk_note] if inductor else [recipe['notes']],
            needs=['最终料号端头尺寸、阻焊对位、钢网与首件回流须验收。'],
            standard_recipe=copy.deepcopy(recipe),
        )
    return dict(kind='polygon_smd',family='standard_smd',revision=1,name=name,label=recipe['device'],
        manufacturer=recipe['manufacturer'],body=recipe['body'],body_max=recipe['body_max'],
        height_min=recipe['height_min'],height_nominal=recipe['model_height'],height_max=recipe['height_max'],
        height_selection='nominal' if recipe['category']=='resistor' else 'maximum_envelope' if recipe['category'] in ('capacitor','inductor') else 'documented_typ_or_range_midpoint',
        courtyard_excess=.25,pads=pads,silkscreen_segments=lines,render_silkscreen=inductor,
        sources=[dict(page=citation['mechanical_page'],field='mechanical',text=recipe['notes']),dict(page=citation['land_page'],field='recommended copper',text=f'pad {pw}x{ph}mm; inner gap {gap}mm; {citation.get("url",citation["file"])}')],
        notes=notes,needs=['板厂焊接工艺与目标工程验收；同尺寸不同系列须重新核对规格书'],
        source_pdf=str(source),source_pdf_sha256=recipe['source']['sha256'],standard_recipe=copy.deepcopy(recipe))

def graphics(category):
    if category=='resistor':
        return [[0,50,40,50],[40,30,80,30],[80,30,80,70],[80,70,40,70],[40,70,40,30],[80,50,120,50]]
    if category=='capacitor':return [[0,50,40,50],[40,20,40,80],[80,20,80,80],[80,50,120,50]]
    if category=='diode':return [[0,50,45,50],[45,25,45,75],[45,50,85,25],[85,25,85,75],[85,75,45,50],[85,50,120,50]]
    lines=[[0,50,30,50],[90,50,120,50]]
    for start in (30,45,60,75):
        points=[[round(start+7.5-7.5*math.cos(i*math.pi/8),3),round(50-15*math.sin(i*math.pi/8),3)] for i in range(9)]
        # Capture drawing units are integral MIL; electrical hot spots use10MIL.
        points=[[round(x),round(y)] for x,y in points]
        lines.extend([*a,*b] for a,b in zip(points,points[1:]))
    return lines

def project(recipe,spec):
    import assistant_core as c
    sources = []
    if 'source_pdf' in spec:
        sources.append(dict(path=spec['source_pdf'], sha256=spec['source_pdf_sha256']))
    p=c.new_project();p.update(device=recipe['device'],footprint=spec['name'],manufacturer=recipe['manufacturer'],description=recipe['category']+' / '+recipe['notes'],profile='generic',expected_count=len(spec['pads']),library_category=recipe['category'],sources=sources)
    if recipe['style'] == 'gullwing':
        page = recipe['source']['pin_page']
        p['pins'] = [
            dict(id=number, name=name, type=kind, side=side, group='', part='A', confidence=1.,
                 page=page, source=spec['source_pdf'], raw=f'p{page} {number} {name}', conflicts=[])
            for number, name, kind, side, _ in recipe['pins']
        ]
        p['symbol_layout'] = dict(frame=recipe['frame'], pins={
            number: dict(side=side, offset=offset) for number, _, _, side, offset in recipe['pins']
        })
        if recipe['package'] == 'SOT23_3_CASE318':
            # NPN emitter arrow points away from the base. Pin names stay visible.
            p['symbol_graphics'] = dict(frame_visible=False, designator='Q', type='transistor',
                segments=[[0,100,72,100],[72,62,72,138],[72,82,110,46],[110,46,110,0],
                          [72,118,110,154],[110,154,110,200],[110,154,91,150],[110,154,103,136]])
        elif recipe['device'] == 'LM358BIDR':
            segments = []
            for center in (70, 170):
                segments.extend([
                    [80, center-40, 170, center], [170, center, 80, center+40],
                    [80, center+40, 80, center], [80, center, 80, center-40],
                    [0, center-20, 80, center-20], [0, center+20, 80, center+20],
                    [170, center, 260, center],
                    [89, center-19, 101, center-19],
                    [89, center+19, 101, center+19],
                    [95, center+13, 95, center+25],
                ])
            # Common supply pins are shown once, on the same package unit.
            segments.extend([[130,0,130,22],[119,22,141,22],
                             [130,230,130,208],[119,208,141,208]])
            for pin, offset in (('1',70),('7',170),('2',50),('3',90),('6',150),('5',190)):
                p['symbol_layout']['pins'][pin]['offset'] = offset
            p['symbol_graphics'] = dict(frame_visible=False, designator='U',
                                        type='dual_opamp', segments=segments)
        p['pcb'] = dict(spec=spec, confirmed=False, needs=spec['needs'], notes=spec['notes'])
        p['reviewed'] = [issue['key'] for issue in c.issues(p) if not issue['blocking']]
        return p
    p['pins']=[dict(id=str(i),name=('K' if i==1 else 'A') if recipe['category']=='diode' else str(i),type='PASS',side='LEFT' if i==1 else 'RIGHT',group='',part='A',confidence=1.,conflicts=[]) for i in (1,2)]
    p['symbol_layout']=dict(frame=[120,100],pins={'1':dict(side='LEFT',offset=50),'2':dict(side='RIGHT',offset=50)})
    p['symbol_graphics']=dict(frame_visible=False,segments=graphics(recipe['category']),type=recipe['category'],designator={'resistor':'R','capacitor':'C','inductor':'L','diode':'D'}[recipe['category']])
    if recipe['category'] in ('resistor','capacitor'):
        import re
        size=re.fullmatch(r'[RC]?(\d{4})(?:[RC])?(?:[_-].+)?',recipe['device'])
        p['symbol_pin_length']=10
        p['symbol_graphics'].update(pin_names_visible=False,pin_length_style='short')
        if size:p['symbol_graphics']['texts']=[dict(text=size[1],x=60,y=50,height=12)]
    p['pcb']=dict(spec=spec,confirmed=False,needs=spec['needs'],notes=spec['notes'])
    p['reviewed']=[i['key'] for i in c.issues(p) if not i['blocking']]
    return p

def plan(spec,options):
    import polygon_smd
    polygon_smd.validate(spec)
    if options.get('confirmed') is not True:raise ValueError('请确认原厂尺寸及外观近似')
    r=spec['standard_recipe'];h=options.get('total_height',r['model_height'])
    if not isinstance(h,(int,float)) or not math.isfinite(h) or not spec['height_min']<=h<=spec['height_max'] or h<=0:raise ValueError('3D高度超出该系列尺寸范围')
    result = dict(kind='standard_smd',revision=2,name=spec['name'],body=spec['body'],total_height=h,recipe=r,pads=[[p['id'],*p['xy']] for p in spec['pads']],optical=None,dimension_source=r['source'],approximation=r['notes'],appearance_presets='Rounded chip terminations, ceramic/alumina and coating colors, mould edge radius and diode lead bend radii are appearance approximations, not manufacturer dimensions. No invented value or batch marking.')
    if r['style'] == 'gullwing':
        from shapely.geometry import Polygon, box
        terminal = r['terminal']
        appearance = GULLWING_APPEARANCE[r['package']]
        axis = 0 if terminal['axis'] == 'x' else 1
        toe = terminal['overall'] / 2
        heel = toe - appearance['seating_length']
        half_width = terminal['width'] / 2
        thickness = terminal['thickness']
        stand = terminal['standoff']
        small_radius = appearance['inner_radius']
        large_radius = small_radius + thickness
        lead_exit = (h + stand - thickness) / 2
        shoulder = heel - large_radius - small_radius
        if lead_exit <= large_radius + small_radius or shoulder < spec['body'][axis] / 2:
            raise ValueError('当前尺寸不能容纳翼形引脚的水平肩部与两处弯折')
        for pad in spec['pads']:
            across, along = pad['xy'][axis], pad['xy'][1-axis]
            low, high = (heel, toe) if across > 0 else (-toe, -heel)
            foot = (box(low, along-half_width, high, along+half_width) if axis == 0
                    else box(along-half_width, low, along+half_width, high))
            if not Polygon(pad['copper'][0]).buffer(.0001).covers(foot):
                raise ValueError(f"3D 端子 {pad['id']} 的板面接触区超出铜焊盘")
        result['revision'] = 4
        result['gullwing_profile'] = dict(appearance, lead_exit=lead_exit, shoulder=shoulder, heel=heel)
        result['appearance_presets'] = '参考 KiCad 截面重建模塑分模带、拔模斜面、定厚圆弧引脚及板面平脚。这些局部外形和 1 脚标记属于外观近似。'
    return result


def gullwing_shapes(cq, plan):
    terminal = plan['recipe']['terminal']
    axis = 0 if terminal['axis'] == 'x' else 1
    half_body = plan['body'][axis] / 2
    half_width = terminal['width'] / 2
    thickness = terminal['thickness']
    profile = plan['gullwing_profile']
    heel = profile['heel']
    shoulder = profile['shoulder']
    rise = profile['lead_exit']
    inner = profile['inner_radius']
    outer = inner + thickness
    toe = terminal['overall'] / 2
    entry = half_body - .10
    height = plan['total_height']
    standoff = terminal['standoff']
    width, length = plan['body']
    draft = math.tan(math.radians(profile['draft_deg']))
    top_band = rise + thickness
    bottom_inset = (rise - standoff) * draft
    top_inset = (height - top_band) * draft + profile['top_setback']
    # Mold surfaces run the full height from the parting band to the top/bottom.
    body = (cq.Workplane('XY', origin=(0, 0, standoff)).rect(width-2*bottom_inset, length-2*bottom_inset)
            .workplane(offset=rise-standoff).rect(width, length)
            .workplane(offset=thickness).rect(width, length)
            .workplane(offset=height-top_band).rect(width-2*top_inset, length-2*top_inset)
            .loft(ruled=True).val())
    # Both bends use concentric quarter circles separated by a vertical riser.
    # The inner and outer radii differ by the stock thickness on both bends.
    q = math.sqrt(.5)
    upper_center_z = rise - inner
    lower_center_z = outer
    lead = cq.Workplane('XZ', origin=(0, half_width, 0))
    lead = (lead.moveTo(entry, rise).lineTo(shoulder, rise)
            .threePointArc((shoulder+inner*q, upper_center_z+inner*q),
                           (shoulder+inner, upper_center_z))
            .lineTo(heel-outer, lower_center_z)
            .threePointArc((heel-outer*q, lower_center_z-outer*q), (heel, 0))
            .lineTo(toe, 0).lineTo(toe, thickness).lineTo(heel, thickness)
            .threePointArc((heel-inner*q, lower_center_z-inner*q), (heel-inner, lower_center_z))
            .lineTo(shoulder+outer, upper_center_z)
            .threePointArc((shoulder+outer*q, upper_center_z+outer*q), (shoulder, top_band))
            .lineTo(entry, top_band).close())
    positives = lead.extrude(2*half_width).val()
    shapes = []
    for number, x, y in plan['pads']:
        across, along = (x,y) if axis == 0 else (y,x)
        terminal_solid = positives if across > 0 else positives.mirror('YZ')
        if axis == 1:
            terminal_solid = terminal_solid.rotate((0,0,0), (0,0,1), 90).translate((along,0,0))
        else:
            terminal_solid = terminal_solid.translate((0,along,0))
        body = body.cut(terminal_solid).clean()
        shapes.append(('TERMINAL_'+number, terminal_solid, [.74,.76,.79]))
    _, x, y = next(pad for pad in plan['pads'] if pad[0] == '1')
    marker_x = math.copysign(min(abs(x), width/2-.30), x)
    marker_y = math.copysign(min(abs(y), length/2-.30), y)
    depth = .004
    mark = cq.Solid.makeCylinder(.10, depth, cq.Vector(marker_x, marker_y, plan['total_height']-depth))
    shapes += [('MOLDED_BODY_APPROX', body.cut(mark).clean(), [.11,.12,.14]),
               ('PIN1_MARK_APPROX', mark, [.48,.50,.52])]
    return shapes

def generate(folder):
    import cadquery as cq
    folder=Path(folder);p=json.loads((folder/'input.json').read_text(encoding='utf8'));r=p['recipe'];l,w=p['body'];h=p['total_height'];t=r['terminal'];shapes=[]
    def box(x0,y0,z0,x1,y1,z1):return cq.Solid.makeBox(x1-x0,y1-y0,z1-z0,cq.Vector(x0,y0,z0))
    def rounded(shape,radius):return cq.Workplane(obj=shape).edges().fillet(radius).val()
    def put(name,shape,color):shapes.append((name,shape.clean(),color))
    metal=[.74,.76,.79]
    if r['style'] == 'gullwing':
        shapes = gullwing_shapes(cq, p)
    elif r['style']=='diode':
        c=t['thickness'];span=t['overall'];b=t['width'];foot=t['foot_length'];stand=t['standoff']
        body=rounded(box(-l/2,-w/2,stand,l/2,w/2,h),min(.08,w*.06,(h-stand)*.06))
        for i,side in [(1,-1),(2,1)]:
            # Piecewise lead follows the shown foot/riser; bend radii are approximate.
            neck0=min(l/2-.03,span/2-foot/2);neck1=max(l/2+.03,span/2-foot/2)
            lead=box(span/2-foot,-b/2,0,span/2,b/2,c).fuse(box(neck0,-b/2,c/2,neck1,b/2,max(c*1.5,stand+c)))
            if side<0:lead=lead.mirror('YZ')
            body=body.cut(lead);put('TERMINAL_'+str(i),lead,metal)
        depth=min(.006,h*.02);stripe=box(-l/2+l*.12,-w/2,h-depth,-l/2+l*.20,w/2,h)
        stripe=stripe.intersect(body)
        body=body.cut(stripe);put('MOLDED_BODY_APPROX',body,[.12,.13,.15]);put('CATHODE_BAND_APPROX',stripe,[.73,.73,.70])
    elif r['style']=='drum':
        thick=t['thickness'];term=t['bottom_length'];tw=t['width'];flange=h*.18
        body=box(-l/2,-w/2,thick,l/2,w/2,flange)
        top=box(-l/2,-w/2,h-flange,l/2,w/2,h)
        core=box(-l*.35,-w*.35,flange,l*.35,w*.35,h-flange)
        winding=box(-l*.44,-w*.44,flange,l*.44,w*.44,h-flange).cut(core)
        put('FERRITE_LOWER_APPROX',body,[.16,.16,.17]);put('FERRITE_UPPER_APPROX',top,[.18,.18,.20]);put('CORE_APPROX',core,[.12,.12,.13]);put('WINDING_COATING_APPROX',winding,[.10,.095,.085])
        put('TERMINAL_1',box(-l/2,-tw/2,0,-l/2+term,tw/2,thick),metal);put('TERMINAL_2',box(l/2-term,-tw/2,0,l/2,tw/2,thick),metal)
    elif r['style'] == 'molded_inductor':
        corner = .35
        body = cq.Workplane('XY').box(l, w, h, centered=(True, True, False)).edges('|Z').fillet(corner).val()
        terminal = box(l/2-t['bottom_length'], -t['width']/2, 0, l/2, t['width']/2, t['thickness'])
        for number, x, _ in p['pads']:
            metal_solid = terminal if x > 0 else terminal.mirror('YZ')
            body = body.cut(metal_solid)
            put('TERMINAL_' + number, metal_solid, metal)
        put('MOLDED_BODY_APPROX', body, [.16, .16, .17])
    else:
        thick=t['thickness'];bottom=t['bottom_length'];top=t['top_length']
        edge=min(.06,w*.06,h*.10)
        body=rounded(box(-l/2,-w/2,0,l/2,w/2,h),edge)
        # Carry the end plating around the rounded corners as one connected
        # solid; the un-dimensioned wrap depth is an appearance preset.
        cap=box(l/2-bottom,-w/2,0,l/2,w/2,thick).fuse(box(l/2-top,-w/2,h-thick,l/2,w/2,h)).fuse(box(l/2-edge-thick,-w/2,0,l/2,w/2,h)).clean()
        for i,side in [(1,-1),(2,1)]:
            terminal=(cap if side>0 else cap.mirror('YZ')).intersect(body);body=body.cut(terminal);put('TERMINAL_'+str(i),terminal,metal)
        if r['category']=='resistor':
            film=box(-l/2+top,-w/2,h-.004,l/2-top,w/2,h).intersect(body);body=body.cut(film);put('RESISTIVE_COATING_APPROX',film,[.10,.12,.14])
        put('CERAMIC_BODY_APPROX' if r['category']=='capacitor' else 'ALUMINA_BODY_APPROX',body,[.70,.53,.32] if r['category']=='capacitor' else [.81,.78,.66])
    for name,shape,_ in shapes:
        if not shape.isValid() or len(shape.Solids())!=1:raise ValueError('Invalid standard SMD solid '+name)
    assembly=cq.Assembly(name=p['name'])
    for name,shape,color in shapes:assembly.add(shape,name=name,color=cq.Color(*color))
    step=folder/(p['name']+'.step');assembly.export(str(step),exportType='STEP');loaded=cq.importers.importStep(str(step)).val();solids=list(loaded.Solids())
    def bounds(s):
        b=s.BoundingBox();return [b.xmin,b.ymin,b.zmin,b.xmax,b.ymax,b.zmax]
    span=t.get('overall',l)
    expected = ([-l/2,-span/2,0,l/2,span/2,h] if t.get('axis') == 'y'
                else [-span/2,-w/2,0,span/2,w/2,h])
    actual=bounds(loaded)
    if not loaded.isValid() or len(solids)!=len(shapes) or max(abs(a-b) for a,b in zip(actual,expected))>1e-5:raise ValueError('Standard SMD STEP envelope/topology mismatch')
    rest=solids[:];meshes=[]
    for name,shape,color in shapes:
        found=[s for s in rest if max(abs(a-b) for a,b in zip(bounds(s),bounds(shape)))<1e-5 and abs(s.Volume()-shape.Volume())<1e-6]
        if len(found)!=1:raise ValueError('STEP solid mismatch '+name)
        s=found[0];rest.remove(s)
        if r['style'] == 'gullwing' and name.startswith('TERMINAL_'):
            if sum(face.geomType() == 'CYLINDER' for face in s.Faces()) != 4:
                raise ValueError('STEP lead must have four circular bend surfaces: '+name)
            seating_area = sum(face.Area() for face in s.Faces()
                               if face.geomType() == 'PLANE' and abs(face.BoundingBox().zmax) < 1e-6)
            expected_area = t['width'] * p['gullwing_profile']['seating_length']
            if abs(seating_area-expected_area) > 1e-6:
                raise ValueError('STEP lead seating area differs from plan: '+name)
        v,tri=s.tessellate(.004 if r['style']=='gullwing' else .015,.14 if r['style']=='gullwing' else .2)
        meshes.append(dict(name=name,color=color,opacity=1,vertices=[[q.x,q.y,q.z] for q in v],triangles=tri))
    initial_pitch = .39 if r['style'] == 'gullwing' else .72
    (folder/'mesh.json').write_text(json.dumps(dict(kind='standard_smd',bounds=actual,meshes=meshes,optical=None,initial_pitch=initial_pitch,appearance_notice=r['notes']+' '+p['appearance_presets'])),encoding='utf8')
    report=dict(status='PASS',revision=1,kind='standard_smd',step=step.name,plan=p,units='mm',bounds=actual,solids=len(solids),checks=['saved STEP reimport topology and solid count','mechanical envelope and board contact Z=0','each solid bounds and volume','preview meshes tessellated from STEP reimport'],limitation=r['notes']+' '+p['appearance_presets'],file_hashes={f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in [step,folder/'mesh.json']})
    (folder/'model3d.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
