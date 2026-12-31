import sys,json,hashlib,tempfile,copy,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import standard_smd as sm,polygon_smd,model3d_pipeline as model
class StandardSmdTests(unittest.TestCase):
 def test_reviewed_single_package_with_process_preset_enables_only_mechanical_auto_review(self):
  from unittest.mock import patch
  from pcb_workflow import review_imported_parameters

  recipe = json.loads((sm.BASE / 'templates/standard_smd/adum3160.json').read_text(encoding='utf8'))
  with tempfile.TemporaryDirectory() as folder:
   path = Path(folder) / 'renamed.pdf'
   path.write_bytes(b'%PDF-review-fixture')
   digest = hashlib.sha256(path.read_bytes()).hexdigest()
   recipe['source']['sha256'] = digest
   with patch.object(sm, 'reviewed_pdf_candidates', return_value=[recipe]):
    project = sm.reviewed_pdf_project(path)
   review_imported_parameters(project, digest)
  pcb = project['pcb']
  spec = pcb['spec']
  self.assertEqual(len(spec['pads']), 16)
  self.assertEqual(spec['height_max'], 2.65)
  self.assertFalse(pcb['confirmed'])
  self.assertEqual(next(row['kind'] for row in spec['evidence'] if row['field']=='pad.copper'), 'preset')
  self.assertTrue(project['model3d']['confirmed'])
  self.assertEqual(project['model3d']['total_height'], 2.50)

 def test_gullwing_family_pdf_requires_explicit_choice_and_preserves_pin_source(self):
  from unittest.mock import patch
  from assistant_core import PackageSelectionRequired
  recipe, spec, path = self.fixture('LM358BIDR')
  with patch.object(sm, 'catalog', return_value=[recipe]):
   with self.assertRaises(PackageSelectionRequired):
    sm.reviewed_pdf_project(path)
   project = sm.reviewed_pdf_project(path, spec['name'])
  self.assertEqual(project['footprint'], spec['name'])
  self.assertEqual(len(project['pins']), 8)
  self.assertEqual({pin['page'] for pin in project['pins']}, {recipe['source']['pin_page']})
  self.assertEqual(project['pcb']['spec']['evidence'], spec['evidence'])

 def fixture(self,device):
  r=copy.deepcopy(next(r for r in sm.catalog() if r['device']==device));temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup);p=Path(temp.name)/'reviewed.pdf';p.write_bytes(b'%PDF-test-fixture');r['source']['sha256']=hashlib.sha256(p.read_bytes()).hexdigest();return r,sm.specification(r,p),p
 def test_series_specific_pads_and_inductor_layout(self):
  _,r,_=self.fixture('R0402_CRCW');_,c,_=self.fixture('C0402_VJ');self.assertNotEqual(r['pads'][0]['copper'],c['pads'][0]['copper']);self.assertEqual(c['height_selection'],'maximum_envelope')
  rec,s,_=self.fixture('L_SRN2012T_4R7K');self.assertEqual(rec['pad'],[1.02,1.78]);self.assertAlmostEqual(2*rec['pad'][0]+rec['gap'],2.80)
  self.assertEqual(len(polygon_smd.validate(s)),2)

 def test_inductor_silkscreen_wraps_around_pad_openings(self):
  from shapely.geometry import LineString, Polygon
  from shapely.ops import linemerge
  for recipe in sm.catalog():
   if recipe['category'] != 'inductor':
    continue
   with self.subTest(device=recipe['device']):
    _, spec, _ = self.fixture(recipe['device'])
    segments = [LineString(segment) for segment in spec['silkscreen_segments']]
    rails = list(linemerge(segments).geoms)
    self.assertEqual(len(rails), 2)
    self.assertEqual(sum(rail.bounds[1] > 0 for rail in rails), 1)
    for rail in rails:
     self.assertFalse(rail.is_ring)
     self.assertLess(rail.bounds[0], -spec['body_max'][0] / 2)
     self.assertGreater(rail.bounds[2], spec['body_max'][0] / 2)
    for pad in spec['pads']:
     for layer in ('copper', 'mask'):
      for contour in pad[layer]:
       self.assertGreaterEqual(min(Polygon(contour).distance(rail) for rail in rails) - .05, .20)
    self.assertEqual(polygon_smd.svg(spec).count('stroke="#db893f"'), len(segments))
 def test_changed_source_rejected_and_height_not_silently_overridden(self):
  r,s,path=self.fixture('C0603_VJ');path.write_bytes(b'%PDF-new-version')
  with self.assertRaises(ValueError):sm.specification(r,path)
  with self.assertRaises(ValueError):model.plan(s,{'confirmed':True,'total_height':2.0})
  self.assertEqual(model.plan(s,{'confirmed':True})['total_height'],.97)
 def test_native_project_endpoints_on_grid_and_diode_polarity(self):
  import assistant_core as core
  r,s,_=self.fixture('D_1N4148WT_SOD523');p=sm.project(r,s);cfg,pins=core.layout(p,core.DEFAULT_ENV)
  self.assertEqual({pin[0]:pin[1] for pin in pins},{'1':'K','2':'A'})
  self.assertTrue(all(v%10==0 for pin in pins for v in pin[3:]));self.assertEqual(p['symbol_graphics']['designator'],'D')
 def test_all_recipes_have_sources_and_separate_copper_mask_paste(self):
  for recipe in sm.catalog():
   if 'file' not in recipe['source']:
    continue
   r,s,_=self.fixture(recipe['device']);polygon_smd.validate(s);self.assertTrue(r['source']['url'].startswith('https://'));self.assertEqual(len(r['source']['sha256']),64);self.assertEqual(s['pads'][0]['id'],'1')
 def test_soc_0201_compact_envelope(self):
  recipe = next(r for r in sm.catalog() if r['device']=='0201C-SOC')
  spec = sm.specification(recipe, None)
  self.assertEqual(polygon_smd.validate(spec), [('1', -.18, 0), ('2', .18, 0)])
  for layer, span in (('copper', .56), ('mask', .59), ('paste', .56)):
   vertices = [point for pad in spec['pads'] for point in pad[layer][0]]
   self.assertAlmostEqual(max(x for x,y in vertices)-min(x for x,y in vertices), span)
   self.assertTrue(all(abs(x)<.30 and abs(y)<.15 for x,y in vertices))
  self.assertEqual(sm.project(recipe,spec)['symbol_graphics']['texts'][0]['text'], '0201')
  invalid = copy.deepcopy(recipe)
  invalid['compact_land']['mask_per_edge'] = .03
  with self.assertRaisesRegex(ValueError, '超出标称本体投影'):
   sm.specification(invalid, None)
 def test_standard_0201_uses_kicad_copper_and_offset_paste(self):
  recipe = next(r for r in sm.catalog() if r['device']=='0201C')
  spec = sm.specification(recipe, None)
  self.assertEqual(polygon_smd.validate(spec), [('1', -.32, 0), ('2', .32, 0)])
  right = spec['pads'][1]
  def envelope(layer):
   x, y = zip(*right[layer][0])
   return min(x), min(y), max(x), max(y)
  for layer, expected in [('copper', (.09,-.20,.55,.20)), ('paste', (.186,-.18,.504,.18))]:
   for actual, want in zip(envelope(layer), expected):
    self.assertAlmostEqual(actual,want)
  self.assertEqual(sm.project(recipe,spec)['symbol_graphics']['texts'][0]['text'], '0201')
 def test_package_text_only_on_rc_and_short_pins_keep_connectivity(self):
  import assistant_core as core
  import xml.etree.ElementTree as ET
  for name in ('R0402_CRCW','C0603_VJ','L_SRN2012T_4R7K','D_1N4148WT_SOD523'):
   r,s,_=self.fixture(name);p=sm.project(r,s);cfg,pins=core.layout(p,core.DEFAULT_ENV);g=p['symbol_graphics'];rc=r['category'] in ('resistor','capacitor')
   self.assertEqual({x[0]:x[1] for x in pins},{x['id']:x['name'] for x in p['pins']})
   self.assertTrue(all(v%10==0 for pin in pins for v in pin[3:]))
   self.assertEqual({abs(x-hx)+abs(y-hy) for _,_,_,x,y,hx,hy in pins},{10 if rc else 30})
   with tempfile.TemporaryDirectory() as d:
    path=Path(d)/'preview.svg';core.export_svg(cfg,pins,path,g);svg=ET.fromstring(path.read_text(encoding='utf8'));texts=[e for e in svg.iter() if e.tag.endswith('text')];sizes=[e.text for e in texts if e.get('data-package-size')]
    self.assertEqual(sizes,[name[1:5]] if rc else [])
    # Names can be hidden without deleting numbers or diode polarity.
    self.assertEqual(len(texts),4 if rc else 5)
   if rc:
    self.assertFalse(g['pin_names_visible']);self.assertEqual(g['pin_length_style'],'short')
    self.assertLess(cfg['REF_POS'][1],0);self.assertLess(cfg['VAL_POS'][1],0)
  r,s,_=self.fixture('R0402_CRCW');r['device']='R0201_EXAMPLE'
  self.assertEqual(sm.project(r,s)['symbol_graphics']['texts'][0]['text'],'0201')

 def test_gullwing_top_view_pin_mapping_and_stencil(self):
  from assistant_core import DEFAULT_ENV, layout
  references = {
   'MMBT3904LT1G': ({'1': (-.95, -.975), '2': (.95, -.975), '3': (0, .975)},
                   ['B', 'E', 'C']),
   'LM358BIDR': ({'1': (-2.7, 1.905), '2': (-2.7, .635), '3': (-2.7, -.635), '4': (-2.7, -1.905),
                 '5': (2.7, -1.905), '6': (2.7, -.635), '7': (2.7, .635), '8': (2.7, 1.905)},
                ['OUT1', 'IN1-', 'IN1+', 'V-', 'IN2+', 'IN2-', 'OUT2', 'V+']),
  }
  for name, (coordinates, names) in references.items():
   with self.subTest(name=name):
    recipe, spec, _ = self.fixture(name)
    project = sm.project(recipe, spec)
    self.assertEqual(dict((pin, (x, y)) for pin, x, y in polygon_smd.validate(spec)), coordinates)
    self.assertEqual([pin['name'] for pin in project['pins']], names)
    _, pins = layout(project, DEFAULT_ENV)
    self.assertTrue(all(v % 10 == 0 for pin in pins for v in pin[3:]))
    self.assertFalse(project.get('symbol_graphics', {}).get('texts'))
    model.plan(spec, {'confirmed': True})
  _, spec, _ = self.fixture('LM358BIDR')
  for pad in spec['pads']:
   self.assertEqual(pad['paste'], pad['copper'])
   self.assertGreater(len(pad['copper'][0]), 4)
  spec['standard_recipe']['terminal']['overall'] = 8
  with self.assertRaisesRegex(ValueError, '接触区超出铜焊盘'):
   model.plan(spec, {'confirmed': True})

if __name__=='__main__':unittest.main()
