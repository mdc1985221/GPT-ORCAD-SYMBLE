function designBriefDialog(){
 const pending=state.pending_design_brief;
 dialog(`<h2>按需求生成</h2>
 <p>可把规格书、应用指南、替换说明和参考截图一起交给已配置的 AI。先整理需求，再应用符号布局。</p>
 <div class="field"><label for="brief-instructions">生成需求</label><textarea id="brief-instructions" rows="5" maxlength="10000" placeholder="例：以 SC465SL 为基准，兼容 SC450AI 和 SC485SL，按截图排脚。">${esc(pending?.instructions||'')}</textarea></div>
 <div class="field"><label for="brief-files">参考资料，可多选</label><input id="brief-files" type="file" multiple accept=".pdf,.png,.jpg,.jpeg,.webp"></div>
 <p class="pcb-note">OpenAI 和 Anthropic 接收 PDF 与截图；DeepSeek 和自定义文本接口接收本机提取的文字与 OCR。每次最多 8 份，合计 40 MB。</p>
 <div class="actions"><button onclick="closeDialog()">取消</button>${pending?'<button id="brief-existing">查看上次方案</button>':''}
 <button class="primary" id="brief-analyze">${state.pdf_ai.configured?'整理需求':'配置 AI'}</button></div>`);
 if(pending)$('brief-existing').onclick=()=>{closeDialog();designBriefReview()};
 $('brief-analyze').onclick=async()=>{
  if(!state.pdf_ai.configured){closeDialog();pdfAISettings();return}
  const instructions=$('brief-instructions').value.trim(), files=[...$('brief-files').files];
  if(!instructions){toast('请填写生成需求');return}
  if(files.length>8||files.reduce((n,f)=>n+f.size,0)>40*1024*1024){toast('最多 8 份文件，合计不超过 40 MB');return}
  if(!confirm('将本次需求和选中的资料提交到当前配置的 AI 接口？'))return;
  $('brief-analyze').disabled=true;
  try{
   const records=await Promise.all(files.map(file=>new Promise((resolve,reject)=>{
    const reader=new FileReader();
    reader.onload=()=>resolve({name:file.name,content:reader.result.split(',')[1]});
    reader.onerror=reject;
    reader.readAsDataURL(file);
   })));
   if(await act({action:'design-brief-analyze',instructions,files:records,base:state.pdf_ai.base,send_pdf:true})){
    closeDialog();
    if(!state.job.busy&&!state.job.error&&state.pending_design_brief)designBriefReview();
   }
  }catch(e){toast('无法读取所选参考资料')}
  finally{if($('brief-analyze'))$('brief-analyze').disabled=false}
 };
}

function designBriefReview(){
 const pending=state.pending_design_brief;
 if(!pending)return;
 const plan=pending.result,sides={TOP:'上方',LEFT:'左侧',RIGHT:'右侧',BOT:'下方'};
 const lines=(id,label,rows)=>`<div class="field"><label for="${id}">${label}</label><textarea rows="4" id="${id}">${esc(rows.join('\n'))}</textarea></div>`;
 dialog(`<h2>核对生成需求</h2><p>${esc(plan.mode)}${pending.files.length?' · '+esc(pending.files.join('、')):''}</p>
 <div class="field"><label for="brief-summary">生成目标</label><textarea rows="3" id="brief-summary">${esc(plan.summary)}</textarea></div>
 <div class="field"><label for="brief-baseline">基准型号</label><input id="brief-baseline" value="${esc(plan.baseline)}"></div>
 ${pending.candidates.length?`<div class="field"><label for="brief-device">导入已核对器件</label><select id="brief-device"><option value="">请选择</option>${pending.candidates.map(name=>`<option ${name.toUpperCase()===plan.baseline.trim().toUpperCase()?'selected':''}>${esc(name)}</option>`).join('')}</select></div>`:''}
 ${lines('brief-required','生成要求',plan.requirements)}
 ${lines('brief-questions','待核对项',plan.questions)}
 <p>可按实体脚号修订顺序。未指定的脚保留原有方位。PCB 和 STEP 参数仍由规格书导入流程核对。</p>
 ${Object.entries(sides).map(([side,label])=>`<div class="field"><label for="brief-${side}">${label}脚号</label><input id="brief-${side}" value="${esc((plan.layout.find(row=>row.side===side)?.pins||[]).join(', '))}"></div>`).join('')}
 <div class="actions"><button onclick="closeDialog()">稍后</button><button class="primary" id="brief-apply">应用到项目</button></div>`);
 $('brief-apply').onclick=async()=>{
  const rows=id=>$(id).value.split(/\r?\n/).map(s=>s.trim()).filter(Boolean);
  const layout=Object.keys(sides).map(side=>({side,pins:$('brief-'+side).value.toUpperCase().split(/[\s,，]+/).filter(Boolean)})).filter(row=>row.pins.length);
  if(await act({action:'design-brief-apply',id:pending.id,device:$('brief-device')?.value,plan:{summary:$('brief-summary').value,baseline:$('brief-baseline').value,requirements:rows('brief-required'),questions:rows('brief-questions'),layout}})){
   $('pcb').dataset.dirty='false';closeDialog();render();fit();draw();toast('需求和布局已保存，可在生成前继续核对');
  }
 };
}
