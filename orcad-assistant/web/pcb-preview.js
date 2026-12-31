/* Physical millimetre dimensions come from the same settings as the native export. */
const pcbLayers = {pins:true, refs:true, centers:true, bound:true};
let pcbPan = {x:0,y:0};

function drawPCB() {
  const target=$('pcb-preview'), s=state?.project.pcb?.spec, pads=state?.pcb_preview, style=state?.pcb_presentation;
  if(s?.kind==='polygon_smd'||s?.kind==='pth_connector'){drawPolygonPCB();return;}
  if(!target)return;
  if($('pcb').style.display==='block')$('zoom').textContent=Math.round(pcbZoom*100)+'%';
  if(!s||!pads?.length||!style){target.innerHTML='<div class="pcb-placeholder">补齐尺寸后，自动显示 PCB 焊盘布局</div>';return;}
  const [w,h]=s.body, hx=w/2, hy=h/2, pin=style.pin, center=style.center;
  const vw=(w+9)/pcbZoom, vh=(h+3.4)/pcbZoom, cx=pcbPan.x, cy=pcbPan.y;
  const bound=pcbLayers.bound?`<rect data-feature="place-bound" x="${-style.place_bound.width/2}" y="${-style.place_bound.height/2}" width="${style.place_bound.width}" height="${style.place_bound.height}" fill="#7a8cf40b" stroke="#7888c8" stroke-width=".018" stroke-dasharray=".09 .06"/><text data-feature="height" x="${-hx}" y="${hy+.47}" font-size=".17" fill="#6b77a7">PLACE BOUND · Z max ${s.height_max==null?'待填写':esc(s.height_max)+' mm'}</text>`:'';
  const padMarkup=pads.map(([id,x,y])=>`<g data-pad="${esc(id)}"><circle cx="${x}" cy="${-y}" r="${(s.pad_dia+2*s.mask_margin)/2}" fill="none" stroke="#6ca88e" stroke-width=".012"/><circle cx="${x}" cy="${-y}" r="${s.pad_dia/2}" fill="${id==='A1'?'#d88e44':'#6687c8'}"/>${pcbLayers.pins?`<text data-feature="pin-number" x="${x}" y="${-y}" text-anchor="middle" dominant-baseline="central" font-family="Consolas,monospace" font-size="${pin.height}" textLength="${id.length*pin.width+(id.length-1)*pin.char_space}" lengthAdjust="spacingAndGlyphs" fill="white">${esc(id)}</text>`:''}</g>`).join('');
  const refMarkup=pcbLayers.refs?[-hy-.82,hy+1.02].map((y,i)=>`<path data-feature="refdes" data-stroke-mm="${style.ref.stroke}" aria-label="#REFDES" transform="translate(0 ${y})" d="${style.ref.svg_path}" fill="none" stroke="${i?'#b579a2':'#a28bba'}" stroke-width="${style.ref.stroke}" stroke-linecap="round" stroke-linejoin="round"/>`).join(''):'';
  let centers='';
  if(pcbLayers.centers){
    centers=style.annotations.map(mark=>{
      const [x,y]=mark.point,[lx,ly]=mark.label,r=mark.name==='BODY'?center.body_radius:center.radius;
      return `<g data-feature="center" data-center="${mark.name}" data-linewidth-mm="0"><path d="M ${x-r} ${-y} H ${x+r} M ${x} ${-y-r} V ${-y+r}" fill="none" stroke="${mark.color}" stroke-width="1" vector-effect="non-scaling-stroke"/><path data-feature="center-leader" d="${mark.segments.map(([[x0,y0],[x1,y1]])=>`M ${x0} ${-y0} L ${x1} ${-y1}`).join(' ')}" fill="none" stroke="${mark.color}" stroke-width="1" vector-effect="non-scaling-stroke"/><text x="${lx}" y="${-ly}" text-anchor="${mark.justify==='right'?'end':'start'}" font-size="${center.text_height}" font-family="Consolas,monospace" fill="${mark.color}">${esc(mark.text)}</text></g>`;
    }).join('');
  }
  target.innerHTML=`<svg id="pcb-svg" xmlns="http://www.w3.org/2000/svg" viewBox="${cx-vw/2} ${cy-vh/2} ${vw} ${vh}" aria-label="PCB 封装顶视图，含脚号、REF、中心和高度边界">${bound}<rect x="${-hx}" y="${-hy}" width="${w}" height="${h}" fill="white" fill-opacity=".75" stroke="#8393ab" stroke-width=".05"/>${padMarkup}<path d="M ${-hx+.4} ${-hy} L ${-hx} ${-hy+.4}" stroke="#d88e44" stroke-width=".045"/>${centers}${refMarkup}</svg>`;
}

