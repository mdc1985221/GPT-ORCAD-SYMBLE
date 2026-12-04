"""Dimensioned polygon-SMD profiles; copper, mask and paste remain independent."""
import copy,json,math,re,hashlib,html
from pathlib import Path
BASE=Path(__file__).parent
PAD_CORNER_RADIUS_MM = 0.0254


def round_pad_corners(contour):
    """Replace convex 90-degree corners with tangent R1 mil arcs."""
    from shapely.geometry import Polygon
    shape = Polygon(contour)
    if not shape.is_valid:
        return contour
    vertices = list(shape.exterior.coords)[:-1]
    direction = 1 if shape.exterior.is_ccw else -1
    radius = PAD_CORNER_RADIUS_MM
    result = []
    for index, (x, y) in enumerate(vertices):
        px, py = vertices[index - 1]
        nx, ny = vertices[(index + 1) % len(vertices)]
        before, after = math.hypot(px - x, py - y), math.hypot(nx - x, ny - y)
        if min(before, after) <= 2 * radius:
            result.append([x, y])
            continue
        ux, uy = (px - x) / before, (py - y) / before
        vx, vy = (nx - x) / after, (ny - y) / after
        if direction * (ux * vy - uy * vx) >= 0 or abs(ux * vx + uy * vy) > 1e-6:
            result.append([x, y])
            continue
        for step in range(9):
            angle = math.pi * step / 16
            along_before = radius * (1 - math.sin(angle))
            along_after = radius * (1 - math.cos(angle))
            result.append([round(x + ux * along_before + vx * along_after, 6),
                           round(y + uy * along_before + vy * along_after, 6)])
    if len(result) == len(vertices):
        return contour
    rounded = Polygon(result)
    return result if rounded.is_valid and shape.buffer(1e-6).covers(rounded) else contour


def with_rounded_pads(spec):
    """Apply the default to new copper artwork and keep layer containment."""
    if not spec or spec.get('kind') != 'polygon_smd':
        return spec
    from shapely.geometry import Polygon
    from shapely.ops import unary_union
    updated = []
    for pad in spec['pads']:
        copper = [round_pad_corners(contour) for contour in pad['copper']]
        if copper == pad['copper']:
            continue
        shapes = unary_union([Polygon(contour) for contour in copper])
        openings = {}
        # Keep the original independent openings, trimming only where the
        # new copper boundary requires it for SMD mask or stencil coverage.
        layers = ('mask', 'paste') if pad.get('mask_type') == 'SMD' else ('paste',)
        for layer in layers:
            contours = []
            for contour in pad[layer]:
                original = Polygon(contour)
                clipped = original.intersection(shapes)
                if clipped.geom_type != 'Polygon' or clipped.is_empty or clipped.interiors:
                    break
                contours.append(contour if shapes.covers(original) else
                                [list(xy) for xy in clipped.exterior.coords[:-1]])
            if len(contours) != len(pad[layer]):
                break
            openings[layer] = contours
        else:
            updated.append((pad['id'], dict(pad, copper=copper, **openings)))
    if not updated:
        return spec
    replacements = dict(updated)
    rounded = copy.deepcopy(spec)
    rounded['pads'] = [replacements.get(pad['id'], pad) for pad in rounded['pads']]
    rounded['pad_corner_radius_mm'] = PAD_CORNER_RADIUS_MM
    rounded.setdefault('evidence', []).append(dict(
        kind='preset', field='铜焊盘圆角半径', value=PAD_CORNER_RADIUS_MM, unit='mm',
        source='用户建库规则 · R1 mil'))
    rounded.setdefault('notes', []).append('铜焊盘外凸直角默认 R1 mil（0.0254 mm），原有圆弧沿用图纸。')
    return rounded

def area(poly):return abs(sum(a[0]*b[1]-b[0]*a[1] for a,b in zip(poly,poly[1:]+poly[:1])))/2

