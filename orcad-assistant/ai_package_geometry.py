"""Translate documented AI extraction candidates into local preview inputs."""
import math
import re

import footprint_pipeline as footprint
import model3d_pipeline
from polygon_smd import with_rounded_pads


UNITS = {'mm': 1, 'um': .001, 'mil': .0254, 'inch': 25.4}
VECTOR_LENGTH = {'body': 2, 'pitch': 2, 'bga_center': 2, 'optical_center': 2,
                 'sensor_array': 2, 'row_pitch_y': None}
SCALARS = {'height_min', 'height_max', 'height_nominal', 'standoff',
           'terminal_thickness', 'ball_dia', 'ball_height', 'pad_dia',
           'paste_dia', 'mask_margin', 'glass_thickness'}


def documented(row, pages):
    return (isinstance(row, dict) and type(row.get('page')) is int
            and 1 <= row['page'] <= pages and isinstance(row.get('evidence'), str)
            and bool(row['evidence'].strip()))


def coordinates(values, count=None):
    if (not isinstance(values, list) or not values or (count is not None and len(values) != count)
            or len(values) > 512
            or any(type(value) not in (float, int) or not math.isfinite(value) or abs(value) > 100_000
                   for value in values)):
        raise ValueError('提取结果含无效尺寸或坐标')
    return values


def dimensions(result):
    values, evidence = {}, []
    for row in result['geometry']:
        if not documented(row, result['page_count']):
            continue
        field, unit = row.get('field'), row.get('unit')
        if field not in SCALARS and field not in VECTOR_LENGTH or unit not in UNITS:
            continue
        numbers = coordinates(row.get('values'), VECTOR_LENGTH.get(field, 1))
        converted = [round(number * UNITS[unit], 8) for number in numbers]
        value = converted[0] if field in SCALARS else converted
        if field in values and values[field] != value:
            raise ValueError(f'{field} 在规格书中的候选值冲突')
        values[field] = value
        evidence.append(dict(kind='datasheet', field=field, value=value, unit='mm',
                             page=row['page'], text=row['evidence'][:500]))
    return values, evidence


def parse_lands(result, evidence, ids):
    pads = []
    for land in result['lands']:
        if not documented(land, result['page_count']):
            raise ValueError('PCB 焊盘缺少图纸页码或尺寸依据')
        pad = dict(id=land['id'], xy=coordinates(land.get('center'), 2))
        for layer in ('copper', 'mask', 'paste'):
            pad[layer] = [[coordinates(point, 2) for point in contour] for contour in land[layer]]
        if pad['copper']:
            for layer in ('mask', 'paste'):
                if not pad[layer]:
                    pad[layer] = pad['copper']
                    evidence.append(dict(kind='preset', field=f"{pad['id']} {layer}",
                                         text='开口暂等于铜轮廓，待工艺核对'))
        pads.append(pad)
        evidence.append(dict(kind='datasheet', field=f"PCB 焊盘 {pad['id']}", page=land['page'],
                             text=land['evidence'][:500]))
    if {pad['id'] for pad in pads} != ids:
        raise ValueError('PCB 焊盘编号与原理图脚号不一致')
    return pads


def polygon_spec(result, spec, evidence, ids):
    pads = parse_lands(result, evidence, ids)
    spec.update(kind='polygon_smd', revision=1, family='leadless',
                package_label=result['package'] or '贴片封装', pads=pads)
    if result['terminals']:
        terminals = []
        for row in result['terminals']:
            if not documented(row, result['page_count']):
                raise ValueError('3D 端子缺少机械图页码或尺寸依据')
            terminals.append(dict(id=row['id'], outline=[coordinates(point, 2) for point in row['outline']]))
            evidence.append(dict(kind='datasheet', field=f"3D 端子 {row['id']}", page=row['page'],
                                 text=row['evidence'][:500]))
        spec['terminal_profile'] = dict(contours=terminals)
    return with_rounded_pads(spec)


def ball_spec(spec, values, ids, package):
    required = {'pitch', 'ball_dia', 'pad_dia', 'bga_center'}
    if required - values.keys():
        raise ValueError('球阵列缺少参数：' + '、'.join(sorted(required - values.keys())))
    balls = [re.fullmatch(r'([A-Z])([1-9]\d*)', pin) for pin in ids]
    if not all(balls):
        raise ValueError('球阵列脚号与本机支持的行列格式不符')
    rows = ''.join(sorted({ball[1] for ball in balls}))
    cols = max(int(ball[2]) for ball in balls)
    pitch = values['pitch']
    intervals = values.get('row_pitch_y', [pitch[1]] * (len(rows)-1))
    cx, cy = values['bga_center']
    width, height = spec['body']
    xgap = (width - (cols-1)*pitch[0])/2
    ygap = (height - sum(intervals))/2
    optical = values.get('optical_center')
    spec.update(package_family='sensor' if optical is not None else 'bga', rows=rows, cols=cols,
                pitch=pitch, row_pitch_y=intervals,
                missing=sorted({row+str(col) for row in rows for col in range(1, cols+1)}-ids),
                centers=dict(BGA=[cx,cy], OPT=optical or [0,0]),
                edge=dict(left_to_col1=xgap+cx, right_to_colN=xgap-cx,
                          top_to_rowA=ygap-cy, bottom_to_rowN=ygap+cy),
                kicad_version=6, orientation_source=f'AI 提取的 {package} 顶视坐标，待核对')
    spec.update({key: values[key] for key in required-{'pitch', 'bga_center'}})
    for field, default in (('paste_dia',values['pad_dia']), ('mask_margin',0)):
        spec[field] = values.get(field, default)
        if field not in values:
            spec['evidence'].append(dict(kind='preset', field=field, value=default, unit='mm',
                                         text='开口暂等于铜尺寸，待工艺核对'))
    for key in ('ball_height', 'sensor_array', 'glass_thickness'):
        if key in values:
            spec[key] = values[key]
    if 'sensor_array' in spec and optical is None:
        raise ValueError('感光封装缺少光学中心坐标')
    return spec


