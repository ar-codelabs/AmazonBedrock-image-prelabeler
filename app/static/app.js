'use strict';
// Native DOM lookup; no jQuery or HTML-string rendering is used.
const byId = id => document.getElementById(id);
const state = {health:null,models:[],images:[],references:[],job:null,selected:null,busy:false,uploading:false,poll:null,config:null,xmlDirty:false,previewSignature:null,previewing:false,savedSettingsSignature:null,savingSettings:false};
const labels = {QUEUED:'Queued',RUNNING:'Processing',OK:'Predictions ready · Not reviewed',HELD:'Held for review · Not reviewed',PARSE_ERROR:'JSON parse error',VALIDATION_ERROR:'Validation failed',API_ERROR:'API error',UNKNOWN:'Outcome unknown',TRUNCATED:'Response truncated',BLOCKED:'Incomplete response'};
const good = new Set(['OK','HELD']);
function el(tag,text,className){const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(className)n.className=className;return n;}
function notify(message,error=false){byId('notice').hidden=false;byId('notice').textContent=message;byId('notice').classList.toggle('error',error);}
async function api(url,options={}){const r=await fetch(url,options);let data;try{data=await r.json();}catch{throw Error('Unable to read the server response. Check that the server is running.');}if(!r.ok)throw Error(typeof data.detail==='string'?data.detail:'Check the request format.');return data;}
function settingsSignature(){return JSON.stringify({config:state.config,instructions:byId('instructions').value});}
function settingsSaved(){return !!state.config&&!state.xmlDirty&&state.savedSettingsSignature===settingsSignature();}
function controls(){byId('reset').disabled=state.busy||state.uploading;const ready=settingsSaved()&&!state.savingSettings&&!!state.images.length&&!!byId('model').value&&!state.busy&&!state.uploading&&!!state.config&&!state.xmlDirty;const verified=state.previewSignature===requestSignature();byId('run').disabled=!ready||!verified||state.previewing;byId('final-status').textContent=state.previewing?'Preparing the final request preview…':verified?'Preview confirmed. Click Generate Prelabels below.':state.previewSignature?'Inputs have changed. Preview the images and final prompt again.':'Preview the images and final prompt before generating prelabels.';byId('preview-prompt').disabled=state.busy||state.uploading||state.previewing||!state.config||!settingsSaved()||state.savingSettings;document.querySelectorAll('.label-editor input,.label-editor textarea,.label-editor button').forEach(n=>{if(n.id!=='preview-prompt')n.disabled=state.busy||state.savingSettings;});byId('go-analyze').disabled=!settingsSaved()||state.savingSettings;byId('settings-save-status').textContent=state.savingSettings?'Saving settings…':settingsSaved()?'Saved. Continue to Image Analysis 02.':'Save your changes, then continue to Image Analysis 02.';byId('images').disabled=state.busy||state.uploading;byId('model').disabled=state.busy;byId('candidate-mode').disabled=state.busy;byId('reference').disabled=state.busy||state.uploading;byId('clear-reference').disabled=state.busy||state.uploading;document.querySelectorAll('#reference-list input,#reference-list textarea,#reference-list button').forEach(n=>n.disabled=state.busy||state.uploading);byId('demo-sample').disabled=state.busy||state.uploading;byId('run-count').textContent=state.images.length+' image(s)';byId('image-count').textContent=state.images.length+' / '+(state.health?.max_batch||10);}
function requestSignature(){return JSON.stringify({images:state.images.map(i=>({id:i.id,name:i.name})),model:byId('model').value,references:referencePayload(),config:state.config,instructions:byId('instructions').value,candidate_mode:byId('candidate-mode').value,xmlDirty:state.xmlDirty});}
function modelInfo(){const m=state.models.find(m=>m.key===byId('model').value);byId('model-info').textContent=m?`${m.region} · ${m.invoke_id} · Max output: ${m.max_output_tokens} tokens`:'No models available. Set BEDROCK_MODEL_ID in .env and restart the server.';controls();refreshConnection();}
function imageList(){const root=byId('image-list');root.replaceChildren();for(const im of state.images){const row=el('div',undefined,'image-item'),img=el('img');img.src=im.url;img.alt=im.name;const info=el('div');info.append(el('b',im.name),el('small',`${im.width} × ${im.height}`));const remove=el('button','×');remove.type='button';remove.setAttribute('aria-label',im.name+' — Remove');remove.disabled=state.busy;remove.onclick=()=>{state.images=state.images.filter(x=>x.id!==im.id);imageList();};row.append(img,info,remove);root.append(row);}controls();}
async function upload(files,isReference=false){if(state.busy||state.uploading)return;state.uploading=true;controls();let successes=0;try{for(const file of files){if(isReference&&state.references.length>=(state.health.max_references||5)){notify(`You can add up to ${state.health.max_references||5} reference images.`);break;}if(!isReference&&state.images.length>=state.health.max_batch){notify(`You can select up to ${state.health.max_batch} images at a time.`);break;}const body=new FormData();body.append('file',file);const im=await api('/api/images',{method:'POST',body});if(isReference){const existing=state.references.find(r=>r.id===im.id);if(existing){Object.assign(existing,im);}else{state.references.push({...im,label:'',description:''});}successes++;continue;}const existing=state.images.find(x=>x.id===im.id);if(existing){Object.assign(existing,im);}else{state.images.push(im);}successes++;}if(successes)notify(isReference?'Reference images added.':`${successes} image(s) ready. Review the request before generating prelabels.`);}catch(e){notify(e.message,true);}finally{state.uploading=false;referenceList();imageList();}}
function referencePayload(){return state.references.map(r=>({image_id:r.id,label:r.label,description:r.description}));}
function referenceList(){
 const root=byId('reference-list');root.replaceChildren();byId('reference-name').textContent=`References: ${state.references.length} / ${state.health?.max_references||5} · Sent with each target`;
 state.references.forEach((ref,index)=>{
  const card=el('div',undefined,'reference-card'),top=el('div',undefined,'image-item'),img=el('img'),name=el('div'),remove=el('button','×'),label=el('input'),description=el('textarea');
  img.src=ref.url;img.alt=ref.name;name.append(el('b',`${index+1}. ${ref.name}`));remove.type='button';remove.setAttribute('aria-label',`Remove reference ${index+1}`);remove.onclick=()=>{state.references=state.references.filter(r=>r.id!==ref.id);referenceList();};
  label.value=ref.label;label.placeholder='Label (optional), e.g., T22';label.maxLength=80;label.setAttribute('aria-label',`Reference ${index+1} label`);label.oninput=()=>{ref.label=label.value;controls();};
  description.value=ref.description;description.placeholder='Describe features, reference boxes, and patterns to exclude';description.rows=2;description.maxLength=2000;description.setAttribute('aria-label',`Reference ${index+1} description`);description.oninput=()=>{ref.description=description.value;controls();};
  top.append(img,name,remove);card.append(top,label,description);root.append(card);
 });controls();
}
function selectedRun(){return state.job?.runs.find(r=>r.id===state.selected)||state.job?.runs[0];}
function boxCaption(box,index){return `${index+1} · ${box.class} · ${typeof box.confidence==='number'?`Model confidence ${Math.round(box.confidence*100)}%`:'Confidence not provided'}`;}
function draw(rec){
 const svg=byId('canvas');svg.replaceChildren();svg.setAttribute('viewBox',`0 0 ${rec.width} ${rec.height}`);
 const size=Math.max(200,byId('preview').clientWidth)*Number(byId('zoom').value);svg.setAttribute('width',size);svg.setAttribute('height',size*rec.height/rec.width);
 const ns='http://www.w3.org/2000/svg';const node=(tag,attrs)=>{const n=document.createElementNS(ns,tag);for(const [k,v]of Object.entries(attrs))n.setAttribute(k,v);return n;};
 svg.append(node('image',{href:`/api/images/${rec.image_id}`,width:rec.width,height:rec.height}));
 const captions=[];
 for(const [i,box]of rec.detections.entries()){
  const [x1,y1,x2,y2]=box.bbox,color=rec.label_config?.labels.find(l=>l.name===box.class)?.color||'#c4fb70';
  svg.append(node('rect',{x:x1,y:y1,width:x2-x1,height:y2-y1,fill:'none',stroke:color,'stroke-width':Math.max(2,rec.width/400)}));
  const font=Math.max(10,rec.width/60),padding=font*.4,barHeight=font*1.7,caption=boxCaption(box,i),group=node('g',{'aria-label':caption});
  const text=node('text',{'font-size':font,'font-family':'sans-serif','font-weight':600,fill:'#fff'});text.textContent=caption;
  group.append(text);svg.append(group);
  const naturalWidth=text.getComputedTextLength(),available=Math.max(1,rec.width-padding*2),width=Math.min(rec.width,naturalWidth+padding*2);
  if(naturalWidth>available){text.setAttribute('textLength',available);text.setAttribute('lengthAdjust','spacingAndGlyphs');}
  const x=Math.max(0,Math.min(x1,rec.width-width)),y=Math.max(0,Math.min(y1>=barHeight?y1-barHeight:y1,rec.height-barHeight));
  text.setAttribute('x',x+padding);text.setAttribute('y',y+font*1.2);
  const bg=node('rect',{x,y,width,height:barHeight,rx:3,fill:'#142b24','fill-opacity':.94,stroke:color,'stroke-width':1});
  group.insertBefore(bg,text);captions.push(group);
 }
 for(const caption of captions)svg.append(caption);
}