function bindPCBPreview(){
  const target=$('pcb-preview');
  target.oncontextmenu=e=>e.preventDefault();
  target.onwheel=e=>{e.preventDefault();pcbZoom=Math.max(.5,Math.min(12,pcbZoom*(e.deltaY<0?1.15:1/1.15)));drawPCB();};
  let moving=null;
  target.onpointerdown=e=>{if(e.button!==2&&e.button!==1)return;e.preventDefault();moving={x:e.clientX,y:e.clientY,pan:{...pcbPan}};target.setPointerCapture(e.pointerId);};
  target.onpointermove=e=>{if(!moving)return;const svg=$('pcb-svg'),matrix=svg.getScreenCTM().inverse();const a=new DOMPoint(moving.x,moving.y).matrixTransform(matrix),b=new DOMPoint(e.clientX,e.clientY).matrixTransform(matrix);pcbPan={x:moving.pan.x+a.x-b.x,y:moving.pan.y+a.y-b.y};drawPCB();};
  target.onpointerup=target.onpointercancel=()=>{moving=null;};
}

function renderProgress(){
  const job=state.job, container=$('task-progress'),bar=$('task-progress-bar');
  container.classList.toggle('running',!!job.busy);
  container.classList.toggle('failed',!!job.error);
  bar.style.width=job.busy?'35%':`${job.progress||0}%`;
  container.setAttribute('aria-valuetext',job.error?'操作未完成':job.message);
  if(job.busy)container.removeAttribute('aria-valuenow');else container.setAttribute('aria-valuenow',job.error?'0':String(job.progress||0));
  $('task-progress-label').textContent=job.error?(job.failure?.title||'操作未完成，请查看错误信息'):job.message;
  $('task-progress-value').textContent=job.busy?'进行中':job.error?'未完成':job.progress===100?'100%':state.project.pins.length?'待生成':'就绪';
}

function pcbEvidenceMarkup(evidence){
 if(!evidence?.length)return '';
 const labels={
  'pad.copper':'铜焊盘长宽','pad.paste':'锡膏开口长宽','pad.width':'铜焊盘宽','pad.height':'铜焊盘高',
  'pad.center_offset':'焊盘中心距原点','body_max':'最大本体长宽','terminal.thickness':'端子厚度',
  'body.corner_radius':'本体圆角','mask.expansion_per_side':'阻焊每边外扩','paste.inset_per_side':'锡膏每边内缩',
  'silkscreen.line_width':'丝印线宽','silkscreen.minimum_clearance':'丝印最小净距'
 };
 return [
  ['datasheet','规格书明确值'],['derived','公式推导值'],['preset','工艺或外观预设']
 ].map(([kind,title])=>{
  const rows=evidence.filter(entry=>entry.kind===kind);
  if(!rows.length)return '';
  const list=rows.map(entry=>{
   const field=labels[entry.field]||String(entry.field??'').replace(/^land\./,'焊盘图 ').replace(/^mechanical\./,'机械图 ');
   const value=Array.isArray(entry.value)?entry.value.join(' × '):entry.value;
   const tolerance=Array.isArray(entry.tolerance)?entry.tolerance.join(' / '):entry.tolerance==='max'?'最大值':'';
   const reference=entry.page?'PDF 第 '+entry.page+' 页':'';
   return `<li><strong>${esc(field)}</strong> ${esc(value)} ${esc(entry.unit)}
    ${[tolerance,entry.expression,reference].filter(Boolean).map(value=>' · '+esc(value)).join('')}</li>`;
  }).join('');
  return `<div class="pcb-evidence-group"><strong>${title}</strong><ul>${list}</ul></div>`;
 }).join('');
}