def model_candidate(project, values):
    pcb = project['pcb']
    spec = pcb['spec']
    options = dict(enabled=True, confirmed=True, total_height=values['height_nominal'],
                   dimension_source='AI 机械参数候选 · 按规格书页码核对')
    if spec.get('kind') == 'polygon_smd':
        if not {'standoff', 'terminal_thickness'} <= values.keys() or not spec.get('terminal_profile'):
            raise ValueError('3D 缺少独立机械端子轮廓、站高或端子厚度')
        stand, thickness = values['standoff'], values['terminal_thickness']
        if not 0 <= stand < thickness < options['total_height']:
            raise ValueError('端子厚度、站高及封装总高不一致')
        spec['terminal_profile'].update(total_height=options['total_height'], standoff=stand,
            terminal_thickness=thickness, notice='按规格书机械轮廓生成简化外观')
    else:
        options['ball_height'] = values.get('ball_height')
    model3d_pipeline.plan(spec, options)
    project['model3d'] = dict(options, confirmed=False, enabled=False)


def apply_candidate(project, result):
    """Fill missing previews with validated candidates. Existing specs take precedence."""
    pcb = project['pcb']
    notes = pcb.setdefault('notes', [])
    existing_spec=pcb.get('spec') or {}
    replace_preview_lands = (pcb.get('review_method') == 'datasheet_candidate'
                             and existing_spec.get('kind') == 'polygon_smd' and result.get('lands'))
    if not result.get('geometry') and not replace_preview_lands:
        return
    try:
        values, evidence = dimensions(result)
        pcb.setdefault('sources', []).extend(evidence)
        if replace_preview_lands:
            from polygon_smd import validate, with_rounded_pads
            existing=pcb['spec']
            candidate=dict(existing)
            candidate['pads']=parse_lands(result,evidence,{pin['id'] for pin in project['pins']})
            candidate['sources']=(existing.get('sources') or [])+evidence
            candidate['evidence']=(existing.get('evidence') or [])+evidence
            candidate['notes']=list(dict.fromkeys((existing.get('notes') or [])+
                ['AI 提取的 PCB 推荐焊盘轮廓待核对。']))
            validate(candidate)
            pcb['spec']=with_rounded_pads(candidate)
            pcb['sources']=candidate['sources']
            pcb['confirmed']=False
            pcb['review_method']='ai_candidate'
            notes.extend(candidate['notes'])
        if not pcb.get('spec'):
            required = {'body', 'height_max'}
            if required - values.keys():
                raise ValueError('缺少本体尺寸或最大高度')
            name = re.sub(r'[^A-Za-z0-9]+', '_', project['device']+'_'+result['package']).strip('_')
            if not name or not name[0].isalpha():
                name = 'PKG_'+name
            spec = dict(name=name[:40], descr='Datasheet extraction candidate; PCB top view, mm',
                        body=values['body'], height_min=values.get('height_min',0),
                        height_max=values['height_max'], courtyard_excess=.25, evidence=evidence[:])
            spec['evidence'].append(dict(kind='preset', field='courtyard_excess', value=.25, unit='mm',
                                         text='工具预设，待按装配要求核对'))
            ids = {pin['id'] for pin in project['pins']}
            if result['lands']:
                spec = polygon_spec(result, spec, spec['evidence'], ids)
            elif pcb.get('package_family') != 'lga' and re.search(r'BGA|CSP', result['package'], re.I):
                spec = ball_spec(spec, values, ids, result['package'])
            else:
                raise ValueError('缺少独立的推荐 PCB 焊盘轮廓')
            footprint.geometry(spec)
            footprint.require_height(spec)
            if footprint.electrical_ids(spec) != ids:
                raise ValueError('PCB 与原理图实体脚号不一致')
            pcb.update(spec=spec, needs=[], confirmed=False, review_method='ai_candidate')
            project['footprint'] = spec['name']
            notes.append('已生成 PCB 参数候选。请核对顶视、尺寸来源、阻焊与锡膏后确认。')
        if not project.get('model3d') and pcb.get('review_method') == 'ai_candidate':
            model_candidate(project, values)
    except (ValueError, KeyError, TypeError, OverflowError) as exc:
        notes.append('AI 参数需补齐或修正：'+str(exc))
