/* Read-only inspector. A replay is a projection of observed points, not a command.
   The file viewer uses a separate, explicitly labelled five-keyframe illustration. */
'use strict';
window.DexInspector = function({$,guideOnly,api,warn,refresh,title,steps}){
  const stage=$('stage'), canvas=$('drawing'), range=$('scrub');
  const historyBox=$('history'), drawer=$('drawer');
  const fmt=ms=>(ms/1000).toFixed(2);
  const names=['移动','瞄准','蓄力','闪避'];
  const release=1000, duration=1600;
  const marks=[0,400,release,1400,duration];
  const captions=[
    'F1、F2 分别按住移动与瞄准摇杆。','按下 F3 蓄力和 F4 闪避，保持双摇杆移动。',
    '只抬起 F3，检查 F1、F2 和 F4 是否连续。','抬起 F4，回查两个摇杆的移动事件。','松开双摇杆，核对剩余触点。'
  ];
  // Diagram data, never attached to the live state or returned as evidence.
  const diagram=[
    [[235,362],[725,362],null,null],
    [[295,322],[785,402],[235,117],[725,117]],
    [[295,332],[774,334],null,[725,117]],
    [[295,332],[788,401],null,null],
    [null,null,null,null]
  ];
  const phrases=[
    ['现在到哪了','查询当前步骤和进度，不改变任务。'],
    ['查看回执','显示最近一条回执及其任务编号。'],
    ['左摇杆断了吗','查找触点连续性回执。角色速度需要游戏另外提供。'],
    ['如果我说停止会怎么样','这是一句提问，不会结束当前任务。'],
    ['开始四指测试','从双摇杆开始，单独释放第三指。'],
    ['开始填写工单','填写内置工单并读回三个字段。'],
    ['暂停一下','暂停会释放输入。继续时从场景起点重建。'],
    ['继续任务','重建内置页面，之前的手动修改会丢失。'],
    ['慢一半，只重测第三指','半速重建四指配合，检查第三指释放。'],
    ['停止任务','撤回输入权并等待清理确认。'],
    ['关闭语音','结束收音，任务继续。']
  ];
  let paint=null, live=null, record=null, pending=0, connected=false, openPane='';
  let signature='', restoreFocus=null;
  let scene='touch', index=2, speed=1, sheet=null;
  function element(tag,text,cls){
    const node=document.createElement(tag);
    if(cls)node.className=cls;
    if(text!==undefined)node.textContent=text;
    return node;
  }
  function showDrawer(pane,trigger){
    // A late response must not reopen an inspector the reader already dismissed.
    pending++;
    openPane=pane;
    drawer.hidden=!pane;
    $('mission').hidden=!!pane;
    $('guide').hidden=pane!=='guide';
    historyBox.hidden=pane!=='history';
    $('proof').setAttribute('aria-expanded',String(pane==='history'));
    $('guideButton').setAttribute('aria-expanded',String(pane==='guide'));
    if(pane){
      restoreFocus=trigger;
      $('drawerTitle').textContent=pane==='guide'?'指令速查':'任务回执';
      $(pane).scrollTop=0;
      $('drawerTitle').focus({preventScroll:true});
      drawer.scrollIntoView({block:'nearest'});
    }else if(restoreFocus){
      restoreFocus.focus({preventScroll:true});
      restoreFocus=null;
    }
  }
  for(const [button,pane] of [['guideButton','guide'],['proof','history']]){
    $(button).onclick=()=>showDrawer(openPane===pane?'':pane,$(button));
  }
  $('closeDrawer').onclick=()=>showDrawer('');
  drawer.addEventListener('keydown',e=>{
    if(e.key==='Escape'){e.preventDefault();showDrawer('')}
  });
  const guide=$('guide');
  guide.append(element('p',guideOnly?'这里列出部分短句的含义。选择一句查看说明。':
    '选择一句填入输入框，按发送键才会提交。也可以直接说出这些中文短句。','hint'));
  for(const [phrase,meaning] of phrases){
    const b=element('button'),desc=element('span');
    desc.append(element('b',phrase),meaning);
    b.append(desc,element('span','↗'));
    b.onclick=()=>{
      showDrawer('');
      if(guideOnly){
        $('explanation').textContent='「'+phrase+'」'+meaning;
        $('examples').scrollIntoView({block:'nearest'});
      }else fill(phrase);
    };
    guide.append(b);
  }
  function fill(phrase){
    if(guideOnly)return;
    const field=$('utterance');
    field.value=phrase;
    field.dispatchEvent(new Event('input'));
    field.focus();
  }
  document.querySelectorAll('[data-fill]').forEach(b=>b.onclick=()=>fill(b.dataset.fill));
  function draw(points,paths,raised,caption){
    if(!paint)paint=DexField.create(canvas);
    paint(points,paths,raised,caption);
    canvas.hidden=false;
    const roles=names.filter((_,i)=>points[i]);
    canvas.setAttribute('aria-label',caption+'，'+(roles.length?'按住'+roles.join('、'):'没有活动触点'));
  }
  function chart(ms,factor,kind,hint){
    const length=duration/factor, track=range.parentElement;
    $('tapeTitle').textContent=kind;
    $('atTime').textContent=ms==null?'—':fmt(ms);
    $('maxTime').textContent='/ '+fmt(length)+' s';
    $('tapeHint').textContent=hint;
    $('cursorLine').hidden=ms==null;
    track.style.setProperty('--clock',((ms??0)/length)*100+'%');
    if(track.dataset.factor!==String(factor)){
      track.dataset.factor=String(factor);
      track.querySelectorAll('.axis span').forEach((node,i)=>{
        node.textContent=i===0?'0':(marks[i]/1000/factor).toFixed(1)+(i===4?' s':'');
      });
    }
    if(!range.hidden)range.setAttribute('aria-valuetext',ms+' 毫秒');
  }
  function liveChart(){
    if(!live||record||guideOnly)return;
    const touch=live.scene==='touch';
    $('timeline').hidden=!touch;
    $('deskFoot').hidden=touch;
    if(touch){
      chart(live.touch_ms,live.speed,'触控计划','第 '+(1/live.speed)+' 秒抬起第三指');
    }else{
      const saved=live.phase==='completed'&&live.evidence.some(e=>e.event==='desk.saved'&&e.epoch===live.epoch);
      $('deskFoot').querySelectorAll('.fields span').forEach(n=>n.classList.toggle('ok',saved));
      $('deskFoot').querySelector('.tape-label').lastChild.textContent=saved?' 字段已核对':' 核对字段';
    }
  }
  function renderRecord(){
    const sample=record.samples[index];
    const paths=names.map((_,i)=>record.samples.slice(Math.max(0,index-27),index+1)
      .map(s=>s.positions[i]).filter(Boolean));
    const raised=sample.ms>=record.release_ms&&sample.positions[0]?[2]:[];
    if(raised.length&&!sample.positions[3])raised.push(3);
    draw(sample.positions,paths,raised,'E'+record.id+' · '+sample.ms+' ms');
    chart(sample.ms,record.speed,'触点回看','拖动时序 · 方向键逐帧');
    const ids=sample.ids.map((p,i)=>'F'+(i+1)+' '+(p==null?'—':'#'+p));
    $('pointers').replaceChildren(...ids.map((id,i)=>element('span',id,sample.ids[i]==null?'absent':'')));
    range.setAttribute('aria-valuetext','回执 E'+record.id+'，'+sample.ms+' 毫秒，'+ids.join('，'));
    $('earlier').disabled=index===0;
    $('later').disabled=index===record.samples.length-1;
  }
  function selectSample(next){
    if(!record||next<0||next>=record.samples.length)return;
    index=next;
    range.value=String(index);
    renderRecord();
  }
  $('earlier').onclick=()=>selectSample(index-1);
  $('later').onclick=()=>selectSample(index+1);
  $('locate').onclick=()=>{
    if(record)selectSample(record.samples.findIndex(s=>s.ms===record.release_ms));
  };
  async function inspect(id){
    const ticket=++pending;
    if(!connected||live.manual||live.phase==='transferring')return;
    try{
      const data=await api('trace?id='+encodeURIComponent(id));
      if(ticket!==pending||!connected||live.manual||live.phase==='transferring')return;
      if(!live.traces.includes(id))throw Error('回执已过期，请选择其他记录。');
      if(data.id!==id||!data.samples.length)throw Error('这条回执没有可回看的数据。');
      record=data;
      index=data.samples.findIndex(s=>s.ms===data.release_ms);
      if(index<0)throw Error('未找到释放节点。');
      stage.classList.add('inspecting');
      $('screenTitle').textContent='事件重绘 · E'+id;
      $('returnLive').hidden=false;
      $('timeline').hidden=false;
      $('deskFoot').hidden=true;
      $('detailTrace').hidden=$('liveTag').hidden=false;
      $('traceOrigin').textContent='E'+id+' · T'+record.task+' / 第 '+record.epoch+' 代 · '+record.speed+'×';
      range.hidden=false;
      range.max=String(data.samples.length-1);
      range.value=String(index);
      const last=data.samples.at(-1).ms, covered=last*data.speed/duration;
      range.style.width='calc('+covered*100+'% + 14px)';
      $('unsampled').hidden=$('traceEnd').hidden=covered>=1;
      $('unsampled').style.left=covered*100+'%';
      $('traceEnd').textContent=fmt(last)+' s 后无采样';
      renderRecord();
      refresh();
      showDrawer('');
      range.focus({preventScroll:true});
      stage.scrollIntoView({block:'nearest'});
    }catch(e){
      if(ticket===pending){leave();warn(e.message)}
    }
  }
  function leave(){
    pending++;
    if(!record)return;
    record=null;
    stage.classList.remove('inspecting');
    $('liveTag').hidden=$('unsampled').hidden=true;
    $('returnLive').hidden=$('detailTrace').hidden=range.hidden=canvas.hidden=true;
    $('screenTitle').textContent='独立浏览器';
    liveChart();refresh();
  }
  $('returnLive').onclick=()=>{leave();$('proof').focus({preventScroll:true})};
  stage.addEventListener('keydown',e=>{
    if(e.key==='Escape'&&record&&!document.fullscreenElement) $('returnLive').click();
  });
  function historyList(){
    const key=[live.epoch,live.manual,live.phase==='transferring',connected,
               live.evidence.at(-1)?.id,live.traces.join('/')].join(':');
    if(key===signature)return;
    signature=key;
    const active=document.activeElement?.dataset?.record;
    const items=live.evidence.slice().reverse();
    $('count').textContent=items.length;
    $('count').classList.toggle('fresh',items.some(e=>e.epoch===live.epoch));
    historyBox.replaceChildren(element('p','最近 16 条事件。可回看最近 4 段四指记录。仅此服务内存可用。','hint'));
    if(!items.length)historyBox.append(element('p','还没有回执。完成一轮四指协作后，在这里逐帧查看第三指抬起时的触点。','empty'));
    for(const e of items){
      const row=element('article',undefined,'record');
      row.dataset.type=e.event;
      const head=element('div',undefined,'row');
      const kind=({'desk.saved':'工单已核对','touch.continuity':'触点连续',error:'未获验证'})[e.event]||'事件';
      head.append(element('b','E'+e.id+' · '+kind),element('span',
        (e.epoch===live.epoch&&connected?'本轮':'历史')+' · T'+e.task+' / G'+e.epoch));
      row.append(head,element('p',e.summary));
      if(e.retained){
        row.append(element('div','抬起 #'+e.released+'　保留 #'+e.retained.join(' / #'),'pointers'));
      }
      const when=e.at_ms!=null?e.speed+'× · 释放节点 '+e.at_ms+' ms':'会话 +'+fmt(e.observed_ms)+' s';
      row.append(element('small',when));
      if(live.traces.includes(e.id)){
        const open=element('button',live.manual?'交还后可回看':'查看触点轨迹  ↗');
        open.disabled=!connected||live.manual||live.phase==='transferring';
        open.dataset.record=String(e.id);
        open.onclick=()=>inspect(e.id);
        row.append(open);
      }
      historyBox.append(row);
    }
    if(active)historyBox.querySelector('[data-record="'+active+'"]')?.focus({preventScroll:true});
  }
  function update(state,isOnline){
    live=state;connected=isOnline;
    if(!state||guideOnly)return;
    if(!connected||state.manual||state.phase==='transferring')leave();
    if(record&&!state.traces.includes(record.id))leave();
    historyList();liveChart();
    const suggestion=$('suggestions').lastElementChild;
    const text=state.scene==='touch'?'左摇杆断了吗':'查看回执';
    suggestion.textContent=suggestion.dataset.fill=text;
  }

  range.oninput=()=>{
    if(record)selectSample(Number(range.value));
    else if(guideOnly){
      const t=Number(range.value);
      const nearest=marks.reduce((best,ms,i)=>Math.abs(ms-t)<Math.abs(marks[best]-t)?i:best,0);
      if(nearest!==index){index=nearest;showPlan(false)}
    }
  };
  range.addEventListener('keydown',e=>{
    if(!guideOnly)return;
    const delta=({ArrowLeft:-1,ArrowDown:-1,ArrowRight:1,ArrowUp:1})[e.key];
    if(delta){
      e.preventDefault();
      index=Math.max(0,Math.min(index+delta,marks.length-1));showPlan();
    }
  });
  range.addEventListener('change',()=>{if(guideOnly)showPlan()});
  function showSheet(){
    const target='../scenes/desk.html#'+['high','note','check','save'][index];
    $('deskFoot').querySelectorAll('.fields span').forEach((node,i)=>{
      node.classList.toggle('focus',i===index||index===3);
    });
    if(sheet){
      if(sheet.getAttribute('src')!==target)sheet.src=target;
      return;
    }
    sheet=document.createElement('iframe');
    sheet.id='deskSheet';
    sheet.title='Relay 工单版式 · 只读';
    sheet.setAttribute('sandbox','allow-scripts');
    sheet.inert=true;
    sheet.src=target;
    const screen=$('screen');
    screen.append(sheet);
    const resize=()=>{
      const scale=Math.min(screen.clientWidth/960,screen.clientHeight/600);
      sheet.style.transform='scale('+scale+') translate(-50%,-50%)';
    };
    new ResizeObserver(resize).observe(screen);
    resize();
  }
  function showPlan(snap=true){
    const touch=scene==='touch';
    $('loading').hidden=true;
    $('owner').querySelector('span').textContent='图解 · 只读';
    $('screenTitle').textContent=touch?'触控图解':'工单版式';
    $('timeline').hidden=!touch;
    $('deskFoot').hidden=touch;
    $('planSpeed').hidden=!touch;
    $('planSpeed').lastChild.textContent=speed===1?' 切到半速':' 切到常速';
    const n=touch?marks.length:4;
    const pos=(touch?marks[index]/duration:index/3);
    const step=index;
    title(scene);
    steps(scene,step,speed,touch?'plan':'sheet');
    $('prev').disabled=index===0;
    $('next').firstChild.textContent=index===n-1?'回到起点 ':'下一步 ';
    $('liveName').textContent=touch?'四指协作':'键鼠工单';
    $('livePhase').textContent='节点 '+(index+1)+' / '+n;
    $('detail').textContent=touch?captions[index]:[
      '选择高优先级。示例表单只展示布局，不发送输入。',
      '写下重现问题的动作和预期结果。','勾选同步给输入测试组。','读取页面保存的三个字段，逐项比对。'
    ][index];
    $('progress').value=Math.round(pos*100);
    $('percent').textContent=touch?fmt(marks[index]/speed)+' s':(step+1)+' / 4';
    $('speed').textContent=touch?speed.toFixed(1)+'×':'DX-128';
    $('progressLabel').textContent=touch?'计划节点':'流程节点';
    document.querySelector('.eyebrow').textContent=touch?'TOUCH  /  01':'DESK  /  02';
    if(sheet)sheet.hidden=touch;
    canvas.hidden=!touch;
    if(touch){
      range.hidden=false;
      range.max=String(duration);
      if(snap)range.value=String(marks[index]);
      const paths=names.map((_,i)=>diagram.slice(0,index+1).map(p=>p[i]).filter(Boolean));
      const raised=index===2?[2]:index===3?[2,3]:[];
      draw(diagram[index],paths,raised,'PLAN · '+marks[index]/speed+' ms');
      chart(marks[index]/speed,speed,'动作计划','拖动选择关键节点');
    }else showSheet();
  }
  function startGuide(){
    document.body.classList.add('blueprint');
    document.title='OpenDex · 离线图解';
    range.setAttribute('aria-label','选择动作计划节点');
    $('connection').textContent='离线图解';
    $('phase').textContent='计划示意';
    $('micState').textContent='指令示例';
    $('examples').hidden=$('planActions').hidden=false;
    $('privacy').textContent='仅供阅读，不收音、不执行任务。实际工作台需使用本机服务生成的私有链接。';
    document.querySelectorAll('[data-scene]').forEach(button=>{
      button.disabled=false;
      button.onclick=()=>{
        if(scene===button.dataset.scene)return;
        scene=button.dataset.scene;
        index=scene==='touch'?2:0;
        showDrawer('');showPlan();
      };
    });
    document.querySelectorAll('#examples button').forEach((b,i)=>b.onclick=()=>{
      $('explanation').textContent=phrases[2+i][1];
    });
    $('prev').onclick=()=>{if(index>0)index--;showPlan()};
    $('next').onclick=()=>{index=(index+1)%(scene==='touch'?5:4);showPlan()};
    $('planSpeed').onclick=()=>{speed=speed===1 ? .5 : 1;showPlan()};
    showPlan();
  }
  return {update,startGuide,leave,get reviewing(){return !!record}};
};
