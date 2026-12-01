"""Build the locally reviewed Silergy SM8398A Rev. 1.0 library."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

from shapely.geometry import Polygon, box
from shapely.geometry.polygon import orient

BASE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BASE / 'orcad-assistant'))
import assistant_core as core
import pcb_workflow
import model3d_pipeline
import library_manager
import datasheet_archive
import polygon_smd

NAME = 'SM8398A_QFN16_2P5X2P5_P0450'

def rectangle(x, y, width, height):
    return box(x-width/2, y-height/2, x+width/2, y+height/2)

def vertices(polygon):
    return [[round(x, 6), round(y, 6)] for x, y in orient(polygon).exterior.coords[:-1]]

def peripheral_pad(side, index, inner, outer, width, bevel):
    """Start with the left edge, then rotate to bottom, right and top."""
    y = (.675, .225, -.225, -.675)[index]
    low, high = y-width/2, y+width/2
    coords = [(-outer, low), (-inner, low), (-inner, high), (-outer, high)]
    if index == 0:
        coords[2:3] = [(-inner, high-bevel), (-inner-bevel, high)]
    elif index == 3:
        coords[1:2] = [(-inner-bevel, low), (-inner, low+bevel)]
    return Polygon([rotate(x,y,side) for x,y in coords])

def rotate(x,y,side):
    return ((x,y),(-y,x),(-x,-y),(y,-x))[side]

def project_from_pdf(pdf):
    import fitz
    with fitz.open(pdf) as document:
        identity = ('SM8398ARHQ' in document[1].get_text()
                    and 'Figure16' in document[18].get_text()
                    and 'Recommended PCB layout' in document[20].get_text())
    if not identity:
        raise ValueError('PDF does not match the reviewed SM8398ARHQ pages')
    digest = hashlib.sha256(pdf.read_bytes()).hexdigest()
    if digest != 'a41957aac89fe598fa6257fc0bd4e1db99311c70a5fe1b0abeac613c9693d720':
        raise ValueError('The PDF differs from the revision used to verify this footprint')
    # p21 land sketch is oriented to match the p2 pinout, pin 1 on left at +Y.
    pads, terminals = [], []
    for side in range(4):
        for index in range(4):
            pin = str(4*side+index+1)
            x, y = rotate(-1.20,(.675,.225,-.225,-.675)[index],side)
            copper = peripheral_pad(side,index,.80,1.60,.25,.15)
            terminal = peripheral_pad(side,index,.85,1.25,.20,.10)
            assert copper.covers(terminal)
            pads.append(dict(id=pin,xy=[x,y],copper=[vertices(copper)],
                             mask=[vertices(copper.buffer(.025,join_style=2))],
                             paste=[vertices(copper.buffer(-.015,join_style=2))],mask_type='NSMD'))
            terminals.append(dict(id=pin,outline=vertices(terminal)))
    ep = rectangle(0,0,.70,.80)
    pads.append(dict(id='EP',xy=[0,0],copper=[vertices(ep)],
                     mask=[vertices(ep.buffer(.025,join_style=2))],
                     paste=[vertices(rectangle(0,0,.56,.64))],mask_type='NSMD'))
    # The p21 bottom-view EP chamfer is at upper right. In top-view XY it
    # belongs at upper left. Its size is unmarked, so .15 mm is an approximation.
    terminals.append(dict(id='EP',outline=[[-.35,-.4],[.35,-.4],[.35,.4],[-.20,.4],[-.35,.25]]))
    silk = [[[-1.25,1.25],[-1.25,1.05]],[[-1.25,1.25],[-1.05,1.25]],
            [[1.25,1.25],[1.25,1.05]],[[1.25,1.25],[1.05,1.25]],
            [[1.25,-1.25],[1.25,-1.05]],[[1.25,-1.25],[1.05,-1.25]],
            [[-1.25,-1.25],[-1.25,-1.05]],[[-1.25,-1.25],[-1.05,-1.25]],
            [[-1.59,1.25],[-1.40,1.25]]]
    from shapely.geometry import LineString
    assert min(LineString(line).buffer(.05).distance(Polygon(p['mask'][0]))
               for line in silk for p in pads) >= .16
    process = '阻焊每边扩 0.025 mm，周边锡膏每边内缩 0.015 mm，EP 单窗 0.56 × 0.64 mm（64%）。这些是钢网及阻焊预设。'
    notes = [
        'p21 推荐铜焊盘采用 0.25 × 0.80 mm，脚距 0.45 mm，铜外沿 3.20 × 3.20 mm，内角 0.15 mm × 45°，EP 0.70 × 0.80 mm。',
        'p2 与 p21 顶视对齐，1 脚位于左侧最上方。中心 EP 单独编号并接 GND。',
        process,
        'p20 建议在目标板的 EP 接地铜上放 4 个散热过孔。按板厂工艺决定过孔和阻焊，封装内为单一 EP 焊盘。',
    ]
    sources = [
        dict(page=21, field='package_outline', text='QFN 2.40–2.60 mm (X/Y), height 0.45–0.65 mm, standoff 0–0.05 mm.'),
        dict(page=21, field='recommended_copper', text=notes[0]),
        dict(page=2, field='pinout', text='SM8398ARHQ, TOP VIEW, pin 1 upper-left on left edge, GND EP.'),
        dict(page=19, field='symbol_layout', text='Figure 16 application schematic with reference to p1 Figure 1.'),
        dict(page=20, field='thermal_via', text='Four ground vias on the exposed pad in the PCB application layout.'),
    ]
    spec = dict(kind='polygon_smd', revision=1, family='qfn', name=NAME,
                package_label='Silergy SM8398ARHQ · 16 + EP', isolated_board_check=True,
                body=[2.5,2.5], height_min=.45, height_nominal=.55, height_max=.65,
                courtyard_excess=.25, pads=pads, sources=sources, notes=notes,
                assembly_outline=[[-1.25,-1.25],[1.25,-1.25],[1.25,1.25],[-.99,1.25],[-1.25,.99]],
                silkscreen_segments=silk, render_silkscreen=True, ref_position=[0,2.02],
                source_pdf_sha256=digest,
                terminal_profile=dict(total_height=.55, standoff=.025, terminal_thickness=.08,
                    contours=terminals, dimension_source='Silergy SM8398A Rev. 1.0 p21 package outline, midpoints',
                    notice='端子按 p21 器件图建模。0.55 mm 总高及 0.025 mm 离板为范围中点。端子金属厚度、EP 削角与 1 脚标记为外观近似。'))
    layout = {
        '1':('BS','PWR','TOP',60),
        '2':('IN','PWR','LEFT',20),'3':('IN','PWR','LEFT',30),'4':('IN','PWR','LEFT',40),
        '5':('LX','OUT','RIGHT',20),'6':('GND','GND','BOT',40),
        '7':('PG','OUT','TOP',40),'8':('MODE','IN','LEFT',70),
        '9':('EN','IN','LEFT',60),'10':('ILMT','IN','RIGHT',80),
        '11':('FB','IN','RIGHT',60),'12':('BYP','PWR','LEFT',80),
        '13':('VCC','OUT','RIGHT',70),'14':('GND','GND','BOT',50),
        '15':('LX','OUT','RIGHT',30),'16':('LX','OUT','RIGHT',40),
        'EP':('GND','GND','BOT',60),
    }
    p = core.new_project()
    p.update(device='SM8398A', footprint=NAME, manufacturer='Silergy',
             description='SM8398ARHQ synchronous buck converter',
             profile='power', library_category='ic-power', expected_count=17,
             sources=[dict(path=str(pdf),sha256=digest)])
    p['pins'] = [dict(id=pid,name=name,type=kind,side=side,group=name,part='A',
                      confidence=1.,page=2,source=str(pdf),conflicts=[],
                      raw=f'p2 {pid} {name}' + (' · open drain (p1)' if pid=='7' else ''))
                 for pid,(name,kind,side,_) in layout.items()]
    width = height = 100
    p['symbol_layout'] = dict(frame=[width, height],pins={pid:dict(side=side,offset=offset)
                     for pid,(_,_,side,offset) in layout.items()})
    p['symbol_pin_length'] = 10
    p['symbol_graphics'] = dict(
        designator='U', frame_visible=False, pin_names_visible=True, pin_length_style='short',
        segments=[[0, 0, width, 0], [width, 0, width, height],
                  [width, height, 0, height], [0, height, 0, 0]],
    )
    p['pcb'] = dict(spec=spec, confirmed=True, needs=[], notes=notes, sources=sources)
    p['reviewed'] = [issue['key'] for issue in core.issues(p) if not issue['blocking']]
    polygon_smd.validate(spec)
    assert len(pads)==17 and set(layout)=={pad['id'] for pad in pads}
    return p

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('pdf', type=Path)
    parser.add_argument('--state', type=Path, default=BASE/'orcad-assistant/workspace/examples/SM8398A')
    parser.add_argument('--environment', type=Path, default=BASE/'orcad-assistant/workspace/environment.json')
    args = parser.parse_args()
    pdf = args.pdf.resolve()
    state = args.state.resolve()
    env = core.DEFAULT_ENV.copy()
    if args.environment.is_file():
        env.update(json.loads(args.environment.read_text(encoding='utf8')))
    p = project_from_pdf(pdf)
    spec = p['pcb']['spec']
    core.atomic_json(state/'project.json', p)
    cfg,pins=core.layout(p,env)
    core.export_svg(cfg,pins,state/'SM8398A_SHORT_PREVIEW.svg',p.get('symbol_graphics'))
    polygon_smd.preview(spec,state)
    output = state/'output'
    destination = pcb_workflow.build(p,env,output,print)
    p['generated'] = destination
    result = model3d_pipeline.build(spec,{'confirmed':True},Path(destination['directory'])/'model3d',print)
    lib = library_manager.Library(state/'library',output)
    item = lib.add(p,destination,p['library_category'])
    item = lib.with_model(item['id'],result,{'confirmed':True})
    archive = datasheet_archive.Archive(state/'datasheets')
    assert not archive.capture(p) and len(archive.list(p))==1
    package = state/'SM8398A_CADENCE_SHORT.zip'
    package.write_bytes(lib.design_bytes(item['id'], include_source=True))
    core.atomic_json(state/'delivery.json',dict(id=item['id'], build=destination['directory'], package=str(package)))
    print('Complete',item['id'],package)

if __name__ == '__main__':
    main()