function renderResult(){const rec=selectedRun();if(!rec)return;byId('empty').hidden=true;byId('result-content').hidden=false;const tabs=byId('result-tabs');tabs.replaceChildren();for(const r of state.job.runs){const b=el('button',r.name);b.title=r.name;b.classList.toggle('active',r.id===rec.id);b.onclick=()=>{state.selected=r.id;byId('zoom').value='0.6';renderResult();};tabs.append(b);}const finished=state.job.runs.filter(r=>!['QUEUED','RUNNING'].includes(r.status)).length;byId('job-progress').max=state.job.runs.length||1;byId('job-progress').value=finished;byId('progress').textContent=`${finished} / ${state.job.runs.length} processed · ${state.job.reused||0} reused`;byId('result-name').textContent=rec.name;byId('result-name').title=rec.name;byId('result-status').textContent=(rec.mode==='demo'?'DEMO · ':'')+(good.has(rec.status)&&!rec.detections.length?`Complete · No predictions${rec.hold?' · Held for review':''}`:(rec.candidate_mode==='exploratory'&&good.has(rec.status)?'Exploratory · Unconfirmed · Held for review':(labels[rec.status]||rec.status)));byId('result-status').classList.toggle('demo',rec.mode==='demo');draw(rec);byId('box-count').textContent=good.has(rec.status)?String(rec.detections.length):'—';byId('latency').textContent=rec.latency_s!==undefined?rec.latency_s.toFixed(2)+'s':'—';byId('tokens').textContent=rec.mode==='demo'?'DEMO':`${rec.usage?.inputTokens??'—'} / ${rec.usage?.outputTokens??'—'}`;byId('result-note').textContent=rec.error||(good.has(rec.status)&&!rec.detections.length?'Analysis completed without any predicted boxes. This does not mean the image is defect-free. Refine the label descriptions and reference examples.\n'+(rec.note||''):rec.note)||(good.has(rec.status)?'No predictions does not mean the image is defect-free. Review the image manually.':'Processing…');const boxes=byId('boxes');boxes.replaceChildren(...rec.detections.map((b,i)=>el('span',boxCaption(b,i))));byId('raw-text').textContent=rec.raw_text||'No response';byId('used-prompt').textContent=rec.prompt_text||'Prompt history is unavailable for results from older versions.';}
async function poll(){try{state.job=await api('/api/jobs/'+state.job.id);state.busy=!state.job.complete;renderResult();imageList();if(state.busy)state.poll=setTimeout(poll,1000);else {notify('Processing complete. Review the predicted boxes and explanation.');refreshConnection();}}catch(e){state.busy=false;controls();notify(e.message+' Unable to refresh the job status. No automatic inference retry was made. Refreshing the page clears the result view.',true);}}
async function start(){
 if(!settingsSaved()){notify('Save Labels & Prompt in step 01 before continuing.',true);return;}
 if(!validLabels())return;
 if(state.previewSignature!==requestSignature()){notify('Preview the images and final prompt first.',true);return;}
 const real=state.health.mode==='bedrock';
 if(real&&!state.references.length&&!state.health.has_definitions&&!byId('instructions').value.trim()&&!state.config.labels.some(l=>l.description.trim())){notify('Provide label descriptions, additional instructions, or reference images.',true);return;}
 if(real&&!confirm(`Paid Bedrock request: ${state.images.length} target image(s)\nSend ${state.images.length} target image(s) and ${state.references.length} reference image(s) to the selected model. All references are included with each target.\nContinue?`))return;
 state.busy=true;controls();imageList();
 try{
  const body={image_ids:state.images.map(x=>x.id),image_names:Object.fromEntries(state.images.map(x=>[x.id,x.name])),model_key:byId('model').value,references:referencePayload(),label_config:state.config,instructions:byId('instructions').value,candidate_mode:byId('candidate-mode').value};
  const job=await api('/api/jobs',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
  state.job=job;state.selected=null;byId('zoom').value='0.6';clearTimeout(state.poll);await poll();
 }catch(e){state.busy=false;controls();imageList();notify(e.message,true);}
}
byId('reset').onclick=()=>{
 if(state.busy||state.uploading)return;
 clearTimeout(state.poll);state.poll=null;state.images=[];state.references=[];state.job=null;state.previewSignature=null;byId('final-images').replaceChildren();state.selected=null;
 sessionStorage.removeItem('last-job');
 byId('images').value='';byId('reference').value='';referenceList();byId('zoom').value='0.6';
 byId('result-content').hidden=true;byId('empty').hidden=false;byId('progress').textContent='Add images to get started';
 for(const id of ['canvas','result-tabs','boxes'])byId(id).replaceChildren();
 for(const id of ['raw-text','used-prompt','result-name','result-status','result-note'])byId(id).textContent='';
 byId('prompt-preview').textContent='Select new images and preview the request.';byId('prompt-preview-panel').open=false;
 imageList();notify('Workspace reset. Select your next image. Labels and prompt settings were retained.');
};
// Suggest separate starting folders where supported; retain the native picker fallback.
function configureImagePicker(inputId,startIn,isReference){
 const input=byId(inputId);let nativeFallback=false,picking=false;
 input.addEventListener('click',async event=>{
  if(nativeFallback)return;
  if(state.busy||state.uploading||picking){event.preventDefault();return;}
  if(typeof window.showOpenFilePicker!=='function')return;
  event.preventDefault();picking=true;
  try{
   const handles=await window.showOpenFilePicker({id:`prelabel-${inputId}`,startIn,multiple:true,types:[{description:'JPEG and PNG images',accept:{'image/jpeg':['.jpg','.jpeg'],'image/png':['.png']}}]});
   const files=await Promise.all(handles.map(handle=>handle.getFile()));
   await upload(files,isReference);
  }catch(error){
   if(error.name!=='AbortError'){
    notify('The preferred-folder picker is unavailable. Click the upload control again to use the standard file picker.');
    nativeFallback=true;
   }
  }finally{picking=false;}
 });
}
configureImagePicker('images','downloads',false);
configureImagePicker('reference','desktop',true);
byId('images').onchange=e=>{upload([...e.target.files]);e.target.value='';};byId('reference').onchange=e=>{upload([...e.target.files],true);e.target.value='';};byId('clear-reference').onclick=()=>{state.references=[];referenceList();};byId('model').onchange=modelInfo;byId('candidate-mode').onchange=()=>{byId('prompt-preview').textContent='Prediction mode changed. Preview the request again.';controls();};byId('run').onclick=()=>start();byId('zoom').onchange=()=>{const r=selectedRun();if(r)draw(r);};window.addEventListener('resize',()=>{const r=selectedRun();if(r)draw(r);});
for(const event of ['dragover','dragenter'])byId('drop-zone').addEventListener(event,e=>{e.preventDefault();byId('drop-zone').classList.add('drag');});for(const event of ['dragleave','drop'])byId('drop-zone').addEventListener(event,e=>{e.preventDefault();byId('drop-zone').classList.remove('drag');});byId('drop-zone').addEventListener('drop',e=>upload([...e.dataTransfer.files]));
function statusTime(seconds){return seconds?new Date(seconds*1000).toLocaleString('en-US'):'—';}
function renderConnection(data){
 if(data.model.key!==byId('model').value)return;
 byId('connected-model').textContent=`${data.model.display_name} · ${data.model.region}`;
 const auth=data.authentication,last=data.last_inference,demo=data.mode==='demo';
 byId('auth-status').textContent=demo?'DEMO · No AWS connection':auth.status==='authenticated'?`Authenticated · ${data.auth_method}`:auth.status==='error'?'Authentication failed':'Not checked yet';
 byId('inference-status').textContent=demo?'DEMO · No real calls':!last?'No history yet · Run inference to record a result':`${good.has(last.status)?'Success':last.status==='UNKNOWN'?'Outcome unknown':last.response_received?'Response received · Validation required':'Failed'} · ${statusTime(last.finished_at)}`;
 const summary=byId('connection-summary');summary.textContent=demo?'DEMO':auth.status==='error'?'Auth error':auth.status==='authenticated'?'Authenticated':'Not checked';summary.classList.toggle('connection-error',auth.status==='error');
 byId('connection-time').textContent=auth.checked_at?`Authentication checked: ${statusTime(auth.checked_at)}`:'';
 byId('connection-note').textContent=auth.status==='error'?auth.message:last?.error?`${last.error} Checking authentication does not run inference.`:'Checking authentication does not run inference. Past calls do not guarantee current access.';
}
let connectionRequest=0;
async function refreshConnection(check=false){
 const request=++connectionRequest,key=byId('model').value;
 if(!key){byId('connected-model').textContent='Configure a model';byId('connection-summary').textContent='Setup required';byId('connection').disabled=true;return;}
 byId('connection').disabled=true;byId('connection-summary').textContent=check?'Checking authentication':'Loading status';byId('connected-model').textContent='Checking selected model';byId('auth-status').textContent='Checking';byId('inference-status').textContent='Loading history';byId('connection-time').textContent='';
 try{const data=await api(`/api/connection${check?'':'/status'}?model_key=${encodeURIComponent(key)}`,check?{method:'POST'}:{});if(request!==connectionRequest)return;renderConnection(data);}
 catch(e){if(request!==connectionRequest)return;byId('connection-summary').textContent='Could not load status';byId('auth-status').textContent='Unavailable';byId('inference-status').textContent='Unavailable';byId('connection-note').textContent=e.message;}
 finally{if(request===connectionRequest)byId('connection').disabled=false;}
}
byId('connection').onclick=()=>refreshConnection(true);

byId('demo-sample').onclick=()=>{const c=document.createElement('canvas');c.width=900;c.height=650;const ctx=c.getContext('2d');ctx.fillStyle='#283a34';ctx.fillRect(0,0,900,650);ctx.strokeStyle='#4d6559';for(let x=30;x<900;x+=60){ctx.beginPath();ctx.moveTo(x,0);ctx.lineTo(x,650);ctx.stroke();}for(let y=30;y<650;y+=60){ctx.beginPath();ctx.moveTo(0,y);ctx.lineTo(900,y);ctx.stroke();}ctx.fillStyle='#c0cda4';ctx.font='30px sans-serif';ctx.fillText('DEMO — NOT A REAL INSPECTION IMAGE',70,560);ctx.fillStyle='#6f866d';ctx.fillRect(180,150,180,160);c.toBlob(blob=>upload([new File([blob],'demo-grid.png',{type:'image/png'})]),'image/png');};

function saveLabels(){try{localStorage.setItem('prelabel-labels-v1',JSON.stringify({config:state.config,instructions:byId('instructions').value}));}catch{}byId('label-count').textContent=`${state.config.labels.length} labels · ${state.config.labels.filter(l=>l.description.trim()).length} with descriptions`;byId('prompt-preview').textContent='Settings changed. Preview the request again.';controls();}
function validLabels(){const names=state.config.labels.map(l=>l.name.trim());if(state.xmlDirty){notify('Apply the pasted XML or update the XML from your edits.',true);return false;}if(!names.length||names.some(n=>!n)||new Set(names).size!==names.length){notify('Enter label names and remove any duplicates.',true);return false;}return true;}
function renderLabels(){
 const root=byId('label-list');root.replaceChildren();
 state.config.labels.forEach((label,index)=>{
  const card=el('details',undefined,'label-card'),summary=el('summary'),dot=el('span',undefined,'label-dot'),title=el('span',label.name),status=el('small',label.description.trim()?'Description added':'Add description'),body=el('div',undefined,'label-card-body'),top=el('div',undefined,'label-card-top'),color=el('input'),name=el('input'),desc=el('textarea'),remove=el('button','Delete');
  dot.style.background=label.color;summary.append(dot,title,status);card.append(summary);
  color.type='color';color.value=label.color;color.setAttribute('aria-label',`Label ${index+1} color`);name.className='label-name';name.value=label.name;name.maxLength=80;name.setAttribute('aria-label',`Label ${index+1} name`);
  desc.value=label.description;desc.rows=3;desc.maxLength=2000;desc.placeholder='Visual features · Exclusions · Box boundaries';desc.setAttribute('aria-label',`Label ${index+1} description`);
  for(const [input,key] of [[color,'color'],[name,'name'],[desc,'description']])input.oninput=()=>{label[key]=input.value;dot.style.background=label.color;title.textContent=label.name;status.textContent=label.description.trim()?'Description added':'Add description';saveLabels();};
  remove.onclick=()=>{state.config.labels.splice(index,1);renderLabels();saveLabels();};top.append(color,name,remove);body.append(top,desc);card.append(body);root.append(card);
 });controls();
}
async function loadLabels(){state.config=await api('/api/labels/default');try{const saved=JSON.parse(localStorage.getItem('prelabel-labels-v1'));if(saved?.config){state.config=await api('/api/labels/normalize',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(saved.config)});// Start with an empty prompt so the example remains a placeholder.
byId('instructions').value='';}}catch{notify('Could not load saved label settings. Using the default XML.',true);}byId('label-xml').value=state.config.xml;renderLabels();saveLabels();}
async function syncXML(){if(!state.config.labels.length)throw Error('Add at least one label.');state.config=await api('/api/labels/normalize',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(state.config)});byId('label-xml').value=state.config.xml;state.xmlDirty=false;byId('xml-status').textContent='XML updated from your current edits.';renderLabels();saveLabels();}
byId('add-label').onclick=()=>{if(state.config.labels.length>=100){notify('You can add up to 100 labels.',true);return;}let i=1;while(state.config.labels.some(l=>l.name===`NEW_${i}`))i++;state.config.labels.push({name:`NEW_${i}`,color:'#22d3ee',description:''});renderLabels();saveLabels();const card=byId('label-list').lastElementChild;card.open=true;card.scrollIntoView({block:'nearest'});const name=card.querySelector('.label-name');name.focus({preventScroll:true});name.select();};
byId('instructions').oninput=saveLabels;
byId('label-xml').oninput=()=>{state.xmlDirty=true;byId('xml-status').textContent='XML edited · Apply it before running inference.';controls();};
byId('apply-xml').onclick=async()=>{try{const cfg=await api('/api/labels/parse',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({xml:byId('label-xml').value})});for(const l of cfg.labels)l.description=state.config.labels.find(old=>old.name===l.name)?.description||'';state.config=cfg;state.xmlDirty=false;byId('label-xml').value=cfg.xml;byId('xml-status').textContent='XML applied. Add descriptions for your labels.';renderLabels();saveLabels();}catch(e){notify(e.message,true);}};
byId('sync-xml').onclick=()=>syncXML().catch(e=>notify(e.message,true));
byId('download-xml').onclick=async()=>{try{if(state.xmlDirty)throw Error('Apply your XML changes first.');await syncXML();const url=URL.createObjectURL(new Blob([state.config.xml],{type:'application/xml'}));const a=el('a');a.href=url;a.download='label-config.xml';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}catch(e){notify(e.message,true);}};
byId('preview-prompt').onclick=async()=>{
 if(!settingsSaved()){notify('Save Labels & Prompt in step 01 before continuing.',true);return;}
 if(!validLabels())return;
 const signature=requestSignature();
 const targets=state.images.map(i=>({...i})),references=state.references.map(i=>({...i}));
 const common=JSON.parse(JSON.stringify({model_key:byId('model').value,references:referencePayload(),label_config:state.config,instructions:byId('instructions').value,candidate_mode:byId('candidate-mode').value}));
 state.previewing=true;controls();
 try{
  const previews=await Promise.all((targets.length?targets:[null]).map(image=>api('/api/prompt-preview',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({...common,image_ids:image?[image.id]:[]})})));
  if(signature!==requestSignature()){notify('Inputs changed while preparing the preview. Preview the request again.',true);return;}
  const root=byId('final-images');root.replaceChildren();
  for(const [kind,images]of [['Few-shot references',references],['Target images',targets]]){
   root.append(el('h4',`${kind} ${images.length} image(s)`));
   if(!images.length)root.append(el('p',kind==='Few-shot references'?'No references · Only label descriptions and instructions will be used.':'Select target images to preview their final input dimensions.','hint'));
   images.forEach((image,index)=>{const card=el('div',undefined,'final-image'),img=el('img'),caption=el('div');img.src=image.url;img.alt=image.name;caption.append(el('strong',`${index+1}. ${image.name}`));if(image.label)caption.append(el('small',`Label: ${image.label}`));if(image.description)caption.append(el('small',image.description));card.append(img,caption);root.append(card);});
  }
  byId('prompt-preview').textContent=previews.map((data,index)=>(data.draft?'[Draft · Select images and a model, then preview again]':`[Target ${index+1}: ${targets[index].name} · ${data.width} × ${data.height}]`)+'\n'+data.prompt).join('\n\n────────────────\n\n');
  byId('prompt-preview-panel').open=true;
  state.previewSignature=previews.every(p=>!p.draft)?signature:null;
 }catch(e){notify(e.message,true);}
 finally{state.previewing=false;controls();}
};
(async()=>{try{await loadLabels();state.health=await api('/api/health');state.models=(await api('/api/models')).models;const demo=state.health.mode==='demo';byId('mode').textContent=demo?'DEMO MODE':'BEDROCK';byId('mode').classList.toggle('demo',demo);byId('mode-banner').textContent=demo?'Demo mode · Uses fixed test boxes with no AWS calls. These are not real predictions.':'Live Bedrock mode · Running inference sends target and reference images to AWS and may incur charges.';byId('cost-note').textContent=demo?'Demo mode makes no AWS calls and incurs no AWS charges.':'Cost not estimated · Charges depend on the model and usage.';byId('connection').textContent=demo?'Check demo status ↻':'Check connection ↻';byId('demo-sample').hidden=!demo;byId('model').replaceChildren(...state.models.map(m=>{const o=el('option',m.display_name);o.value=m.key;return o;}));if(!state.models.length){const o=el('option','Configure a model');o.value='';byId('model').append(o);}modelInfo();imageList();referenceList();sessionStorage.removeItem('last-job');}catch(e){notify('Initialization failed: '+e.message,true);}})();

