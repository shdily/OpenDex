'use strict';
const $=id=>document.getElementById(id);
const mini=new URLSearchParams(location.search).has('mini');
const token=location.hash.slice(1);
const view=crypto.randomUUID();
history.replaceState(null,'',location.pathname+location.search);
if(mini){document.body.classList.add('compact');document.title='OpenDex · 任务小窗'}
const phases={loading:'准备中',starting:'启动中',ready:'就绪',running:'运行中',
  pausing:'暂停中',paused:'已暂停',stopping:'停止中',stopped:'已停止',isolated:'已隔离',
  manual:'人工控制',transferring:'交接中',resetting:'准备重测',failed:'执行失败',completed:'已完成'};
const scenes={
  desk:['分派测试工单','填写示例工单、选择测试组，核对应用保存的字段。'],
  touch:['四指协作测试','同时移动与瞄准，只抬起第三指，检查另外三指的接触是否连续。']
};
const controls={ready:['start','启动任务'],running:['pause','暂停任务'],paused:['resume','重建并继续'],
  manual:['pause','暂停任务'],completed:['start','再次运行'],failed:['start','重试任务'],stopped:['start','重新运行']};
const reasons={
  ACCESS_DENIED:'本窗口尚未授权，请用启动时的完整链接打开。',
  STALE_EPOCH:'控制权已变更，旧指令已取消。',TASK_CHANGED:'目标任务已更换，请重新确认。',
  STALE_FRAME:'画面已更新，旧点击已取消。请重新接管。',
  UNCONFIRMED:'操作未确认，已隔离当前环境。',INVALID_STATE:'任务状态已变化，请查看最新进度。',
  VOICE_UNAVAILABLE:'本机中文识别不可用，请检查离线模型或中文语音包。',
  LEASE_LOST:'当前窗口没有操作权。',OUT_OF_ORDER:'输入顺序异常，已请求暂停。'
};
const tabs=document.querySelectorAll('[data-scene]');
let current,online=false,busy=false,timer,request=0,errorTimer;
function warn(message){
  $('error').textContent=message;$('error').hidden=false;
  clearTimeout(errorTimer);errorTimer=setTimeout(()=>$('error').hidden=true,4800);
}
async function api(path,body,timeout=4000){
  const headers={'Authorization':'Bearer '+token,'X-OpenDex-View':view};
  const options={headers,signal:AbortSignal.timeout(timeout),cache:'no-store'};
  if(body!==undefined){
    const binary=body instanceof ArrayBuffer;
    headers['Content-Type']=binary?'application/octet-stream':'application/json';
    options.method='POST';options.body=binary?body:JSON.stringify(body);
  }
  const res=await fetch('/api/'+path,options);
  const data=await res.json();
  if(!res.ok)throw Error(reasons[data.error]||'请求未获确认，请检查当前任务。');
  return data;
}
const binding=()=>({session:current.session,task:current.task,epoch:current.epoch});
function send(action,extra={},scope=binding(),call=crypto.randomUUID()){
  return api('control',{...scope,action,...extra,call},action==='stop'?1000:4000);
}
function enable(){
  const p=current?.phase,blocked=busy||!online;
  const free=['ready','completed','stopped','failed'].includes(p);
  $('primary').disabled=blocked||!controls[p]||(p==='manual'&&!current.manual);
  $('stop').disabled=!online||free||['loading','stopping','isolated'].includes(p);
  $('take').disabled=blocked||(!current?.manual&&!['ready','running','paused'].includes(p));
  $('take').textContent=current?.manual?'交还':'接管';
  $('half').disabled=blocked||current?.scene!=='touch'||!(free||p==='running'||p==='paused');
  $('proof').disabled=!current?.evidence.length;
  $('agentAccess').hidden=!current?.shared;
  $('agentAccess').disabled=blocked||(!current?.agent_granted&&!free&&p!=='paused');
  $('agentAccess').dataset.granted=String(!!current?.agent_granted);
  $('agentAccess').textContent=current?.agent_granted?
    (free||p==='paused'?'撤回授权':'撤权并停止'):
    '授权 Agent 一轮 · '+(current?.scene==='desk'?'工单':'四指');
  tabs.forEach(button=>button.disabled=blocked||!free);
}
function render(s){
  const old=current;current=s;
  if(old?.epoch!==s.epoch)clearPointers();
  document.body.dataset.phase=s.phase;
  $('phase').textContent=phases[s.phase];
  $('engine').textContent=({msedge:'Edge',chrome:'Chrome',chromium:'Chromium'})[s.engine]||'';
  $('loading').textContent=s.phase==='isolated'?'未能确认目标安全状态':'正在准备独立会话…';
  if('frame' in s){
    if(s.frame)$('frame').src='data:image/jpeg;base64,'+s.frame;
    else $('frame').removeAttribute('src');
    $('frame').hidden=!s.frame;$('loading').hidden=!!s.frame;
  }
  $('screen').classList.toggle('owned',s.manual);
  $('ownership').textContent=s.manual?'你已接管 · '+(s.scene==='touch'?'可拖动触点':'点击操作'):
    s.phase==='manual'?'其他窗口已接管':'只读预览';
  if(old?.scene!==s.scene){
    tabs.forEach(t=>t.setAttribute('aria-pressed',String(t.dataset.scene===s.scene)));
    [$('task').textContent,$('description').textContent]=scenes[s.scene];
  }
  if(old?.step!==s.step||old?.scene!==s.scene||old?.phase!==s.phase){
    $('steps').replaceChildren(...s.steps.map((text,i)=>{
      const li=document.createElement('li'),num=document.createElement('span');
      li.className=i<s.step?'done':i===s.step?'active':'';
      if(i<s.step)num.innerHTML='<svg><use href="#check"/></svg>';
      else num.textContent=i+1;
      li.append(num,text);return li;
    }));
  }
  if(JSON.stringify(s.evidence)!==JSON.stringify(old?.evidence)){
    $('history').replaceChildren(...s.evidence.slice().reverse().map(e=>{
      const line=document.createElement('p');
      line.textContent='E'+e.id+' · 任务 '+e.task+' · 第 '+e.epoch+' 代 · '+e.speed+'×　'+e.summary+
        (e.retained?' 保留指针 '+e.retained.join(' / '):'');
      return line;
    }));
  }
  $('progress').value=s.percent;$('percent').textContent=s.percent+'%';
  document.querySelector('.eyebrow').textContent='本地任务 '+s.task+'　·　第 '+s.epoch+' 代　·　'+s.speed+'×';
  if($('detail').textContent!==s.detail)$('detail').textContent=s.detail;
  const [action,label]=controls[s.phase]||['',phases[s.phase]];
  $('primary').querySelector('use').setAttribute('href',action==='pause'?'#pause':'#play');
  $('primary').querySelector('span').textContent=label;
  enable();
  document.dispatchEvent(new CustomEvent('session',{detail:{old,state:s}}));
}
async function poll(){
  const id=++request;clearTimeout(timer);
  try{
    const data=await api('state?after='+(current?.version??-1));
    if(id!==request)return;
    online=true;$('connection').textContent='本机已连接';document.body.classList.add('online');
    render(data);
  }catch(e){
    if(id!==request)return;
    online=false;clearPointers();document.body.classList.remove('online');
    $('connection').textContent='连接已断开';$('phase').textContent='状态未知';
    $('detail').textContent='连接未确认。请检查服务和授权链接。';
    $('screen').classList.remove('owned');
    document.dispatchEvent(new Event('disconnected'));enable();
  }finally{
    if(id===request)timer=setTimeout(poll,online&&['running','manual','transferring','stopping','pausing','resetting','starting'].includes(current?.phase)?125:480);
  }
}
async function command(action,extra={}){
  if(!current||!online||(busy&&action!=='stop'))return;
  busy=true;enable();
  try{await send(action,extra)}
  catch(e){warn(action==='stop'?'停止请求未确认，请核对状态。':e.message)}
  finally{busy=false;poll()}
}
const fingers=new Map(),screenBox=$('screen');
let seq=0,flight=null,beat=false;
const queued=[];
function clearPointers(){
  fingers.clear();queued.length=0;seq=0;
}
function position(e){
  const b=screenBox.getBoundingClientRect(),k=Math.min(b.width/960,b.height/600);
  const x=(e.clientX-b.left-(b.width-960*k)/2)/k,y=(e.clientY-b.top-(b.height-600*k)/2)/k;
  return x>=0&&x<960&&y>=0&&y<600?[x,y]:null;
}
async function pointerFrame(boundary=false){
  if(!online||!current?.manual||current.scene!=='touch')return;
  const data=[...fingers.values()].map(p=>[p.id,...p.xy]);
  // Coalesce moves only. A fast release followed by a new contact may reuse
  // a slot; omitting its intervening up would merge the two lifetimes.
  if(queued.length>=16){clearPointers();command('pause');return}
  if(!boundary&&queued.length&&!queued.at(-1).boundary)queued.pop();
  queued.push({data,boundary});
  if(flight)return;
  const scope=binding();
  flight=scope;
  try{
    while(queued.length&&current.manual&&scope.epoch===current.epoch){
      const packet=queued.shift();
      await send('contacts',{seq:++seq,data:packet.data},scope);
    }
  }catch(e){warn(e.message);clearPointers();send('pause',{},scope).catch(()=>{})}
  finally{flight=null}
}
screenBox.addEventListener('pointerdown',e=>{
  if(!online||!current?.manual||$('frame').hidden||!$('frame').complete)return;
  const xy=position(e);
  if(!xy)return;
  if(current.scene==='desk'){
    send('tap',{seq:++seq,data:xy,version:current.version}).catch(err=>warn(err.message));return;
  }
  if(fingers.size>=10)return;
  const taken=new Set([...fingers.values()].map(p=>p.id));
  let id=0;while(taken.has(id))id++;
  screenBox.setPointerCapture(e.pointerId);
  fingers.set(e.pointerId,{id,xy});pointerFrame(true);
});
screenBox.addEventListener('pointermove',e=>{
  const p=fingers.get(e.pointerId);
  if(!p)return;
  const xy=position(e);if(xy)p.xy=xy;
  pointerFrame();
});
for(const type of ['pointerup','pointercancel','lostpointercapture']){
  screenBox.addEventListener(type,e=>{
    if(!fingers.delete(e.pointerId))return;
    if(type==='pointerup')pointerFrame(true);
    else {clearPointers();command('pause')}
  });
}
setInterval(async()=>{
  if(!online||!current?.manual||beat||document.hidden)return;
  beat=true;
  try{await send('heartbeat');if(fingers.size)pointerFrame()}
  catch{clearPointers();poll()}finally{beat=false}
},250);
tabs.forEach(tab=>tab.onclick=()=>{if(tab.dataset.scene!==current.scene)command(tab.dataset.scene)});
$('primary').onclick=()=>command(controls[current.phase][0]);
$('stop').onclick=()=>command('stop');
$('half').onclick=()=>command('half_speed');
$('proof').onclick=()=>{$('history').hidden=!$('history').hidden};
$('take').onclick=()=>command(current.manual?'return_agent':'takeover');
$('agentAccess').onclick=()=>current.agent_granted?
  command('revoke_agent',{grant_id:current.grant_id}):command('grant_agent');
$('mini').onclick=()=>{
  if(!window.open('/?mini=1#'+token,'_blank','popup,width=500,height=655,resizable=yes,scrollbars=yes'))
    warn('请允许打开小窗。');
};
$('expand').onclick=async()=>{
  try{if(document.fullscreenElement)await document.exitFullscreen();else await screenBox.requestFullscreen()}
  catch{warn('当前环境不允许全屏')}
};
function releaseManual(){
  if(!current?.manual)return;
  clearPointers();
  send('pause').catch(()=>{}).finally(poll);
}
addEventListener('blur',()=>{if(fingers.size)releaseManual()});
document.addEventListener('visibilitychange',()=>{
  if(document.hidden&&current?.manual)releaseManual();
  else if(!document.hidden)poll();
});
addEventListener('pagehide',()=>{
  if(!online||!current)return;
  fetch('/api/control',{method:'POST',keepalive:true,headers:{
    'Content-Type':'application/json',Authorization:'Bearer '+token,'X-OpenDex-View':view
  },body:JSON.stringify({...binding(),action:'detach',call:crypto.randomUUID()})}).catch(()=>{});
});
enable();
if(token)poll();
else warn('请用启动时的完整私有链接重新打开。');