def validate(spec):
    from shapely.geometry import Polygon
    from shapely.ops import unary_union
    from footprint_naming import USER_LIBRARY_NAMES
    if spec.get('kind')!='polygon_smd' or spec.get('revision')!=1:raise ValueError('异形封装版本无效')
    if spec['name'] not in USER_LIBRARY_NAMES and not re.fullmatch('[A-Za-z][A-Za-z0-9_]{0,39}',spec['name']):raise ValueError('异形封装名称无效')
    if len(spec['body'])!=2 or any(not isinstance(v,(int,float)) or not math.isfinite(v) or v<=0 for v in spec['body']):raise ValueError('本体尺寸无效')
    if not isinstance(spec.get('height_max'),(float,int)) or not 0<spec['height_max']<100:raise ValueError('最大高度无效')
    ids=set();coppers=[]
    for p in spec['pads']:
        if not re.fullmatch('[A-Za-z0-9]+',p['id']) or p['id'] in ids:raise ValueError('脚号重复或无效')
        if p.get('role','electrical') not in ('electrical','mounting'):raise ValueError('焊盘角色无效')
        ids.add(p['id'])
        if len(p['xy'])!=2 or any(not math.isfinite(v) for v in p['xy']):raise ValueError('连接点坐标无效')
        shapes={}
        for layer in ('copper','mask','paste'):
            if not p.get(layer):raise ValueError('缺少独立铜/阻焊/锡膏轮廓')
            polys=[]
            for coords in p[layer]:
                if len(coords)<3 or any(len(v)!=2 or any(not isinstance(n,(int,float)) or not math.isfinite(n) or abs(n)>100 for n in v) for v in coords):raise ValueError('多边形坐标无效')
                poly=Polygon(coords)
                if not poly.is_valid or poly.area<=1e-8:raise ValueError('异形轮廓自交或面积无效')
                polys.append(poly)
            shapes[layer]=unary_union(polys)
        if not shapes['copper'].buffer(.0001).covers(Polygon([(p['xy'][0]-.00001,p['xy'][1]-.00001),(p['xy'][0]+.00001,p['xy'][1]-.00001),(p['xy'][0],p['xy'][1]+.00001)])):raise ValueError('焊盘连接点未落在铜内')
        if shapes['paste'].difference(shapes['copper'].buffer(.0001)).area>1e-7:raise ValueError('锡膏超出铜轮廓')
        if p.get('mask_type')=='NSMD' and shapes['copper'].difference(shapes['mask'].buffer(.0001)).area>1e-7:raise ValueError('NSMD 阻焊开口不能小于铜')
        if p.get('mask_type')=='SMD' and shapes['mask'].difference(shapes['copper'].buffer(.0001)).area>1e-7:raise ValueError('SMD 阻焊开口必须位于铜内')
        if shapes['paste'].difference(shapes['mask'].buffer(.0001)).area>1e-7:raise ValueError('锡膏开口超出阻焊开口')
        coppers.append(shapes['copper'])
    if not ids:raise ValueError('焊盘为空')
    for i,a in enumerate(coppers):
        if any(a.intersection(b).area>1e-8 for b in coppers[i+1:]):raise ValueError('不同脚号铜焊盘重叠')
    return [(p['id'],*p['xy']) for p in spec['pads']]

