'use strict';
const $=id=>document.getElementById(id);
const guideOnly=location.protocol==='file:';
const mini=!guideOnly&&new URLSearchParams(location.search).has('mini');
const token=!guideOnly&&/^#[a-zA-Z0-9_-]{43}$/.test(location.hash)?location.hash.slice(1):'';
const view=token?crypto.randomUUID():'';
if(!guideOnly)history.replaceState(null,'',location.pathname+location.search);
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
  TRACE_EXPIRED:'这段触控记录已过期，请刷新回执。',
  APPROVAL_REQUIRED:'尚未获得当前场景的授权。', BAD_TURN:'这句话已过期，请重新说一次。',
  ACCESS_DENIED:'本窗口尚未授权，请用启动时的完整链接打开。',
  STALE_EPOCH:'控制权已变更，旧指令已取消。',TASK_CHANGED:'目标任务已更换，请重新确认。',
  STALE_FRAME:'画面已更新，旧点击已取消。请重新接管。',
  UNCONFIRMED:'操作未确认，已隔离当前环境。',INVALID_STATE:'任务状态已变化，请查看最新进度。',
  VOICE_UNAVAILABLE:'本机中文识别不可用，请检查离线模型或中文语音包。',
  LEASE_LOST:'当前窗口没有操作权。',OUT_OF_ORDER:'输入顺序异常，已请求暂停。'
};
const tabs=document.querySelectorAll('[data-scene]');
let current,online=false,busy=0,timer,request=0,errorTimer;
let painted=-1, loadFailed=false, foldSize=null;
function warn(message){
  $('error').textContent=message;$('error').hidden=false;
  clearTimeout(errorTimer);errorTimer=setTimeout(()=>$('error').hidden=true,4800);
}
async function api(path,body,timeout=4000){
  if(guideOnly||!token)throw Error('请用本机服务生成的私有链接打开工作台。');
  const headers={'Authorization':'Bearer '+token,'X-OpenDex-View':view};
  const options={headers,signal:AbortSignal.timeout(timeout),cache:'no-store'};
  if(body!==undefined){
    const binary=body instanceof ArrayBuffer;
    headers['Content-Type']=binary?'application/octet-stream':'application/json';
    options.method='POST';options.body=binary?body:JSON.stringify(body);
  }
  const res=await fetch('/api/'+path,options);
  const data=await res.json();
  if(!res.ok){
    const error=Error(reasons[data.error]||'请求未获确认，请检查当前任务。');
    error.code=data.error;
    throw error;
  }
  return data;
}
const binding=()=>({session:current.session,task:current.task,epoch:current.epoch});
function send(action,extra={},scope=binding(),call=crypto.randomUUID()){
  return api('control',{...scope,action,...extra,call},action==='stop'?1000:4000);
}
const set=(id,value)=>{
  const node=$(id);
  if(node.textContent!==value)node.textContent=value;
};
function title(scene){
  tabs.forEach(t=>t.setAttribute('aria-pressed',String(t.dataset.scene===scene)));
  set('task',scenes[scene][0]);set('description',scenes[scene][1]);
}
const planSteps={
  touch:['双指按住摇杆','加入蓄力与闪避','单独抬起第三指','释放并核对触点'],
  desk:['设置工单优先级','输入复现记录','选择输入测试组','保存并核对结果']
};
function steps(scene,step,speed,mode='',labels=planSteps[scene]){
  const touch=scene==='touch';
  if(mode==='plan')labels=[...labels.slice(0,3),'抬起闪避，核对摇杆','松开摇杆，结束动作'];
  const rows=labels.map((text,i)=>{
    const li=document.createElement('li'),num=document.createElement('span');
    const side=document.createElement('small');
    const done=i<step, selected=i===step;
    li.className=done?'done':selected?'active':'';
    if(selected)li.setAttribute('aria-current','step');
    num.className='number';
    if(done&&!mode)num.innerHTML='<svg aria-label="已完成"><use href="#i-check"/></svg>';
    else num.textContent='0'+(i+1);
    if(touch)side.textContent=([0,.4,1,1.4,1.6][i]/speed).toFixed(2)+' s';
    else side.textContent=['选择','输入','勾选','核对'][i];
    li.append(num,text,side);
    return li;
  });
  $('steps').replaceChildren(...rows);
}
const inspect=DexInspector({$,guideOnly,api,warn,refresh:enable,title,steps});
const fingers=new Map(),screenBox=$('screen');
let seq=0,flight=null,beat=null;
const queued=[];
function canWrite(){
  return online&&current?.manual&&!inspect.reviewing&&!document.hidden&&
    painted===current.version&&!loadFailed&&!$('frame').hidden;
}
function enable(){
  if(guideOnly)return;
  const s=current,p=s?.phase,blocked=!!busy||!online;
  const free=['ready','completed','stopped','failed'].includes(p);
  const manual=!!s?.manual;
  const stopBlocked=!online||free||['loading','stopping','isolated'].includes(p);
  $('primary').disabled=blocked||!controls[p]||(p==='manual'&&!manual);
  for(const id of ['stop','stripStop','fsStop'])$(id).disabled=stopBlocked;
  $('take').disabled=blocked||inspect.reviewing||(!manual&&!['ready','running','paused'].includes(p));
  $('take').querySelector('span').textContent=manual?'交还':'接管';
  $('fold').disabled=manual||p==='transferring'||inspect.reviewing;
  $('half').hidden=s?.scene==='desk';
  $('half').disabled=blocked||s?.scene!=='touch'||!(free||p==='running'||p==='paused');
  $('half').querySelector('span').textContent=p==='paused'?'设为半速':'半速重测';
  $('agentBar').hidden=!s?.shared;
  if(s?.shared){
    $('agentAccess').disabled=blocked||(!s.agent_granted&&(inspect.reviewing||!free&&p!=='paused'));
    $('agentAccess').dataset.granted=String(s.agent_granted);
    set('agentAccess',s.agent_granted?(free||p==='paused'?'撤回授权':'撤权并停止'):'授权 Agent 一轮');
    set('agentMessage',!online?'连接中断，授权状态未知':s.agent_granted?
      (s.grant_seconds!=null?'等待 Agent 启动 · '+s.grant_seconds+' 秒后过期':'Agent 已获本轮授权'):
      '共享会话 · 仅授权「'+scenes[s.scene][0]+'」');
  }
  $('proof').disabled=!s;
  $('mini').disabled=!online;
  $('talk').disabled=!online||s?.mic==='other';
  $('send').disabled=!online||!$('utterance').value.trim();
  tabs.forEach(button=>button.disabled=blocked||!free);
  screenBox.classList.toggle('owned',!!(online&&manual&&!inspect.reviewing&&!loadFailed));
}
function loading(title,info='',retry=false){
  set('loadTitle',title);set('loadInfo',info);
  $('loading').hidden=false;$('retry').hidden=!retry;
}
function receiveImage(s){
  if(!('frame' in s))return;
  const img=$('frame');
  painted=-1;loadFailed=false;
  if(!s.frame){
    img.onload=img.onerror=null;
    img.hidden=true;img.removeAttribute('src');
    return;
  }
  const version=s.version;
  img.onload=()=>{
    if(!online||current?.version!==version||!img.naturalWidth)return;
    painted=version;
    img.hidden=false;
    $('loading').hidden=true;
  };
  img.onerror=()=>{
    if(!online||current?.version!==version)return;
    loadFailed=true;img.hidden=true;
    loading('画面解码失败','任务状态仍在更新。请重新获取预览。',true);
    enable();
    if(current.manual)releaseManual();
  };
  img.src='data:image/jpeg;base64,'+s.frame;
}
function render(s){
  const old=current;current=s;
  if(old?.epoch!==s.epoch){clearPointers();seq=s.seq}
  document.body.dataset.phase=s.phase;
  document.body.classList.toggle('mine',s.manual);
  const phase=phases[s.phase]||'状态未知';
  const name=s.scene==='touch'?'四指协作':'键鼠工单';
  set('phase',phase);set('livePhase',phase);set('livePercent',s.percent+'%');
  set('liveName',name);set('stripName',name+' · '+phase);
  set('fsLive','实时 · '+name+' · '+phase+' '+s.percent+'%'+(s.mic==='other'?' · 另一窗口收音':''));
  set('engine',({msedge:'Edge',chrome:'Chrome',chromium:'Chromium'})[s.engine]||'');
  if(old?.epoch!==s.epoch&&'frame' in s)$('frame').hidden=true;
  receiveImage(s);
  if($('frame').hidden&&!loadFailed){
    if(['isolated','failed','stopped','stopping'].includes(s.phase))loading(phase,s.detail);
    else loading('正在准备独立会话','等待任务画面');
  }
  const ownership=s.manual?'你已接管 · '+(s.scene==='touch'?'拖动触点':'可点击'):
    s.phase==='manual'?'其他窗口已接管':s.phase==='transferring'?'交接中 · 只读':
    s.phase==='running'?'自动操作 · 只读':'只读预览';
  set('ownership',ownership);
  $('owner').querySelector('use').setAttribute('href',s.manual?'#i-fingers':'#i-eye');
  if(old?.scene!==s.scene)title(s.scene);
  if(old?.step!==s.step||old?.scene!==s.scene||old?.speed!==s.speed)steps(s.scene,s.step,s.speed,'',s.steps);
  set('progressLabel','任务进度');
  $('progress').value=s.percent;
  set('percent',s.percent+'%');
  set('speed',s.scene==='touch'?s.speed.toFixed(1)+'×':'DX-128');
  document.querySelector('.eyebrow').textContent=s.task?
    'T'+String(s.task).padStart(3,'0')+'　/　第 '+s.epoch+' 代':'本地任务　/　待启动';
  set('detail',s.detail);
  const [action,label]=controls[s.phase]||['',phase];
  $('primary').querySelector('use').setAttribute('href',action==='pause'?'#i-pause':'#i-play');
  $('primary').querySelector('span').textContent=label;
  inspect.update(s,true);
  enable();
  document.dispatchEvent(new CustomEvent('session',{detail:{old,state:s}}));
}
function disconnected(denied){
  online=false;painted=-1;clearPointers();
  document.body.dataset.phase='unknown';
  document.body.classList.remove('online','mine');document.body.classList.add('offline');
  set('connection',denied?'未授权':'连接中断');
  set('progressLabel',current?'上次进度':'暂无进度');
  if(!current)set('percent','—');
  set('phase','状态未知');set('livePhase','状态未知');set('livePercent','');
  set('stripName','状态未知');set('stripState','未连接');
  set('fsLive','连接中断 · 任务状态未知');
  set('ownership','不可操作');
  $('owner').querySelector('use').setAttribute('href','#i-eye');
  set('detail',denied?'请用本机服务生成的完整私有链接打开面板。':'连接中断，无法确认任务是否仍在运行。');
  $('frame').hidden=true;
  inspect.update(current,false);
  loading(denied?'需要私有链接':'连接中断',denied?'请从终端打开包含授权信息的完整链接。':'任务状态未知，正在尝试重连。',!denied);
  document.dispatchEvent(new Event('disconnected'));enable();
}
async function poll(force=false){
  if(!token)return;
  const id=++request;clearTimeout(timer);
  let denied=false;
  try{
    const after=force||!online?-1:current?.version??-1;
    const data=await api('state?after='+after);
    if(id!==request)return;
    online=true;set('connection','本机已连接');
    document.body.classList.remove('offline');document.body.classList.add('online');
    render(data);
  }catch(e){
    if(id!==request)return;
    denied=e.code==='ACCESS_DENIED';
    disconnected(denied);
  }finally{
    if(id===request&&!denied){
      const active=['running','manual','transferring','stopping','pausing','resetting','starting'].includes(current?.phase);
      timer=setTimeout(()=>poll(),!online?1800:active?125:480);
    }
  }
}
async function command(action,extra={}){
  if(!current||!online||(busy&&action!=='stop'))return;
  busy++;enable();
  try{
    await send(action,extra);
  }catch(e){warn(action==='stop'?'停止请求未确认，请核对实时状态。':e.message)}
  finally{busy--;poll()}
}
function clearPointers(){
  fingers.clear();queued.length=0;seq=0;
}
function position(e){
  const b=screenBox.getBoundingClientRect(),k=Math.min(b.width/960,b.height/600);
  const x=(e.clientX-b.left-(b.width-960*k)/2)/k,y=(e.clientY-b.top-(b.height-600*k)/2)/k;
  return x>=0&&x<960&&y>=0&&y<600?[x,y]:null;
}
function releaseManual(){
  if(!online||!current?.manual)return;
  clearPointers();
  send('pause').catch(()=>{}).finally(()=>poll());
}
async function pointerFrame(boundary=false){
  if(!online||!current?.manual||inspect.reviewing||current.scene!=='touch')return;
  const data=[...fingers.values()].map(p=>[p.id,...p.xy]);
  // Never coalesce releases or presses. An ID can have two separate lifetimes.
  if(queued.length>=16){releaseManual();return}
  if(!boundary&&queued.length&&!queued.at(-1).boundary)queued.pop();
  queued.push({data,boundary,stamp:performance.now()});
  if(flight?.epoch===current.epoch)return;
  const scope=binding();
  flight=scope;
  try{
    while(queued.length&&online&&current.manual&&scope.epoch===current.epoch){
      const packet=queued.shift();
      if(performance.now()-packet.stamp>350){releaseManual();return}
      await send('contacts',{seq:++seq,data:packet.data},scope);
    }
  }catch(e){
    if(current.epoch===scope.epoch){warn(e.message);releaseManual()}
  }finally{if(flight===scope)flight=null}
}
function watchInputs(){
  screenBox.addEventListener('pointerdown',e=>{
    if(!canWrite()||e.button!==0)return;
    const xy=position(e);
    if(!xy)return;
    if(current.scene==='desk'){
      const scope=binding();
      send('tap',{seq:++seq,data:xy,version:current.version},scope).catch(err=>{
        if(scope.epoch===current.epoch){warn(err.message);releaseManual()}
      });
      return;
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
      else releaseManual();
    });
  }
  setInterval(async()=>{
    if(!online||!current?.manual||beat===current.epoch||document.hidden||loadFailed)return;
    const scope=binding();
    beat=scope.epoch;
    try{
      await send('heartbeat',{},scope);
      if(current.epoch===scope.epoch&&fingers.size)pointerFrame();
    }catch{if(scope.epoch===current.epoch){releaseManual();poll()}}
    finally{if(beat===scope.epoch)beat=null}
  },250);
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
}
function bindActions(){
  tabs.forEach(tab=>tab.onclick=()=>{
    if(tab.dataset.scene!==current.scene){inspect.leave();command(tab.dataset.scene)}
  });
  $('primary').onclick=()=>{
    const action=controls[current.phase]?.[0];
    if(action)command(action);
  };
  for(const id of ['stop','fsStop','stripStop'])$(id).onclick=()=>{
    document.dispatchEvent(new Event('stoprequested'));
    command('stop');
  };
  $('half').onclick=()=>command('half_speed');
  $('take').onclick=()=>command(current.manual?'return_agent':'takeover');
  $('agentAccess').onclick=()=>current.agent_granted?
    command('revoke_agent',{grant_id:current.grant_id}):command('grant_agent');
  $('retry').onclick=()=>poll(true);
  $('mini').onclick=()=>{
    if(!window.open('/?mini=1#'+token,'_blank','popup,width=506,height=716,resizable=yes,scrollbars=yes'))
      warn('请允许浏览器为本机面板打开小窗。');
  };
  $('fold').onclick=()=>{
    if(!mini||current?.manual||inspect.reviewing)return;
    foldSize=[window.outerWidth,window.outerHeight];
    document.body.classList.add('folded');
    $('unfold').focus();
    window.resizeTo(416,Math.max(100,window.outerHeight-window.innerHeight+80));
  };
  $('unfold').onclick=()=>{
    document.body.classList.remove('folded');
    if(foldSize)window.resizeTo(...foldSize);
    $('fold').focus();
  };
}
$('expand').onclick=async()=>{
  try{
    if(document.fullscreenElement)await document.exitFullscreen();
    else await $('stage').requestFullscreen();
  }catch{warn('当前环境不允许全屏。')}
};
document.addEventListener('fullscreenchange',()=>{
  const full=!!document.fullscreenElement;
  (full?$('stage'):document.body).append($('error'));
  $('expand').querySelector('use').setAttribute('href',full?'#i-shrink':'#i-expand');
  $('expand').title=full?'退出全屏':'全屏预览';
  $('expand').setAttribute('aria-label',$('expand').title);
  if(fingers.size)releaseManual();
});
if(guideOnly)inspect.startGuide();
else{
  bindActions();
  enable();
  if(token){watchInputs();poll()}
  else disconnected(true);
}
