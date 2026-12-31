/* The catalogue previews saved builds; editor drafts remain independent. */
let libraryData=null,librarySelected=null,libraryDetail=null,libraryCategory='',librarySearch='',libraryPreview='symbol',libraryPart='A';
let libraryFetch=0,libraryListFetch=0,libraryVersions='preferred';
// Version-scoped inventory helpers. Never infer a deliverable from a sibling version.
function assetFlags(item){
 const names=(item?.files||[]).filter(f=>!(item?.missing_files||[]).includes(f.path)).map(f=>String(f.path||'').toLowerCase());
 return {olb:names.some(n=>n.endsWith('.olb')),pcb:names.some(n=>n.endsWith('.psm'))&&names.some(n=>n.endsWith('.pad')),
         step:names.some(n=>n.endsWith('.step')),dra:names.some(n=>n.endsWith('.dra'))};
}
function statusMarkup(flags,hasPdf){
 const badge=(ok,label)=>`<span class="catalog-tag ${ok?'':'pending'}">${label}${ok?' ✓':' 待补'}</span>`;
 return `设计文件：${badge(flags.olb,'OLB')}${badge(flags.pcb,'PCB')}${badge(flags.step,'STEP')}${badge(hasPdf,'规格书 PDF')}`;
}
async function fillAssetStatus(item,history=false){
 const box=$('asset-status');if(!box||!item)return;
 const selected=history?historySelected:librarySelected;
 try{
  const r=await api('/api/library/datasheets?id='+encodeURIComponent(item.id)+(history?'&history=1':''));
  const hasPdf=(r.items||[]).some(d=>d.available);
  if((history?historySelected:librarySelected)!==selected||!box.isConnected)return;
  box.innerHTML=statusMarkup(assetFlags(item),hasPdf);
 }catch(e){if(box.isConnected)box.innerHTML=statusMarkup(assetFlags(item),false)}
}
function zipLabel(flags,includeDra){
 const parts=[flags.olb?'OLB':'',flags.pcb?'PCB':'',flags.step?'STEP':'',includeDra&&flags.dra?'DRA':''].filter(Boolean).join(' / ')||'库文件';
 return '下载设计 ZIP（包内：'+parts+(flags.dra&&!includeDra?'；DRA 可勾选加入':'')+'）';
}
function normalizeIdentity(value){return String(value??'').trim().toUpperCase()}
function libraryVersionKey(item){
 return JSON.stringify([item.manufacturer,item.device,item.footprint,item.pins,item.parts].map(normalizeIdentity));
}
function versionScore(item){
 const extensions=new Set((item.files||[]).filter(f=>!(item.missing_files||[]).includes(f.path)).map(file=>String(file.path).split('.').pop().toLowerCase()));
 const olb=item.files?extensions.has('olb'):item.symbol!==false;
 const pcb=item.files?extensions.has('psm')&&extensions.has('pad'):!!item.pcb;
 const step=item.files?extensions.has('step'):item.model3d_status==='generated';
 return 2*(Number(olb)+Number(pcb)+Number(step))+Number(item.status==='PASS'||item.build_passed===true);
}
function preferredLibraryItems(items,keyFor=libraryVersionKey){
 const groups=new Map();
 for(const item of items){
  const key=keyFor(item),old=groups.get(key),score=versionScore(item),previous=old&&versionScore(old);
  if(!old||score>previous||(score===previous&&String(item.created)>String(old.created)))groups.set(key,item);
 }
 return [...groups.values()];
}
function checkedLibraryPreference(data){
 const expected=preferredLibraryItems(data.items);
 const ids=data.preferred_ids;
 if(!Array.isArray(ids)||ids.length!==expected.length||expected.some((item,i)=>item.id!==ids[i]))return expected;
 const byId=new Map(data.items.map(item=>[item.id,item]));
 return ids.map(id=>byId.get(id));
}
function displayedLibraryItems(){return libraryVersions==='all'?libraryData.items:checkedLibraryPreference(libraryData)}
function libraryOptions(value){return (state?.library_categories||[]).map(c=>`<option value="${c.id}" ${c.id===value?'selected':''}>${esc(c.label)}</option>`).join('')}
async function openMatchedLibrary(id){
 libraryCategory='';librarySearch='';librarySelected=id;
 await libraryPage(id);
}
async function libraryPage(matchedId){
 ++libraryFetch;document.body.classList.add('library-mode');location.hash='library';$('nav-library').classList.add('active');$('nav-editor').classList.remove('active');
 $('catalog').innerHTML=`<div class="catalog-bar"><h1>器件库</h1><p>分类保存 · 预览已生成版本 · 直接用于 Cadence</p><span class="spacer"></span><button onclick="editorPage()">返回编辑</button><button onclick="loadLibrary(null,true)">刷新器件库</button><button onclick="scanLibrary()">收录历史结果</button></div><div class="catalog-location" role="status"><strong id="library-location-count">正在读取器件库…</strong><code id="library-location-path"></code></div><div class="catalog-toolbar"><span>当前器件入库分类</span><select id="library-build-category" onchange="act({action:'library-category',category:this.value})">${libraryOptions(state?.project.library_category||state?.library_suggestion||'other')}</select><button id="library-add-current" onclick="addCurrentLibrary()">收录当前结果</button><span class="catalog-muted">验证通过后自动入库，分类可修改</span></div><div class="catalog-grid"><aside class="catalog-categories" id="library-categories"></aside><section class="catalog-items"><input class="catalog-search" id="library-search" placeholder="型号、厂家、封装、35P、PDF…" value="${esc(librarySearch)}" oninput="librarySearch=this.value;renderLibraryList()" type="search" aria-label="搜索器件库"><select id="library-versions" class="catalog-classify" aria-label="器件版本"><option value="preferred">优先完整版本（去重）</option><option value="all">全部版本</option></select><div id="library-version-count" class="catalog-muted"></div><div id="library-list"></div></section><section class="catalog-detail" id="library-detail"><div class="catalog-empty">选择器件，查看符号、PCB 和库路径</div></section></div>`;
 $('library-versions').value=libraryVersions;$('library-versions').onchange=e=>{libraryVersions=e.target.value;renderLibraryList()};
 $('library-add-current').disabled=!state?.project.generated?.olb||state.job.busy;
 await loadLibrary(matchedId);
}
function editorPage(hash=''){++libraryFetch;++libraryListFetch;document.body.classList.remove('library-mode');$('nav-library').classList.remove('active');$('nav-editor').classList.add('active');location.hash=hash;if(hash==='#pcb')pcbTab();else tab(false)}
async function loadLibrary(matchedId,refresh=false){const ticket=++libraryListFetch,selection=libraryFetch;try{const data=await api(refresh?'/api/library?refresh=1':'/api/library');if(ticket!==libraryListFetch||!$('library-list'))return;libraryData=data;
 if(matchedId&&data.items.some(item=>item.id===matchedId)&&!displayedLibraryItems().some(item=>item.id===matchedId)){
  libraryVersions='all';$('library-versions').value=libraryVersions;
 }
 $('library-location-count').textContent='当前库 · '+data.items.length+' 条版本记录';
 $('library-location-path').textContent=data.library_path||'';
 if($('library-add-current'))$('library-add-current').disabled=!state?.project.generated?.olb||state.job.busy;if($('library-build-category')&&document.activeElement!==$('library-build-category'))$('library-build-category').value=state.project.library_category||state.library_suggestion;renderLibraryList();if(selection!==libraryFetch)return;if(librarySelected&&libraryData.items.some(i=>i.id===librarySelected))await selectLibrary(librarySelected);else if(libraryData.items.length&&!libraryCategory&&!librarySearch.trim())await selectLibrary(displayedLibraryItems()[0].id);else if(libraryData.items.length)$('library-detail').innerHTML='<div class="catalog-empty">请选择筛选结果中的器件</div>';else $('library-detail').innerHTML='<div class="catalog-empty"><strong>还没有收录器件</strong>生成并验证后会自动入库。<br>已有生成记录可点击“收录历史结果”。</div>'}catch(e){
 if(ticket!==libraryListFetch||!$('library-location-count'))return;
 if(!$('library-location-path').textContent)$('library-location-count').textContent='器件库读取失败';
 toast(e.message);
 }}