function renderThroughHolePCB(){
 const pcb=state.project.pcb,s=pcb.spec;
 $('pcb').innerHTML=`<div class="pcb-grid"><div><p class="pcb-note">通孔封装 · ${esc(s.name)} · 顶视 / mm</p><div class="pcb-metrics"><div><small>铜盘 / 孔径</small>${s.pad} / ${s.drill} mm</div><div><small>脚数 / 最大高度</small>${s.positions.length} / ${s.height_max} mm</div></div><p>重新生成时，方形 1 脚使用 R1 mil 圆角。</p><label class="pcb-check"><input id="pth-confirm" type="checkbox" ${pcb.confirmed?'checked':''}> 已核对脚序、孔径及焊盘尺寸</label><div class="actions"><button class="primary" id="pth-save">确认并保存</button></div></div><div><div id="pcb-preview" class="pcb-preview"></div></div></div>`;
 $('pth-save').onclick=async()=>{if(!$('pth-confirm').checked){toast('请先核对并勾选确认');return}await act({action:'pcb',spec:{...s,orientation_confirmed:true,process_accepted:true},confirmed:true})};
 drawPolygonPCB();bindPCBPreview();
}

function pcbReviewStatus(pcb){
 if(pcb.review_method==='automatic')return '已自动核对规格书版本、脚号及尺寸。工艺预设见下方尺寸说明。';
 if(pcb.confirmed)return '此版本已确认，可联合生成。';
 return '请核对方向、尺寸和工艺值，再确认此版参数。';
}

function renderPolygonPCB(){
 const pcb=state.project.pcb,s=pcb.spec;
 if(s.family==='connector'){renderConnectorPCB();return}
 const label=s.package_label || (s.family==='standard_smd'?'贴片封装':'异形焊盘封装');
 const smdPins=s.pads.filter(pad=>pad.mask_type==='SMD').map(pad=>pad.id);
 const maskNote=smdPins.length ? 'SMD 焊盘：'+smdPins.join('、')+'。' : '阻焊开口按各焊盘的已保存轮廓显示。';
 $('pcb').innerHTML=`<p class="pcb-note">${esc(label)} · ${esc(s.name)} · 顶视 / mm · 铜、阻焊和锡膏独立轮廓</p><div class="pcb-grid"><div><div class="pcb-metrics"><div><small>本体尺寸</small>${s.body.join(' × ')} mm</div><div><small>引脚 / 最大高度</small>${s.pads.length} / ${s.height_max} mm</div></div><p>${esc(maskNote)}蓝=铜，绿=阻焊，橙=锡膏；切换图层核对不同轮廓。</p><p class="pcb-note">${esc(pcbReviewStatus(pcb))}</p><div class="actions"><button class="primary" id="polygon-save">确认此版参数</button></div><details><summary>规格书来源与采用边界</summary>${pcbEvidenceMarkup(s.evidence)}<div class="source">${(pcb.sources||[]).map(x=>`${x.page ? 'p'+esc(x.page)+' · ' : ''}${esc(x.field)}: ${esc(x.text)}`).join('<br>')}</div></details></div><div><div class="pcb-layers">${Object.entries({copper:'铜',mask:'阻焊开口',paste:'锡膏'}).map(([k,v])=>`<label><input type="checkbox" checked onchange="polygonLayers.${k}=this.checked;drawPolygonPCB()">${v}</label>`).join('')}</div><div id="pcb-preview" class="pcb-preview"></div><p class="pcb-note">滚轮缩放 / 右键平移 · 异形焊盘依赖 SSM 轮廓文件，下载时须同时保留 PAD / PSM / SSM。</p>${(pcb.notes||[]).map(n=>`<p class="pcb-note">${esc(n)}</p>`).join('')}</div></div>`;
 $('polygon-save').onclick=async()=>{await act({action:'pcb',spec:s,confirmed:true})};
 drawPolygonPCB();bindPCBPreview();
}
const polygonLayers={copper:true,mask:true,paste:true};
function drawPolygonPCB(){
 const target=$('pcb-preview'),style=state?.pcb_presentation;if(!target||style?.kind!=='polygon_smd')return;
 target.innerHTML=style.svg;let svg=target.querySelector('svg');svg.id='pcb-svg';
 const base=svg.getAttribute('viewBox').split(/\s+/).map(Number),cw=base[2]/pcbZoom,ch=base[3]/pcbZoom;svg.setAttribute('viewBox',`${base[0]+base[2]/2-cw/2+pcbPan.x} ${base[1]+base[3]/2-ch/2+pcbPan.y} ${cw} ${ch}`);
 for(const [layer,visible] of Object.entries(polygonLayers))svg.querySelectorAll(`[data-layer="${layer}"]`).forEach(n=>n.style.display=visible?'':'none');
 $('zoom').textContent=Math.round(pcbZoom*100)+'%';
}

