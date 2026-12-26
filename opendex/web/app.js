'use strict';
const $ = id => document.getElementById(id);
const mini = new URLSearchParams(location.search).has('mini');
if (mini) {
  document.body.classList.add('compact');
  document.title = 'OpenDex · 任务小窗';
}
const phases = {
  loading:'准备中', starting:'启动中', ready:'就绪', running:'运行中',
  pausing:'暂停中', paused:'已暂停', stopping:'停止中', stopped:'已停止',
  failed:'执行失败', completed:'已完成'
};
const scenes = {
  desk:['分派测试工单','在示例工单中填写复现记录、选择测试组，再检查保存结果。'],
  touch:['测试四指协作','双指持续操控摇杆，同时按下另外两指，检查单指抬起时的连续性。']
};
const controls = {
  ready:['start','启动任务'], running:['pause','暂停任务'], paused:['resume','继续任务'],
  completed:['start','再次运行'], failed:['start','重试任务'], stopped:['start','重新运行']
};
const tabs = document.querySelectorAll('[data-scene]');
let current, online=false, busy=false, timer, request=0;
let errorTimer;
function warn(message){
  $('error').textContent=message;
  $('error').hidden=false;
  clearTimeout(errorTimer);
  errorTimer=setTimeout(()=>$('error').hidden=true,4200);
}
function enable(){
  const phase=current?.phase;
  const blocked=busy||!online;
  $('primary').disabled=blocked||!controls[phase];
  $('stop').disabled=blocked||!['running','paused','starting','pausing'].includes(phase);
  tabs.forEach(tab=>tab.disabled=blocked||!['ready','completed','failed','stopped'].includes(phase));
}
function render(s){
  const before=current;
  current=s;
  const p=s.phase;
  document.body.dataset.phase=p;
  $('phase').textContent=phases[p];
  $('engine').textContent=({msedge:'Edge',chrome:'Chrome',chromium:'Chromium'})[s.engine]||'';
  $('loading').textContent=p==='failed'?'无法加载画面': '正在准备独立会话…';
  if('frame' in s){
    if(s.frame) $('frame').src='data:image/jpeg;base64,'+s.frame;
    $('frame').hidden=!s.frame;
    $('loading').hidden=!!s.frame;
  }
  if(before?.scene!==s.scene){
    tabs.forEach(tab=>tab.setAttribute('aria-pressed',tab.dataset.scene===s.scene));
    [$('task').textContent,$('description').textContent]=scenes[s.scene];
  }
  if(before?.step!==s.step||before?.scene!==s.scene||before.phase!==p){
    $('steps').replaceChildren(...s.steps.map((text,i)=>{
      const li=document.createElement('li'), num=document.createElement('span');
      li.className=i<s.step?'done':i===s.step?'active':'';
      if(i<s.step) num.innerHTML='<svg><use href="#check"/></svg>';
      else num.textContent=i+1;
      li.append(num,text);
      return li;
    }));
  }
  $('progress').value=s.percent;
  $('percent').textContent=s.percent+'%';
  const detail=(p==='paused'?'已暂停 · ':'')+s.detail;
  if($('detail').textContent!==detail)$('detail').textContent=detail;
  const [action,label]=controls[p]||['',phases[p]];
  $('primary').querySelector('use').setAttribute('href',action==='pause'?'#pause':'#play');
  $('primary').querySelector('span').textContent=label;
  enable();
}
async function poll(){
  const id=++request;
  clearTimeout(timer);
  try{
    const state=await fetch('/api/state?after='+(current?.version??-1),{signal:AbortSignal.timeout(4000)});
    if(!state.ok)throw Error('offline');
    const data=await state.json();
    if(id!==request)return;
    online=true;
    $('connection').textContent='本机已连接';
    document.body.classList.add('online');
    render(data);
  }catch(e){
    if(id!==request)return;
    online=false;
    document.body.classList.remove('online');
    $('connection').textContent='连接已断开';
    $('phase').textContent='离线';
    $('detail').textContent='正在尝试重新连接本机服务';
    enable();
  }finally{
    if(id===request)timer=setTimeout(poll,online&&['running','starting','pausing','stopping','loading'].includes(current?.phase)?120:650);
  }
}
async function command(action){
  if(!current||busy||!online)return;
  busy=true;enable();
  try{
    const res=await fetch('/api/control',{
      method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({action,epoch:current.epoch}),signal:AbortSignal.timeout(5000)
    });
    if(!res.ok)warn((await res.json()).error);
  }catch{warn('操作未确认，请检查连接与任务状态')}
  finally{busy=false;poll()}
}
tabs.forEach(tab=>tab.onclick=()=>{if(tab.dataset.scene!==current.scene)command(tab.dataset.scene)});
$('primary').onclick=()=>command(controls[current.phase][0]);
$('stop').onclick=()=>command('stop');
$('mini').onclick=()=>{
  const popup=window.open('/?mini=1','OpenDex_'+location.port,'popup,width=500,height=594,resizable=yes,scrollbars=yes');
  if(!popup)warn('请允许在本站打开小窗');
};
$('expand').onclick=async()=>{
  try{
    if(document.fullscreenElement)await document.exitFullscreen();
    else await $('screen').requestFullscreen();
  }catch{warn('当前浏览器无法进入全屏模式')}
};
addEventListener('visibilitychange',()=>{if(!document.hidden)poll()});
enable();poll();
