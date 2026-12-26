'use strict';
(()=>{
  if(guideOnly)return;
  const talk=$('talk'), continuous=$('continuous'), audible=$('audible'), field=$('utterance');
  const status=$('audioStatus');
  let attempt=null, serial=0, pressed=false, speaking=false;
  const meter=$('meter').getContext('2d');
  const reduced=matchMedia('(prefers-reduced-motion: reduce)');
  function drawMeter(levels){
    meter.clearRect(0,0,176,32);
    for(let i=0;i<22;i++){
      const height=levels?Math.max(3,Math.round(30*levels[i])):3;
      meter.fillStyle=levels?'#65f3d4':'#51667c';
      meter.fillRect(2+i*8,16-height/2,4,height);
    }
  }
  function monitor(a){
    const analyser=a.ctx.createAnalyser();
    analyser.fftSize=512;
    const samples=new Float32Array(analyser.fftSize),levels=new Float32Array(22);
    a.source.connect(analyser).connect(a.node);
    let prev=0;
    const update=now=>{
      if(a!==attempt||!a.node)return;
      if(now-prev>44&&!reduced.matches){
        prev=now;
        analyser.getFloatTimeDomainData(samples);
        let power=0;
        for(const v of samples)power+=v*v;
        levels.copyWithin(0,1);
        levels[21]=Math.min(1,Math.sqrt(power/samples.length)*7);
        drawMeter(levels);
      }
      a.animation=requestAnimationFrame(update);
    };
    a.animation=requestAnimationFrame(update);
  }
  drawMeter(null);
  function syncStrip(){
    $('endAudio').hidden=$('stripMic').hidden=$('fsMic').hidden=!attempt;
    if(!online)return;
    const message=attempt?$('micState').textContent:
      current?.mic==='other'?'另一窗口收音':'麦克风关闭';
    set('stripState',current.percent+'% · '+message);
  }
  const label=value=>{set('micState',value);syncStrip()};
  function show(text,reply){
    $('suggestions').hidden=true;
    $('conversation').hidden=false;
    $('heard').textContent=text?'你 · '+text:'';
    $('answer').textContent=reply;
  }
  function stopSpeech(){
    if(speaking)window.speechSynthesis?.cancel();
    speaking=false;
  }
  function interrupt(){
    serial++;stopSpeech();
    return serial;
  }
  function answer(reply){
    if(!audible.checked||!reply)return;
    const synth=window.speechSynthesis;
    const voice=synth?.getVoices().find(v=>v.localService&&/^zh[-_]/i.test(v.lang));
    if(!voice){warn('没有可确认的本地中文语音，仅显示字幕。');return}
    if(speaking)synth.cancel();
    const utterance=new SpeechSynthesisUtterance(reply);
    utterance.voice=voice;utterance.lang=voice.lang;
    const id=serial;
    utterance.onend=utterance.onerror=()=>{if(id===serial)speaking=false};
    speaking=true;synth.speak(utterance);
  }
  function resetUI(){
    talk.setAttribute('aria-pressed','false');
    talk.closest('.voice').classList.remove('live');
    $('micLabel').textContent=continuous.checked?'开启语音':'按住说话';
    continuous.disabled=false;
    status.textContent=audible.checked?'麦克风关闭 · 本地播报':'麦克风关闭 · 仅字幕';
    label('离线中文');
  }
  function stopMedia(a){
    if(a.animation)cancelAnimationFrame(a.animation);
    drawMeter(null);
    if(a.node){a.node.port.onmessage=null;a.node.disconnect();a.node=null}
    a.source?.disconnect();a.source=null;
    a.stream?.getTracks().forEach(t=>t.stop());a.stream=null;
    if(a.ctx){a.ctx.close().catch(()=>{});a.ctx=null}
  }
  function end(a=attempt, notify=true){
    if(!a||attempt!==a)return;
    attempt=null;interrupt();stopMedia(a);
    clearTimeout(a.flushTimer);
    clearInterval(a.heartbeat);
    if(notify&&a.opened&&online)send('voice',{event:{type:'close'}}).catch(()=>{});
    a.unlock?.();resetUI();
  }
  function error(a,e){
    if(a!==attempt)return;
    end(a);
    const msg={NotAllowedError:'麦克风未授权，可继续输入文字。',NotFoundError:'未找到麦克风。'};
    show('',msg[e.name]||e.message||'语音连接不可用。');
  }
  async function receive(a,data){
    if(a!==attempt)return;
    if(data.invalid){end(a);show('','语句太短或超过六秒，没有执行。');return}
    if(data.start){
      const id=interrupt(),scope=binding();
      label('收音中');
      // Keep the epoch and turn associated with the instant of speech.
      const begin=send('voice',{event:{type:'begin'}},scope).catch(e=>({ok:false,reply:e.message}));
      a.pending={id,scope,begin};return;
    }
    const pending=a.pending;
    a.pending=null;
    if(!pending||pending.id!==serial||!data.pcm){if(a.hold)end(a);return}
    if(a.hold){clearTimeout(a.flushTimer);stopMedia(a)}
    if(a.hold)status.textContent='已停止收音 · 本机识别中';
    label('识别中');
    const {id,scope,begin}=pending;
    const ack=await begin;
    if(a!==attempt||id!==serial)return;
    if(!ack.ok)throw Error(ack.reply);
    const transcript=await api('voice/hear',data.pcm,12000);
    if(a!==attempt||id!==serial)return;
    const result=await send('voice',{event:{type:'final',turn:ack.turn,
      text:transcript.text,confidence:transcript.confidence}},scope);
    if(a!==attempt||id!==serial)return;
    if(a.hold||result.disconnect)end(a);
    else label('正在听');
    show(transcript.text,result.reply);
    poll();
    if(!result.disconnect)answer(result.reply);
  }
  async function open(a){
    if(!navigator.mediaDevices?.getUserMedia||!window.AudioWorkletNode||!navigator.locks)
      throw Error('请使用支持本机音频和窗口互斥的桌面浏览器。');
    a.ctx=new AudioContext({sampleRate:16000});
    await a.ctx.resume();
    if(a!==attempt)return;
    await Promise.all([a.ctx.audioWorklet.addModule('/capture.js'),api('voice/init',{},20000)]);
    if(a!==attempt)return;
    label('等待授权');
    const stream=await navigator.mediaDevices.getUserMedia({
      audio:{channelCount:1,echoCancellation:true,noiseSuppression:true,autoGainControl:true},video:false
    });
    authorized=true;
    if(a!==attempt||a.hold&&!a.previouslyAllowed){
      stream.getTracks().forEach(t=>t.stop());
      if(a===attempt){
        end(a);show('','麦克风已就绪，请重新按住说话。');
      }
      return;
    }
    a.stream=stream;
    const result=await send('voice',{event:{type:'open'}});
    if(a!==attempt){
      if(result.ok&&!attempt)send('voice',{event:{type:'close'}}).catch(()=>{});
      return;
    }
    if(!result.ok)throw Error(result.reply);
    a.opened=true;
    a.heartbeat=setInterval(async()=>{
      if(a!==attempt||a.renewing)return;
      a.renewing=true;
      try{await send('mic_heartbeat')}
      catch{if(a===attempt)poll()}
      finally{a.renewing=false}
    },1000);
    if(a.hold&&!pressed){end(a);return}
    stream.getAudioTracks()[0].onended=()=>end(a);
    a.source=a.ctx.createMediaStreamSource(stream);
    a.node=new AudioWorkletNode(a.ctx,'sentence-capture',{processorOptions:{hold:a.hold}});
    a.node.port.onmessage=e=>receive(a,e.data).catch(err=>error(a,err));
    monitor(a);
    a.node.connect(a.ctx.destination);
    status.textContent=a.hold?'按住收音中，松开提交':'连续对话中 · 点击关闭';
    label('正在听');
  }
  let authorized=false;
  function start(hold){
    if(attempt||!online||!current)return;
    if(!navigator.locks){warn('当前环境无法保证单窗口收音。');return}
    interrupt();
    const a=attempt={hold,previouslyAllowed:authorized};
    status.textContent='正在准备本机识别';
    continuous.disabled=true;
    talk.setAttribute('aria-pressed','true');
    talk.closest('.voice').classList.add('live');
    $('micLabel').textContent=hold?(authorized?'松开提交':'首次授权'):'关闭语音';
    label('准备中');
    navigator.locks.request('opendex-mic',{ifAvailable:true},async lock=>{
      if(a!==attempt)return;
      if(!lock)throw Error('另一个窗口正在听，请先在那里关闭语音。');
      const done=new Promise(resolve=>{a.unlock=resolve});
      await open(a);
      await done;
    }).catch(e=>error(a,e));
  }
  function down(){
    if(continuous.checked||pressed)return;
    pressed=true;start(true);
  }
  function up(){
    pressed=false;
    const a=attempt;
    if(!a?.hold)return;
    if(!a.node){if(a.previouslyAllowed)end(a);return}
    a.stream.getAudioTracks().forEach(t=>{t.enabled=false});
    a.node.port.postMessage('flush');
    a.flushTimer=setTimeout(()=>end(a),900);
  }
  talk.addEventListener('pointerdown',e=>{
    if(!continuous.checked&&e.isPrimary){talk.setPointerCapture(e.pointerId);down()}
  });
  talk.addEventListener('pointerup',e=>{if(e.isPrimary)up()});
  talk.addEventListener('pointercancel',()=>{pressed=false;end()});
  talk.addEventListener('lostpointercapture',()=>{
    if(pressed&&attempt?.hold){pressed=false;end()}
  });
  talk.addEventListener('keydown',e=>{
    if(!continuous.checked&&e.code==='Space'){e.preventDefault();if(!e.repeat)down()}
  });
  talk.addEventListener('keyup',e=>{if(e.code==='Space')up()});
  talk.addEventListener('click',()=>{if(continuous.checked){if(attempt)end();else start(false)}});
  continuous.onchange=resetUI;
  $('endAudio').onclick=$('stripMic').onclick=$('fsMic').onclick=()=>{pressed=false;end()};
  $('dismiss').onclick=()=>{
    $('conversation').hidden=true;
    $('suggestions').hidden=false;
    set('heard','');set('answer','');
    stopSpeech();field.focus({preventScroll:true});
  };
  field.addEventListener('input',()=>{$('send').disabled=!online||!field.value.trim()});
  audible.onchange=()=>{
    if(!audible.checked)stopSpeech();
    else window.speechSynthesis?.getVoices();
    if(!attempt)resetUI();
  };
  $('ask').onsubmit=async e=>{
    e.preventDefault();
    const text=field.value.trim();
    if(!text||!current||!online)return;
    if(attempt?.hold)end();
    field.value='';
    $('send').disabled=true;
    const id=interrupt();
    try{
      const data=await send('say',{text});
      if(id!==serial)return;
      if(data.disconnect)end();
      show(text,data.reply);poll();
      if(!data.disconnect)answer(data.reply);
    }catch(err){if(id===serial)warn(err.message)}
  };
  addEventListener('blur',()=>{
    pressed=false;
    if(attempt?.hold&&attempt.previouslyAllowed&&attempt.stream)end();
  });
  addEventListener('pagehide',()=>{end();interrupt()});
  document.addEventListener('stoprequested',()=>{
    if(attempt?.hold)end();
    interrupt();
    if(attempt?.opened)label('正在听');
  });
  document.addEventListener('disconnected',()=>{end();interrupt()});
  document.addEventListener('session',({detail:{old,state}})=>{
    if(!attempt&&state.mic==='other')status.textContent='另一窗口正在听';
    else if(!attempt&&old?.mic==='other')resetUI();
    if(attempt?.opened&&state.mic==='mine')attempt.confirmed=true;
    if(attempt?.opened&&state.mic==='other')end(attempt,false);
    if(attempt?.confirmed&&state.mic==='off')end(attempt,false);
    syncStrip();
    if(!old||old.phase===state.phase||attempt?.pending)return;
    if(['completed','isolated','failed','stopped'].includes(state.phase)&&audible.checked)answer(state.detail);
  });
})();