function libraryMatches(item,query){
 const norm=v=>String(v??'').normalize('NFKC').toLowerCase().replace(/[\s_.\-]+/g,'');
 const fields=[item.device,item.footprint,item.manufacturer,item.category_label,item.id,
   ...(item.datasheets||[]).map(d=>d.name),...(item.files||[]).map(f=>f.path)].map(norm);
 return query.trim().split(/\s+/).every(term=>{
   const pin=term.match(/^(\d+)(?:p|pin|脚)$/i);
   if(pin)return Number(pin[1])===Number(item.pins);
   if(term==='缺资料')return !(item.datasheets||[]).some(d=>d.available);
   if(term==='缺文件')return !!item.missing_files?.length;
   return fields.some(f=>f.includes(norm(term)));
 });
}
function renderLibraryList(){
 if(!libraryData||!$('library-list'))return;
 const visibleItems=displayedLibraryItems();
 const matches=visibleItems.filter(i=>libraryMatches(i,librarySearch));
 const items=matches.filter(i=>!libraryCategory||i.category===libraryCategory);
 const folded=libraryData.items.length-visibleItems.length;
 $('library-version-count').textContent='匹配 '+items.length+' / '+visibleItems.length+(folded?' · 折叠 '+folded+' 个旧版本':' · 全部版本');
 const count=id=>matches.filter(i=>!id||i.category===id).length;
 $('library-categories').innerHTML=[{id:'',label:'全部器件'},...libraryData.categories].map(c=>`<button class="${libraryCategory===c.id?'selected':''}" data-library-category="${c.id}">${esc(c.label)}<small>${count(c.id)}</small></button>`).join('');
 $('library-categories').querySelectorAll('button').forEach(b=>b.onclick=()=>{libraryCategory=b.dataset.libraryCategory;renderLibraryList()});
 if(librarySelected&&!items.some(i=>i.id===librarySelected)){++libraryFetch;librarySelected=null;libraryDetail=null;$('library-preview')?._disposeModel?.();$('library-detail').innerHTML='<div class="catalog-empty">请选择筛选结果中的器件</div>'}
 $('library-list').innerHTML=items.map(i=>`<article class="catalog-card ${librarySelected===i.id?'selected':''}" data-library-item="${i.id}"><h3>${esc(i.device)}</h3><p>${esc(i.footprint)} · ${i.pins} PIN · ${i.parts} PART</p><div class="catalog-tags">${statusMarkup(assetFlags(i),i.datasheets?.some(d=>d.available))}${i.missing_files?.length?'<span class="catalog-tag pending">缺文件 '+i.missing_files.length+'</span>':''}</div><div class="catalog-muted">${esc(i.category_label)} · ${new Date(i.created).toLocaleDateString()} · ${i.id.slice(0,6)}</div></article>`).join('')||'<div class="catalog-empty">没有匹配项。可清除筛选或切换至全部版本。</div>';
 $('library-list').querySelectorAll('[data-library-item]').forEach(c=>c.onclick=()=>selectLibrary(c.dataset.libraryItem));
}
// Direct links can point outside the current search, for example from an older version ID.
function libraryFiltersForTarget(item,query,category){
 return {
  search:libraryMatches(item,query)?query:(item.device||''),
  category:category===item.category?category:''
 };
}
async function selectLibrary(id){
 const selected=libraryData.items.find(i=>i.id===id);
 if(!selected)return;
 const filters=libraryFiltersForTarget(selected,librarySearch,libraryCategory);
 if(filters.search!==librarySearch){
  librarySearch=filters.search;
  $('library-search').value=librarySearch;
 }
 libraryCategory=filters.category;
 if(libraryVersions!=='all'&&!preferredLibraryItems(libraryData.items).some(i=>i.id===id)){libraryVersions='all';if($('library-versions'))$('library-versions').value='all'}
 const request=++libraryFetch;
 librarySelected=id;
 libraryDetail=null;
 $('library-preview')?._disposeModel?.();
 renderLibraryList();
 if(librarySelected!==id)return;
 $('library-list').querySelector('.catalog-card.selected')?.scrollIntoView({block:'nearest'});
 $('library-detail').innerHTML=`<h2>${esc(selected.device||'器件')}</h2><div class="catalog-empty">正在加载所选版本…</div>`;
 try{const item=await api('/api/library/item?id='+encodeURIComponent(id));if(request!==libraryFetch||librarySelected!==id||!$('library-list'))return;if(item.id!==id)throw Error('返回的器件版本不一致，请刷新重试');libraryDetail=item;libraryPart=item.sections[0]?.part||'A';renderLibraryDetail()}catch(e){if(request!==libraryFetch||!$('library-list'))return;libraryDetail=null;$('library-detail').innerHTML=`<div class="catalog-empty">所选版本加载失败：${esc(e.message)}<br><button id="library-retry">重新加载</button></div>`;$('library-retry').onclick=()=>selectLibrary(id);toast(e.message)}
}
function renderLibraryDetail(){
 const i=libraryDetail;if(!i||i.id!==librarySelected||!$('library-list'))return;
 $('library-preview')?._disposeModel?.();
 const pathRow=(key,label)=>`<div class="catalog-path"><label>${label}</label><code>${esc(i.paths[key]||'待添加')}</code><button data-copy-path="${key}" ${i.paths[key]?'':'disabled'}>复制路径</button></div>`;
 const flags=assetFlags(i);
 const hasFullZip=state?.project?.generated?.library_item===i.id&&!!state.project.generated.archive;
 $('library-detail').innerHTML=`<h2>${esc(i.device)}</h2><div class="catalog-muted">${esc(i.footprint)} · ${i.pins} PIN · ${i.parts} PART · 版本 ${i.id.slice(0,8)}</div><div class="catalog-delivery"><div id="asset-status" class="catalog-file-summary">正在核对本版本文件…</div><div class="catalog-actions"><button class="primary" id="library-download">${zipLabel(flags,false)}</button>${hasFullZip?'<button id="library-full-zip">完整工程 ZIP（含诊断）</button>':''}<button id="library-open">载入编辑</button></div><label class="catalog-dra"><input type="checkbox" id="library-include-dra">同时下载可编辑 DRA 源封装</label></div><select class="catalog-classify" id="library-category">${libraryOptions(i.category)}</select><div class="catalog-muted">更改分类后，库目录会更新，请重新复制路径。</div><div class="catalog-tabs">${[['symbol','原理符号'],['pcb','PCB 封装'],['3d','3D 模型']].map(([key,label])=>`<button data-library-preview="${key}" class="${libraryPreview===key?'selected':''}">${label}</button>`).join('')}<button style="margin-left:auto" onclick="renderLibraryPreview()">适应</button></div><div id="library-part-box"></div><div class="catalog-preview" id="library-preview"></div><div class="catalog-muted">已保存版本预览 · 2D 滚轮缩放 / 右键平移 · 3D 拖动旋转</div>${pathRow('capture','Capture 原理图库目录')}${pathRow('psmpath','Allegro · psmpath')}${pathRow('padpath','Allegro · padpath')}${pathRow('model3d','3D 模型目录')}<div class="catalog-actions"><button id="library-copy-pcb" ${i.pcb?'':'disabled'}>复制 PCB 两项路径</button><button id="library-copy-olb">复制 OLB 文件路径</button></div><div class="catalog-muted">Capture：Place Part → Add Library，选择 OLB 文件。<br>Allegro：User Preferences → Paths → Library，分别添加 psmpath / padpath。<br>同名封装的不同版本，请使用所选版本路径，避免同时加入冲突版本。</div><details><summary>库文件清单（不含日志和报告）</summary>${i.files.map(f=>`<div class="catalog-file">${esc(f.path)}</div>`).join('')}</details>`;
 $('library-category').onchange=async e=>{if(await act({action:'library-classify',id:i.id,category:e.target.value}))await loadLibrary()};
 if(i.manufacturer||i.review_notes?.length){const note=document.createElement('p');note.className='history-notice';note.textContent=[i.manufacturer?'厂家：'+i.manufacturer:'',...(i.review_notes||[])].filter(Boolean).join(' · ');$('library-detail').querySelector('h2').after(note)}
 $('library-detail').querySelectorAll('[data-library-preview]').forEach(b=>b.onclick=()=>{libraryPreview=b.dataset.libraryPreview;renderLibraryDetail()});
 $('library-detail').querySelectorAll('[data-copy-path]').forEach(b=>b.onclick=()=>copyLibraryText(i.paths[b.dataset.copyPath]));
 $('library-copy-pcb').onclick=()=>copyLibraryText(`psmpath: ${i.paths.psmpath}\npadpath: ${i.paths.padpath}`);
 $('library-copy-olb').onclick=()=>copyLibraryText(i.paths.capture+pathSeparator(i.paths.capture)+i.files.find(f=>f.path.toLowerCase().endsWith('.olb')).path.split('/').pop());
 $('library-download').onclick=()=>downloadLibrary(i.id,$('library-include-dra').checked);
 $('library-include-dra').onchange=()=>{$('library-download').textContent=zipLabel(flags,$('library-include-dra').checked)};
 if($('library-full-zip'))$('library-full-zip').onclick=()=>downloadCadence('/api/download?full=1',(i.device||'device')+'-full-project.zip');
 fillAssetStatus(i,false);
 $('library-open').onclick=async()=>{if(state.job.busy){toast('请等待当前生成任务完成');return}if(!confirm('载入这个已保存版本进行编辑？当前项目可通过“撤销”恢复。'))return;if($('pcb').dataset.dirty==='true'&&!await savePCB(false))return;if(await act({action:'library-open',id:i.id})){$('pcb').dataset.dirty='false';editorPage();fit();render();tab(false)}};
 $('library-detail').scrollTop=0;
 const siblings=libraryData.items.filter(v=>v.id!==i.id&&v.device===i.device&&v.footprint===i.footprint&&((!i.pcb&&v.pcb)||(i.model3d_status!=='generated'&&v.model3d_status==='generated')));
 if(siblings.length){const notice=document.createElement('div');notice.className='history-notice';notice.textContent='当前是较早或不完整版本。已有包含更多文件的版本：';const best=siblings.sort((a,b)=>(Number(b.pcb)+Number(b.model3d_status==='generated'))-(Number(a.pcb)+Number(a.model3d_status==='generated')))[0];const button=document.createElement('button');button.textContent='查看 '+best.device+' · '+(best.pcb?'PCB ':'')+(best.model3d_status==='generated'?'3D ':'')+'版本 '+best.id.slice(0,6);button.onclick=()=>selectLibrary(best.id);notice.appendChild(button);$('library-detail').querySelector('.catalog-tabs').before(notice)}
 renderLibraryPreview();
}
function pathSeparator(path){return path.includes('\\')?'\\':'/'}
async function copyLibraryText(value){try{await navigator.clipboard.writeText(value);toast('路径已复制')}catch(e){dialog(`<h2>复制库路径</h2><p>请选中下方路径后按 Ctrl+C。</p><textarea readonly style="width:100%;height:100px">${esc(value)}</textarea><div class="actions"><button onclick="closeDialog()">关闭</button></div>`);$('dialog').querySelector('textarea').select()}}
function renderLibraryPreview(){
 const i=libraryDetail,t=$('library-preview');if(!i||!t||i.id!==(i.history?historySelected:librarySelected))return;t._disposeModel?.();
 t.onpointerdown=t.onpointermove=t.onpointerup=t.onpointercancel=t.onwheel=null;
 $('library-part-box').innerHTML=libraryPreview==='symbol'&&i.sections.length>1?`<select class="catalog-classify" id="library-part">${i.sections.map(s=>`<option ${libraryPart===s.part?'selected':''}>${esc(s.part)}</option>`).join('')}</select>`:'';
 if($('library-part'))$('library-part').onchange=e=>{libraryPart=e.target.value;renderLibraryPreview()};
 if(libraryPreview==='3d'){if(i.model3d_status==='generated'){libraryModelPreview(t,i)}else{t.innerHTML=`<div class="catalog-empty"><strong>3D 模型待生成</strong>根据已保存的机械尺寸生成简化 STEP。<br><button onclick="model3dDialog(libraryDetail.id)" ${i.pcb_spec?'':'disabled'}>生成 3D 模型</button><br>缺失高度需确认；不包含镜头与盖板细节。</div>`}return}
 if(libraryPreview==='pcb'&&!i.pcb){t.innerHTML='<div class="catalog-empty"><strong>此版本仅有原理符号</strong>载入编辑、补齐 PCB 参数后联合生成即可。</div>';return}
 let box,markup='';
 if(libraryPreview==='symbol'){
  const s=i.sections.find(s=>s.part===libraryPart)||i.sections[0];if(!s){t.innerHTML='<div class="catalog-empty">这个历史版本没有可用的原理符号布局参数。</div>';return}box=[-70,-70,s.width+140,s.height+140];
  const graphic=i.symbol_graphics;
  markup=graphic?.frame_visible===false?'':`<rect width="${s.width}" height="${s.height}" fill="white" stroke="#98a8c5"/>`;
  if(graphic?.segments)markup+=graphic.segments.map(([x,y,a,b])=>`<line x1="${x}" y1="${y}" x2="${a}" y2="${b}" stroke="#344862" stroke-width="1.5"/>`).join('');
  if(graphic?.texts)markup+=graphic.texts.map(t=>`<text data-package-size="true" x="${t.x}" y="${t.y}" dominant-baseline="central" text-anchor="middle" font-family="Arial,sans-serif" font-size="${t.height}" fill="#344862">${esc(t.text)}</text>`).join('');
  for(let [id,name,type,x,y,hx,hy] of s.pins){const vertical=x===hx,tx=x===0?x+7:x===s.width?x-7:x,ty=y===0?y+8:y===s.height?y-8:y+2,anchor=x===s.width||y===0?'end':'start';markup+=`<g><line x1="${x}" y1="${y}" x2="${hx}" y2="${hy}" stroke="#6479d8"/>${graphic?.pin_names_visible===false?'':`<text data-pin-name="true" x="${tx}" y="${ty}" ${vertical?`transform="rotate(-90 ${tx} ${ty})"`:''} text-anchor="${anchor}" font-size="7" fill="#52637c">${esc(name)}</text>`}<text x="${vertical?x-3:(x+hx)/2}" y="${vertical?(y+hy)/2:y-4}" font-size="5" fill="#8a97ad">${esc(id)}</text></g>`}
  markup+=`<text x="${graphic?0:s.width/2}" y="${graphic?-40:s.height/2}" text-anchor="middle" font-size="12" fill="#52637c">${esc(i.device)}</text>`;
 }else{
  if(!i.pcb_spec||!i.presentation){t.innerHTML='<div class="catalog-empty">封装文件仍可检索下载，但缺少可用的预览参数。原生封装请用 Allegro 打开复核。</div>';return}
  const s=i.pcb_spec,[w,h]=s.body;box=[-w/2-4,-h/2-2,w+8,h+4];markup=`<rect x="${-w/2}" y="${-h/2}" width="${w}" height="${h}" fill="white" stroke="#98a8c5" stroke-width=".035"/>`;
  if(i.presentation.kind==='polygon_smd'){t.innerHTML=i.presentation.svg;bindPolygonLibrary(t);return}
  markup+=i.pads.map(([id,x,y])=>`<g data-library-pad="${esc(id)}"><circle cx="${x}" cy="${-y}" r="${s.pad_dia/2}" fill="#6687c8"/><text x="${x}" y="${-y}" dominant-baseline="central" text-anchor="middle" font-size="${i.presentation.pin.height}" fill="white">${esc(id)}</text></g>`).join('');
  for(let mark of i.presentation.annotations)markup+=`<path d="${mark.segments.map(([[x,y],[a,b]])=>`M ${x} ${-y} L ${a} ${-b}`).join(' ')}" stroke="${mark.color}" stroke-width=".015" fill="none"/><text x="${mark.label[0]}" y="${-mark.label[1]}" text-anchor="${mark.justify==='right'?'end':'start'}" font-size=".16" fill="${mark.color}">${esc(mark.text)}</text>`;
 }
 t.innerHTML=`<svg xmlns="http://www.w3.org/2000/svg" viewBox="${box.join(' ')}">${markup}</svg>`;
 const svg=t.querySelector('svg');let pan=null;const apply=()=>svg.setAttribute('viewBox',box.join(' '));
 t.oncontextmenu=e=>e.preventDefault();t.onwheel=e=>{e.preventDefault();let k=e.deltaY<0?.86:1/.86;if(box[2]*k<.03||box[2]*k>100000)return;box=[box[0]+box[2]*(1-k)/2,box[1]+box[3]*(1-k)/2,box[2]*k,box[3]*k];apply()};
 t.onpointerdown=e=>{if(![1,2].includes(e.button))return;pan={x:e.clientX,y:e.clientY,box:[...box]};t.setPointerCapture(e.pointerId)};
 t.onpointermove=e=>{if(!pan)return;const a=new DOMPoint(pan.x,pan.y).matrixTransform(svg.getScreenCTM().inverse()),b=new DOMPoint(e.clientX,e.clientY).matrixTransform(svg.getScreenCTM().inverse());box=[pan.box[0]+a.x-b.x,pan.box[1]+a.y-b.y,box[2],box[3]];apply()};t.onpointerup=t.onpointercancel=()=>pan=null;
}
async function addCurrentLibrary(){if(await act({action:'library-add',category:$('library-build-category').value})){librarySelected=state.project.generated.library_item;await loadLibrary();toast('已收录当前生成版本')}}
async function scanLibrary(){if(state.job.busy){toast('请等待当前生成任务完成');return}if(await act({action:'library-scan'})){await loadLibrary();toast(`历史整理完成：新收录 ${libraryData.scan.added} 个版本；${libraryData.scan.skipped} 条旧版或不完整记录未收录`)}}
async function downloadLibrary(id,source=false){await downloadCadence('/api/library/download?id='+encodeURIComponent(id)+'&source='+(source?'1':'0'),(libraryDetail?.device||'device')+'-cadence-library.zip')}
async function downloadCadence(url,name){try{const r=await fetch(url,{headers:{'X-Workspace-Token':TOKEN}});if(!r.ok){let e=await r.json();throw Error(e.error||'下载未完成')}const a=document.createElement('a');a.href=URL.createObjectURL(await r.blob());a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000)}catch(e){toast(e.message)}}
function downloadDesignDialog(){dialog(`<h2>下载 Cadence 库</h2><p>设计用文件包含已生成的 OLB、PSM、PAD 和 STEP。未生成的项目不放入下载包。</p><label><input id="download-dra" type="checkbox"> 加入可编辑 DRA 源封装</label><div class="actions">${state.project.generated?.archive?'<button id="download-full">完整工程（含诊断）</button>':''}<button onclick="closeDialog()">取消</button><button class="primary" id="download-design">下载设计用库</button></div>`);$('download-design').onclick=()=>{downloadCadence('/api/download?source='+($('download-dra').checked?'1':'0'),(state.project.device||'device')+'-cadence-library.zip');closeDialog()};if($('download-full'))$('download-full').onclick=()=>{downloadCadence('/api/download?full=1',(state.project.device||'device')+'-full-project.zip');closeDialog()}}
window.addEventListener('hashchange',()=>{if(!state)return;const hash=location.hash;if(hash==='#history'){if(document.body.dataset.catalog!=='history'||!document.body.classList.contains('library-mode'))historyPage()}else if(hash==='#library'){if(document.body.dataset.catalog!=='library'||!document.body.classList.contains('library-mode'))libraryPage()}else if(document.body.classList.contains('library-mode'))editorPage(hash);else if(hash==='#pcb')pcbTab();else tab(false)});

function bindPolygonLibrary(target){
 const svg=target.querySelector('svg');let box=svg.getAttribute('viewBox').split(/\s+/).map(Number),moving=null;
 const apply=()=>svg.setAttribute('viewBox',box.join(' '));
 target.oncontextmenu=e=>e.preventDefault();target.onwheel=e=>{e.preventDefault();let k=e.deltaY<0?.86:1/.86;box=[box[0]+box[2]*(1-k)/2,box[1]+box[3]*(1-k)/2,box[2]*k,box[3]*k];apply()};
 target.onpointerdown=e=>{if(![1,2].includes(e.button))return;moving={x:e.clientX,y:e.clientY,box:[...box]};target.setPointerCapture(e.pointerId)};
 target.onpointermove=e=>{if(!moving)return;const a=new DOMPoint(moving.x,moving.y).matrixTransform(svg.getScreenCTM().inverse()),b=new DOMPoint(e.clientX,e.clientY).matrixTransform(svg.getScreenCTM().inverse());box=[moving.box[0]+a.x-b.x,moving.box[1]+a.y-b.y,...moving.box.slice(2)];apply()};
 target.onpointerup=target.onpointercancel=()=>moving=null;
}