function activatePanel(name,focus=false){
 document.querySelectorAll('.studio-tabs [role=tab]').forEach(tab=>{const active=tab.dataset.panel===name;tab.setAttribute('aria-selected',String(active));tab.tabIndex=active?0:-1;byId(tab.getAttribute('aria-controls')).hidden=!active;if(active&&focus)tab.focus();});
 if(name==='analyze'){const rec=selectedRun();if(rec)requestAnimationFrame(()=>draw(rec));}
}
const studioTabs=[...document.querySelectorAll('.studio-tabs [role=tab]')];
studioTabs.forEach((tab,index)=>{tab.onclick=()=>activatePanel(tab.dataset.panel);tab.onkeydown=e=>{let next;if(e.key==='ArrowRight')next=(index+1)%studioTabs.length;else if(e.key==='ArrowLeft')next=(index+studioTabs.length-1)%studioTabs.length;else if(e.key==='Home')next=0;else if(e.key==='End')next=studioTabs.length-1;else return;e.preventDefault();activatePanel(studioTabs[next].dataset.panel,true);};});
document.querySelectorAll('[data-open-labels]').forEach(button=>button.onclick=()=>activatePanel('labels',true));

byId('save-settings').onclick=async()=>{
 if(state.busy||state.savingSettings||!validLabels())return;
 state.savingSettings=true;controls();
 try{
  const config=await api('/api/labels/normalize',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(state.config)});
  localStorage.setItem('prelabel-labels-v1',JSON.stringify({config,instructions:byId('instructions').value}));
  state.config=config;byId('label-xml').value=config.xml;state.xmlDirty=false;state.savedSettingsSignature=settingsSignature();
  renderLabels();notify('Labels and prompt saved. Continue to Image Analysis 02.');
 }catch(e){notify('Could not save settings: '+e.message,true);}
 finally{state.savingSettings=false;controls();}
};
byId('go-analyze').onclick=()=>{if(settingsSaved())activatePanel('analyze',true);};
