/* Read-only discovery; historical files never acquire verified-library status. */
let historyData=null,historyTerm='',historyCategory='',historyKind='',historySource='',historySelected=null,historyRequest=0,historyVersions='preferred';
function historyVersionKeys(items){
 const byFootprint=new Map();
 const keys=new Map();
 for(const item of items){
  if(item.package_only)continue;
  const footprint=normalizeIdentity(item.footprint);
  const key=libraryVersionKey(item);
  if(!byFootprint.has(footprint))byFootprint.set(footprint,new Map());
  byFootprint.get(footprint).set(key,item);
  keys.set(item.id,key);
 }
 for(const item of items){
  if(!item.package_only)continue;
  const footprint=normalizeIdentity(item.footprint);
  const owners=byFootprint.get(footprint);
  // A package-only output has no MPN. Fold it only if the footprint embeds
  // the MPN and the unfiltered index identifies exactly one owner.
  const owner=owners?.size===1?owners.values().next().value:null;
  const device=normalizeIdentity(owner?.device);
  const sameDevice=device&&(footprint===device||footprint.startsWith(device+'_')||footprint.startsWith(device+'-'));
  const samePins=!item.pins||item.pins===owner?.pins;
  keys.set(item.id,sameDevice&&samePins?libraryVersionKey(owner):item.id);
 }
 return keys;
}
const verifiedLibraryPage=libraryPage;
libraryPage=async function(matchedId){document.body.dataset.catalog='library';await verifiedLibraryPage(matchedId);document.querySelector('.catalog-bar .spacer')?.insertAdjacentHTML('afterend','<button onclick="historyPage()">历史封装检索</button>')};
async function historyPage(refresh=false){++libraryFetch;++libraryListFetch;
 document.body.dataset.catalog='history';document.body.classList.add('library-mode');location.hash='history';$('nav-library').classList.add('active');$('nav-editor').classList.remove('active');
 $('catalog').innerHTML=`<div class="catalog-bar"><h1>历史封装检索</h1><p>查找以前生成的器件 · 保留原文件 · 不自动入库</p><span class="spacer"></span><button onclick="libraryPage()">已入库器件</button><button onclick="historyPage(true)">刷新历史索引</button><button onclick="editorPage()">返回编辑</button></div><div class="catalog-toolbar"><span>检索范围：当前工作区、旧 EXE 输出、历史验证样例</span><span class="catalog-muted">G盘公司原库不在自动扫描范围内。</span></div><div class="catalog-grid"><aside class="catalog-categories" id="history-categories"></aside><section class="catalog-items"><input class="catalog-search" id="history-search" placeholder="型号 / 封装 / 分类 / PIN数，多词检索" value="${esc(historyTerm)}"><div class="history-filters"><select id="history-versions" aria-label="显示版本"><option value="preferred">优先完整版本（去重）</option><option value="all">全部历史版本</option></select><select id="history-kind" aria-label="文件类型"><option value="">全部文件</option><option value="symbol">有原理符号</option><option value="pcb">有PCB封装</option><option value="3d">有3D文件</option></select><select id="history-source" aria-label="记录来源"><option value="">全部来源</option></select><button id="history-clear" class="quiet">清空筛选</button></div><div class="catalog-muted" id="history-count">正在检索历史文件…</div><div id="history-list"></div></section><section class="catalog-detail" id="library-detail"><div class="catalog-empty">选择历史器件，查看预览及原文件路径。</div></section></div>`;
 const request=++historyRequest;
 try{
  const data=await api('/api/library/history'+(refresh?'?refresh=1':''));if(request!==historyRequest||!$('history-list'))return;
  historyData={...data,versionKeys:historyVersionKeys(data.items)};
  $('history-source').innerHTML='<option value="">全部来源</option>'+[...new Set(historyData.items.map(i=>i.source))].map(s=>`<option>${esc(s)}</option>`).join('');
  $('history-versions').value=historyVersions;$('history-kind').value=historyKind;$('history-source').value=historySource;
  $('history-search').oninput=e=>{historyTerm=e.target.value;renderHistoryList()};
  $('history-search').onkeydown=e=>{if(e.key==='Enter')$('history-list').querySelector('[data-history-id]')?.click();if(e.key==='Escape'){historyTerm='';e.target.value='';renderHistoryList()}};
  $('history-versions').onchange=e=>{historyVersions=e.target.value;renderHistoryList()};
  $('history-clear').onclick=()=>{historyTerm=historyCategory=historyKind=historySource='';$('history-search').value='';$('history-kind').value='';$('history-source').value='';renderHistoryList();$('history-search').focus()};
  $('history-kind').onchange=e=>{historyKind=e.target.value;renderHistoryList()};$('history-source').onchange=e=>{historySource=e.target.value;renderHistoryList()};
  renderHistoryList();if(historySelected&&historyData.items.some(i=>i.id===historySelected))await selectHistory(historySelected);
 }catch(e){if($('history-list'))$('history-list').textContent=e.message}
}
function renderHistoryList(){
 if(!historyData||!$('history-list'))return;
 const terms=historyTerm.trim().toLowerCase().split(/\s+/).filter(Boolean);
 const keyFor=item=>historyData.versionKeys.get(item.id);
 const matches=historyData.items.filter(i=>{
  const text=`${i.device} ${i.footprint} ${i.category_label} ${i.pins} PIN ${i.source} ${i.source_path}`.toLowerCase();
  const hasFile=!historyKind||(historyKind==='3d'?i.model3d_status!=='pending':historyKind==='symbol'?i.symbol:i.pcb);
  return (!historySource||i.source===historySource)&&hasFile&&terms.every(t=>text.includes(t));
 });
 const preferred=historyVersions==='all'?matches:preferredLibraryItems(matches,keyFor);
 const items=preferred.filter(i=>!historyCategory||i.category===historyCategory);
 const matchedKeys=new Set(items.map(keyFor));
 const folded=historyVersions==='all'?0:matches.filter(i=>matchedKeys.has(keyFor(i))).length-items.length;
 const categories=historyData.categories.filter(c=>preferred.some(i=>i.category===c.id)||c.id===historyCategory);
 $('history-categories').innerHTML=[{id:'',label:'全部分类'},...categories].map(c=>`<button data-category="${c.id}" class="${historyCategory===c.id?'selected':''}">${esc(c.label)}<small>${preferred.filter(i=>!c.id||i.category===c.id).length}</small></button>`).join('');
 $('history-categories').querySelectorAll('button').forEach(b=>b.onclick=()=>{historyCategory=b.dataset.category;renderHistoryList()});
 $('history-count').textContent=historyVersions==='all'?`找到 ${items.length} 个版本 · 共 ${historyData.items.length} 条记录`:`显示 ${items.length} 个器件 · 折叠 ${folded} 个旧版或不完整版本`;
 if(!historySelected)$('library-detail').innerHTML='<div class="catalog-empty">'+(items.length?'点击器件查看预览，或按 Enter 打开第一项。':'没有匹配结果，试试清空筛选。')+'</div>';
 const visible=items.some(i=>i.id===historySelected);if(!visible&&historySelected){++libraryFetch;historySelected=null;libraryDetail=null;$('library-preview')?._disposeModel?.();$('library-detail').innerHTML='<div class="catalog-empty">'+(items.length?'点击器件查看预览，或按 Enter 打开第一项。':'没有匹配结果，试试清空筛选。')+'</div>'}
 $('history-list').innerHTML=items.map(i=>`<article class="catalog-card ${historySelected===i.id?'selected':''}" data-history-id="${i.id}"><h3>${esc(i.device)}</h3><p>${esc(i.footprint)} · ${i.pins||'—'} PIN</p><div class="catalog-tags">${i.datasheets?.some(d=>d.available)?'<span class="catalog-tag">规格书 ✓</span>':'<span class="catalog-tag pending">待补规格书</span>'}${i.symbol?'<span class="catalog-tag">OLB 文件</span>':''}${i.pcb?'<span class="catalog-tag">PCB 文件</span>':''}${i.model3d_status!=='pending'?'<span class="catalog-tag">3D 文件</span>':''}<span class="catalog-tag pending">历史待复核</span></div><div class="catalog-muted">${esc(i.category_label)} · ${esc(i.source)} · ${new Date(i.created).toLocaleDateString()} · ${i.id.slice(0,6)}</div></article>`).join('')||'<div class="catalog-empty">没有匹配的历史封装，请更换关键词或筛选条件。</div>';
 $('history-list').querySelectorAll('[data-history-id]').forEach(b=>b.onclick=()=>selectHistory(b.dataset.historyId));
}
async function selectHistory(id){
 const request=++libraryFetch;historySelected=id;libraryDetail=null;$('library-preview')?._disposeModel?.();renderHistoryList();$('library-detail').innerHTML='<div class="catalog-empty">正在加载所选历史版本…</div>';
 try{const i=await api('/api/library/history/item?id='+encodeURIComponent(id));if(request!==libraryFetch||!$('history-list'))return;libraryDetail=i;libraryPart=i.sections[0]?.part||'A';if(!i.sections.length&&libraryPreview==='symbol')libraryPreview=i.pcb?'pcb':i.model3d_status==='generated'?'3d':'symbol';renderHistoryDetail()}catch(e){if(request!==libraryFetch||!$('history-list'))return;libraryDetail=null;$('library-detail').textContent='所选历史版本加载失败：'+e.message;toast(e.message)}
}
function renderHistoryDetail(){
 const i=libraryDetail;if(!i?.history)return;$('library-preview')?._disposeModel?.();
 const flags=assetFlags(i);
 const pathRow=(k,label)=>`<div class="catalog-path"><label>${label}</label><code>${esc(i.paths[k]||'没有此文件')}</code><button data-history-copy="${k}" ${i.paths[k]?'':'disabled'}>复制路径</button></div>`;
 $('library-detail').innerHTML=`<h2>${esc(i.device)}</h2><div class="catalog-muted">${esc(i.category_label)} · ${esc(i.footprint)}</div><div class="catalog-delivery"><div id="asset-status" class="catalog-file-summary">正在核对本版本文件…</div><div class="catalog-actions"><button class="primary" id="history-download">${zipLabel(flags,false)}</button><button id="history-copy-root">复制原文件夹路径</button></div><label class="catalog-dra"><input type="checkbox" id="history-dra">包含可编辑DRA</label></div><p class="history-notice">历史文件 · 待复核。预览来自保存的布局参数或3D网格，不代表本次已重新验收。</p><div class="catalog-tabs">${[['symbol','原理符号'],['pcb','PCB封装'],['3d','3D模型']].map(([k,n])=>`<button data-history-view="${k}" class="${libraryPreview===k?'selected':''}">${n}</button>`).join('')}<button onclick="renderLibraryPreview()">适应</button></div><div id="library-part-box"></div><div class="catalog-preview" id="library-preview"></div><div class="catalog-muted">2D滚轮缩放 / 右键平移 · 3D拖动旋转 / 滚轮缩放</div><p class="catalog-muted">${esc(i.source)} · ${new Date(i.created).toLocaleString()}</p><details class="library-paths"><summary>库路径与原文件位置</summary><div class="catalog-actions"><button id="history-copy-pcb" ${i.paths.psmpath&&i.paths.padpath?'':'disabled'}>复制 PCB 两项路径</button></div><code class="catalog-file">${esc(i.source_path)}</code>${pathRow('capture','Capture 原理图库')}${pathRow('psmpath','Allegro · psmpath')}${pathRow('padpath','Allegro · padpath')}${pathRow('model3d','3D 模型目录')}</details><details><summary>查看历史文件清单</summary>${i.files.map(f=>`<div class="catalog-file">${esc(f.path)}</div>`).join('')}</details>`;
 $('library-detail').querySelectorAll('[data-history-view]').forEach(b=>b.onclick=()=>{libraryPreview=b.dataset.historyView;renderHistoryDetail()});
 const expand=document.createElement('button');expand.textContent='放大预览';expand.onclick=toggleLibraryPreviewSize;$('library-detail').querySelector('.catalog-tabs').appendChild(expand);
 $('library-detail').querySelectorAll('[data-history-copy]').forEach(b=>b.onclick=()=>copyLibraryText(i.paths[b.dataset.historyCopy]));
 const collect=document.createElement('button');collect.textContent='收录到器件库';collect.disabled=!i.symbol;collect.onclick=async()=>{collect.disabled=true;try{if(await act({action:'library-import-history',id:i.id})){librarySelected=state.imported_library_item;await libraryPage();toast('已复制到持久器件库，原验证范围保留')}}finally{collect.disabled=false}};$('history-download').after(collect);
 $('history-copy-pcb').onclick=()=>copyLibraryText(`psmpath: ${i.paths.psmpath}\npadpath: ${i.paths.padpath}`);
 $('history-copy-root').onclick=()=>copyLibraryText(i.source_path);
 $('history-download').onclick=()=>downloadCadence('/api/library/history/download?id='+encodeURIComponent(i.id)+'&source='+($('history-dra').checked?'1':'0'),i.device+'-history-review.zip');
 $('history-dra').onchange=()=>{$('history-download').textContent=zipLabel(flags,$('history-dra').checked)};
 fillAssetStatus(i,true);
 if(libraryPreview==='3d'&&i.model3d_status!=='generated'){$('library-preview').innerHTML='<div class="catalog-empty">没有已保存的3D预览网格；已有STEP文件可下载后用3D软件打开。</div>';return}
 renderLibraryPreview();
}
function toggleLibraryPreviewSize(){
 const box=$('library-preview');if(!box)return;
 const expanded=box.classList.toggle('expanded-preview');
 let close=box.querySelector('.preview-close');
 if(expanded&&!close){close=document.createElement('button');close.className='preview-close';close.textContent='收起 · Esc';close.onclick=toggleLibraryPreviewSize;box.appendChild(close)}else close?.remove();
}
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&$('library-preview')?.classList.contains('expanded-preview'))toggleLibraryPreviewSize()});
