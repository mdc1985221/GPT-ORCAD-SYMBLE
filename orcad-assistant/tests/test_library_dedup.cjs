const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const code=fs.readFileSync(require('node:path').join(__dirname,'../web/library.js'),'utf8');const scope={window:{addEventListener(){}}};vm.createContext(scope);vm.runInContext(code,scope);
const item=(id,pcb,model3d_status,created='2026-01-01',manufacturer='A')=>({id,device:'IC1',footprint:'PKG1',pins:8,parts:1,pcb,model3d_status,created,manufacturer});
let result=scope.preferredLibraryItems([item('new-incomplete',false,'pending','2026-11-26'),item('complete-old',true,'generated','2026-11-20'),item('complete-new',true,'generated','2026-11-21'),item('other-maker',true,'generated','2026-11-22','B'),{...item('different-package',true,'generated'),footprint:'PKG2'}]);assert.equal(result.length,3);assert.equal(result[0].id,'complete-new');assert.ok(result.some(i=>i.id==='other-maker'));assert.ok(result.some(i=>i.id==='different-package'));console.log('PASS complete preferred, newest complete tie-break, manufacturers and packages separate');

scope.document={addEventListener(){}};
vm.runInContext(fs.readFileSync(require('node:path').join(__dirname,'../web/history.js'),'utf8'),scope);
const full={...item('full',true,'generated'),footprint:'IC1_WLCSP8',symbol:true,build_passed:true,
 files:['ic.olb','ic.psm','ic.pad','ic.step'].map(path=>({path}))};
const loose={...full,id:'loose',device:'IC1_WLCSP8',package_only:true,symbol:false,pins:0,created:'2026-12-08',
 files:[{path:'ic.step'}]};
const unverified={...full,id:'unverified',build_passed:false,created:'2026-12-08'};
const missingPad={...full,id:'no-pad',created:'2026-12-08',files:full.files.filter(f=>f.path!=='ic.pad')};
const records=[loose,unverified,missingPad,full];
const keys=scope.historyVersionKeys(records);
assert.equal(keys.get(loose.id),keys.get(full.id));
assert.equal(scope.preferredLibraryItems(records,i=>keys.get(i.id))[0].id,'full');
const shared=scope.historyVersionKeys([...records,{...full,id:'other-mpn',device:'IC2'}]);
assert.notEqual(shared.get(loose.id),shared.get(full.id));
const unrelated={...loose,id:'generic-loose',device:'QFN8',footprint:'QFN8'};
const generic=scope.historyVersionKeys([unrelated,{...full,footprint:'QFN8'}]);
assert.notEqual(generic.get(unrelated.id),generic.get(full.id));
console.log('PASS history alias only folds into a unique matching MPN and complete verified files win');
for(const preferred_ids of [undefined,[],['missing'],['no-pad'],['full']]){
 const selected=scope.checkedLibraryPreference({items:[missingPad,full],preferred_ids});
 assert.equal(selected.length,1);
 assert.equal(selected[0].id,'full');
}
console.log('PASS native preference and fallback');
const sample={...full,device:'GC5623-C35YA',manufacturer:'GalaxyCore',pins:35,datasheets:[{name:'GC5623_V1.pdf',available:true}]};
assert.ok(scope.libraryMatches(sample,'gc5623c35ya GALAXY 35P v1.pdf'));
assert.ok(!scope.libraryMatches(sample,'5P'));
assert.ok(!scope.libraryMatches(sample,'缺资料'));
assert.ok(scope.libraryMatches({...sample,datasheets:[]},'缺资料'));
assert.ok(!scope.assetFlags({...sample,missing_files:['ic.pad']}).pcb);
console.log('PASS catalogue search and missing files');
const sensor={...sample,category:'ic-sensor'};
const reveal=(query,category)=>scope.libraryFiltersForTarget(sensor,query,category);
assert.equal(reveal('GC5623 35P','ic-sensor').search,'GC5623 35P');
assert.equal(reveal('cfe644d15c14aee33568c4cd','ic-sensor').search,sensor.device);
assert.equal(reveal('缺资料','ic-sensor').category,'ic-sensor');
assert.equal(reveal('','resistor').category,'');
console.log('PASS direct version links reveal target and retain compatible filters');