function renderConnectorPCB(){
 const pcb=state.project.pcb,s=pcb.spec;
 $('pcb').innerHTML=`<p class="pcb-note">${esc(s.label)} · 单排12个电气接点＋2个机械固定焊盘 · mm</p><div class="pcb-grid"><div><div class="pcb-metrics"><div><small>信号焊盘 / 间距</small>0.8 × 1.6 / 1.25 mm</div><div><small>固定焊盘 / 总高上限</small>2.1 × 3.0 / ${s.height_max} mm</div></div><p>原理符号：奇数左、偶数右；PCB按单排布局。MP1/MP2为无编号机械焊盘，不自动接GND。</p><p class="pcb-warning">1脚方向是预览约定，尚未得到厂家图确认；本体相对焊盘的Y定位未标注，当前仅输出真实焊盘，装配轮廓不凭像素推算。Place Bound采用焊盘包络外扩预设。</p><label><input id="connector-direction" type="checkbox" ${s.orientation_confirmed?'checked':''}> 我已核对实物/厂家编号，确认图中左到右1～12。</label><p><label><input id="connector-process" type="checkbox" ${pcb.confirmed?'checked':''}> 接受阻焊扩展、锡膏和当前放置边界用于此版本；目标工程再验收。</label></p><div class="actions"><button id="connector-save" class="primary">确认参数</button></div><details><summary>来源与尺寸推导</summary><div class="source">${pcb.sources.map(x=>`p${x.page} · ${esc(x.field)}：${esc(x.text)}`).join('<br>')}</div></details></div><div><div class="pcb-layers">${Object.entries({copper:'铜',mask:'阻焊',paste:'锡膏'}).map(([k,v])=>`<label><input type="checkbox" ${polygonLayers[k]?'checked':''} onchange="polygonLayers.${k}=this.checked;drawPolygonPCB()">${v}</label>`).join('')}</div><div class="pcb-preview" id="pcb-preview"></div><p>滚轮缩放 · 右键平移 · 机械固定脚与电气引脚分开</p></div></div>`;
 $('connector-save').onclick=async()=>{if(!$('connector-direction').checked||!$('connector-process').checked){toast('请先核对1脚方向并接受工艺/边界，预览不需确认');return}const spec=structuredClone(s);spec.orientation_confirmed=true;spec.process_accepted=true;if(await act({action:'pcb',spec,confirmed:true}))toast('已保存人工确认，可以生成')};
 drawPolygonPCB();bindPCBPreview();
}
