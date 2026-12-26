// UI owns the microphone. The worker never asks Windows for an input device.
(()=>{
  const talk=$('talk'), field=$('utterance'), voice=talk.closest('.voice');
  let stream,ctx,source,node,playing,unlock,hearing=false;
  let generation=0, turn=0, recording=null;
  const live=()=>!!stream&&!!node;
  const label=text=>{$('micState').textContent=text};
  function show(heard,answer){
    $('conversation').hidden=false;
    $('heard').textContent=heard?'你 · '+heard:'';
    $('answer').textContent=answer;
  }
  async function post(path,body){
    const pcm=body instanceof ArrayBuffer;
    const result=await fetch('/api/'+path,{
      method:'POST',headers:{'Content-Type':pcm?'application/octet-stream':'application/json'},
      body:pcm?body:JSON.stringify(body),signal:AbortSignal.timeout(12000)
    });
    const data=await result.json();
    if(!result.ok)throw Error(data.error||'指令没有被受理');
    return data;
  }
  function interrupt(){
    turn++;
    if(playing){playing.onended=null;playing.stop();playing=null}
    return turn;
  }
  function disconnect(){
    generation++;hearing=false;recording=null;interrupt();
    if(node){node.port.onmessage=null;node.disconnect();node=null}
    source?.disconnect();source=null;
    stream?.getTracks().forEach(t=>t.stop());stream=null;
    if(ctx)ctx.close().catch(()=>{});ctx=null;
    if(unlock)unlock();unlock=null;
    talk.setAttribute('aria-pressed','false');
    $('micLabel').textContent='语音指挥';
    voice.classList.remove('live');
    label('离线中文');
  }
  async function speak(text,id){
    if(!live()||id!==turn)return;
    label('准备回答');
    try{
      const {wav}=await post('voice/speak',{text});
      if(!live()||id!==turn)return;
      const bytes=Uint8Array.from(atob(wav),c=>c.charCodeAt(0));
      const buffer=await ctx.decodeAudioData(bytes.buffer);
      if(!live()||id!==turn)return;
      playing=ctx.createBufferSource();
      playing.buffer=buffer;
      playing.connect(ctx.destination);
      playing.onended=()=>{if(id===turn){playing=null;label('正在听')}};
      playing.start();label('回答中');
    }catch{
      if(id===turn){label('正在听');warn('无法播报，请查看文字回复')}
    }
  }
  async function ask(text,epoch,id){
    if(id!==turn)return;
    try{
      const data=await post('dialogue',{text,epoch});
      if(id!==turn)return;
      show(text,data.reply);
      if(data.disconnect){disconnect();return}
      poll();
      await speak(data.reply,id);
    }catch{
      if(id===turn){show(text,'指令未确认，请检查本机服务。');label(live()?'正在听':'离线中文')}
    }
  }
  async function onFrame({data}){
    if(!live())return;
    if(data.start){
      recording={id:interrupt(),epoch:current?.epoch};
      hearing=true;label('收音中');
      return;
    }
    hearing=false;
    const pending=recording;
    recording=null;
    if(!pending||pending.id!==turn)return;
    if(data.tooLong){label('正在听');show('','指令太长，请每次只说一个短句。');return}
    label('识别中');
    try{
      const {text}=await post('voice/hear',data.pcm);
      if(pending.id===turn)await ask(text,pending.epoch,pending.id);
    }catch(e){
      if(pending.id===turn){disconnect();show('','语音已断开。'+e.message)}
    }
  }
  async function connect(token){
    const owned=new Promise(resolve=>{unlock=resolve});
    voice.classList.add('live');
    talk.setAttribute('aria-pressed','true');
    $('micLabel').textContent='关闭语音';
    label('准备中');
    try{
      if(!navigator.mediaDevices?.getUserMedia||!window.AudioWorkletNode)throw Error('请用本机 Edge 或 Chrome 打开');
      ctx=new AudioContext({sampleRate:16000});
      await ctx.resume();
      if(token!==generation)return;
      await Promise.all([ctx.audioWorklet.addModule('/capture.js'),post('voice/init',{})]);
      if(token!==generation)return;
      label('等待授权');
      const input=await navigator.mediaDevices.getUserMedia({
        audio:{channelCount:1,echoCancellation:true,noiseSuppression:true,autoGainControl:true},video:false
      });
      if(token!==generation){input.getTracks().forEach(t=>t.stop());return}
      stream=input;
      input.getAudioTracks()[0].onended=()=>{if(token===generation)disconnect()};
      source=ctx.createMediaStreamSource(input);
      node=new AudioWorkletNode(ctx,'sentence-capture');
      node.port.onmessage=onFrame;
      // The worklet only posts captured data and leaves its output buffer silent.
      source.connect(node).connect(ctx.destination);
      label('正在听');
      show('','本机中文识别已开启。可以说“开始四指测试”，说话可打断播报。');
      await owned;
    }catch(e){
      if(token!==generation)return;
      disconnect();
      const message=({NotAllowedError:'麦克风未授权，可继续输入文字。',NotFoundError:'没有检测到麦克风，可继续输入文字。'})[e.name];
      show('',message||'语音无法启动。'+e.message);
    }
  }
  talk.onclick=()=>{
    if(unlock){disconnect();show('','语音已关闭。');return}
    if(!online||!current){warn('请等待本机服务连接');return}
    if(!navigator.locks){warn('当前浏览器不支持语音会话锁，请使用新版 Edge 或 Chrome');return}
    const token=++generation;
    navigator.locks.request('opendex-speech',{ifAvailable:true},lock=>{
      if(!lock){warn('另一个窗口正在听，请先在那里关闭语音');return}
      if(token===generation)return connect(token);
    });
  };
  $('ask').onsubmit=e=>{
    e.preventDefault();
    const text=field.value.trim();
    if(!text||!current||!online)return;
    field.value='';
    ask(text,current.epoch,interrupt());
  };
  let seenPhase;
  new MutationObserver(()=>{
    if(!online&&unlock){disconnect();return}
    if(!current||seenPhase===current.phase)return;
    seenPhase=current.phase;
    if(live()&&!hearing&&['completed','failed','stopped'].includes(current.phase)){
      const summary=({completed:'任务已完成。',stopped:'任务已停止。',failed:'任务执行失败。'})[current.phase];
      const report=current.phase==='completed'?summary+current.detail:summary;
      show('',report);
      speak(report,interrupt());
    }
  }).observe(document.body,{attributes:true,attributeFilter:['data-phase','class']});
  addEventListener('pagehide',disconnect);
})();