def profile(path, package=None):
    path = Path(path)
    if not path.is_file():
        return None
    with path.open('rb') as pdf:
        digest = hashlib.file_digest(pdf, 'sha256').hexdigest()
    from reviewed_ic import profile as ic_profile
    reviewed = ic_profile(path, digest, package)
    if reviewed:
        return reviewed
    spec = json.loads((BASE / 'templates/qfn/dio1520lp10.json').read_text(encoding='utf8'))
    if digest == spec['source_pdf_sha256']:
        validate(spec)
        records = [
            ('1', 'VCC', 'PWR', 'TOP', '电源'),
            ('4', 'IN1', 'IN', 'LEFT', '控制'),
            ('8', 'IN2', 'IN', 'LEFT', '控制'),
            ('10', 'NO2', 'ANA', 'RIGHT', '通道 2'),
            ('7', 'NC2', 'ANA', 'RIGHT', '通道 2'),
            ('9', 'COM2', 'ANA', 'RIGHT', '通道 2'),
            ('2', 'NO1', 'ANA', 'RIGHT', '通道 1'),
            ('5', 'NC1', 'ANA', 'RIGHT', '通道 1'),
            ('3', 'COM1', 'ANA', 'RIGHT', '通道 1'),
            ('6', 'GND', 'GND', 'BOT', '地'),
        ]
        source = str(path.resolve())
        pins = [
            dict(id=pid, name=name, type=typ, part='A', side=side, group=group, page=2,
                 source=source, raw=f'p2 Figure 1 (Top view), Pin Descriptions: {pid} {name}',
                 confidence=1.0, conflicts=[])
            for pid, name, typ, side, group in records
        ]
        return dict(pins=pins, pcb=dict(spec=spec, confirmed=False, needs=[],
                                       sources=spec['sources'], notes=spec['notes']))

    import fitz
    with fitz.open(path) as doc:texts=[p.get_text() for p in doc]
    if not all(t in '\n'.join(texts) for t in ('TPS543620','RPY0014A','4225171/D','PIN 1 & 5: 93%')):return None
    page=next((i for i,t in enumerate(texts,1) if 'Table 5-1. Pin Functions' in t),None)
    if not page:return None
    spec=json.loads((BASE/'templates/qfn/tps543620.json').read_text(encoding='utf8'))
    if digest!=spec['source_pdf_sha256']:return None
    validate(spec)
    # Fail closed on identity changes; this is an explicit reviewed adapter,
    # not a claim of arbitrary PDF visual extraction.
    if not all(t in texts[page-1] for t in ('SYNC/FSEL','8, 12','9, 11','PGND','BOOT')):return None
    records=[('1','SYNC/FSEL','IN'),('2','MODE','IN'),('3','PGOOD','OUT'),('4','FB','IN'),('5','AGND','GND'),('6','BP5','OUT'),('7','EN','IN'),('8','VIN','PWR'),('9','PGND','GND'),('10','SW','OUT'),('11','PGND','GND'),('12','VIN','PWR'),('13','SW','OUT'),('14','BOOT','PWR')]
    pins=[dict(id=i,name=n,type=t,part='A',side='',group='',page=page,source=str(Path(path).resolve()),raw=f'p{page} Table 5-1 {i} {n}; electrical type normalized from function',confidence=.9,conflicts=[]) for i,n,t in records]
    return dict(pins=pins,pcb=dict(spec=spec,confirmed=False,needs=[],sources=spec['sources'],notes=spec['notes']+['已核对 TPS543620 / RPY0014A / 4225171D 版本适配；不是通用 QFN 自动视觉识别。']))

def native_assets(spec):
    result={}
    for pad in spec['pads']:
        signature=json.dumps({k:pad[k] for k in ('xy','copper','mask','paste')},sort_keys=True)
        key='qp_'+hashlib.sha256(signature.encode()).hexdigest()[:14]
        result[pad['id']]=key
    return result

def svg(spec,layers=('copper','mask','paste'),numbers=True):
    colors=dict(copper='#4f7bb0',mask='#439c71',paste='#e17b50');w,h=spec['body']
    ext=[v for pad in spec['pads'] for layer in ('copper','mask','paste') for contour in pad[layer] for v in contour]
    show_silk = spec.get('standard_recipe', {}).get('style') == 'gullwing' or spec.get('render_silkscreen')
    silk = spec.get('silkscreen_segments', []) if show_silk else []
    if silk:
        ext.extend(point for segment in silk for point in segment)
        if spec.get('draw_body', True):
            ext.extend(spec.get('assembly_outline', [(-w/2, -h/2), (w/2, h/2)]))
    x0=min(v[0] for v in ext)-.8;x1=max(v[0] for v in ext)+.8;y0=-max(v[1] for v in ext)-.8;y1=-min(v[1] for v in ext)+.8
    viewbox=f'{x0} {y0} {x1-x0} {y1-y0}'
    chunks=[f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{viewbox}" style="width:100%;height:100%;background:#fafcff">']
    if spec.get('draw_body', True):
        if 'assembly_outline' in spec:
            outline = ' '.join(f'{x},{-y}' for x, y in spec['assembly_outline'])
            chunks.append(f'<polygon points="{outline}" fill="#eef1f8" stroke="#99a5b8" stroke-width=".10"/>')
        else:
            chunks.append(f'<rect x="{-w/2}" y="{-h/2}" width="{w}" height="{h}" fill="#eef1f8" stroke="#99a5b8" stroke-width=".015"/>')
    for layer in layers:
        for pad in spec['pads']:
            for contour in pad[layer]:
                pts=' '.join(f'{x},{-y}' for x,y in contour)
                chunks.append(f'<polygon data-pad="{pad["id"]}" data-layer="{layer}" points="{pts}" fill="{colors[layer] if layer=="copper" else "none"}" stroke="{colors[layer]}" stroke-width=".012"/>')
    if numbers:
        for p in spec['pads']:
            x,y=p['xy'];chunks.append(f'<text x="{x}" y="{-y}" font-size=".105" text-anchor="middle" dominant-baseline="central" fill="#fff">{p["id"]}</text>')
    if show_silk and 'silkscreen_segments' in spec:
        for (x, y), (end_x, end_y) in silk:
            chunks.append(f'<line x1="{x}" y1="{-y}" x2="{end_x}" y2="{-end_y}" stroke="#db893f" stroke-width=".10" stroke-linecap="round"/>')
    elif spec.get('family') not in ('connector','standard_smd'):chunks.append('<circle cx="-1.9" cy="-1.5" r=".045" fill="#db893f"/>')
    chunks.append('</svg>')
    return ''.join(chunks)

def preview(spec,output):
    output=Path(output);output.mkdir(parents=True,exist_ok=True)
    title=html.escape(spec['name']);blocks=''.join(f'<section><h2>{label}</h2><div style="height:470px">{svg(spec,layers)}</div></section>' for label,layers in [('铜 / 阻焊 / 锡膏叠加',('copper','mask','paste')),('铜焊盘',('copper',)),('阻焊开口',('mask',)),('锡膏开口',('paste',))])
    if spec.get('family') in ('mosfet','standard_smd') or spec.get('package_label'):
        notes=''.join(f'<li>{html.escape(str(n))}</li>' for n in spec.get('notes',[])+spec.get('needs',[]))
        path=output/(spec['name']+'_preview.html')
        family=html.escape(spec.get('package_label') or ('常用贴片' if spec.get('family')=='standard_smd' else 'MOSFET'))
        path.write_text(f'<!doctype html><meta charset="utf-8"><title>{title}</title><style>body{{font:15px Segoe UI,Microsoft YaHei,sans-serif;background:#f2f5fa;color:#24344c;margin:32px}}main{{max-width:1150px;margin:auto}}.grid{{display:grid;grid-template-columns:1fr 1fr;gap:20px}}section{{background:white;padding:18px;border-radius:14px}}li,p{{line-height:1.8}}</style><main><h1>{title} · {family}</h1><p>PCB 顶视 · mm · 蓝=铜，绿=阻焊开口，橙=锡膏。{len(spec["pads"])} 个电气焊盘；端子与 PCB 铜焊盘分别建模。目标设计及工艺尚待验收。</p><div class="grid">{blocks}</div><ul>{notes}</ul></main>',encoding='utf8')
        return str(path)
    if spec.get('family')=='connector':
        electrical=sum(p.get('role','electrical')=='electrical' for p in spec['pads'])
        mounting=len(spec['pads'])-electrical
        notes=''.join(f'<li>{html.escape(str(n))}</li>' for n in spec.get('unresolved',[])+spec.get('notes',[]))
        path=output/(spec['name']+'_preview.html')
        path.write_text(f'<!doctype html><meta charset="utf-8"><title>{title}</title><style>body{{font:15px Segoe UI,Microsoft YaHei,sans-serif;background:#f2f5fa;color:#24344c;margin:32px}}main{{max-width:1150px;margin:auto}}.grid{{display:grid;grid-template-columns:1fr 1fr;gap:20px}}section{{background:white;padding:18px;border-radius:14px}}h2{{font-size:17px}}li,p{{line-height:1.8}}</style><main><h1>{title} · 连接器</h1><p>PCB 顶视 · mm · 蓝=铜，绿=阻焊开口，橙=锡膏。{electrical} 个电气接点、{mounting} 个机械固定焊盘。MP 标签仅供预览识别，原生固定焊盘不编号。预览不等于目标设计验收。</p><div class="grid">{blocks}</div><ul>{notes}</ul></main>',encoding='utf8')
        return str(path)
    (output/(spec['name']+'_preview.html')).write_text(f'<!doctype html><meta charset="utf-8"><title>{title}</title><style>body{{font:15px Segoe UI,Microsoft YaHei,sans-serif;background:#f2f5fa;color:#24344c;margin:32px}}main{{max-width:1150px;margin:auto}}.grid{{display:grid;grid-template-columns:1fr 1fr;gap:20px}}section{{background:white;padding:18px;border-radius:14px}}h2{{font-size:17px}}p{{line-height:1.8}}</style><main><h1>{title} · 异形 QFN</h1><p>官方图 p47 顶视方向 · mm · 蓝=铜，绿=阻焊开口，橙=锡膏。14 个实体引脚；10 号 SMD，其他 NSMD。预览不等于目标工程制造验收。</p><div class="grid">{blocks}</div><p>PCB 焊盘与器件端子不同；3D 端子需另按 p46。工艺预设、参考尺寸及验证范围见报告。</p></main>',encoding='utf8')
    return str(output/(spec['name']+'_preview.html'))
