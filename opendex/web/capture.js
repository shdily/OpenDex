// In-memory mono PCM. No output is written to the speakers.
class SentenceCapture extends AudioWorkletProcessor {
  constructor(options){
    super();
    this.hold=options.processorOptions.hold;
    this.muted=false;
    this.noise=.002;
    this.clear();
    this.port.onmessage=e=>{
      if(e.data==='flush' && this.hold && !this.muted){
        this.muted=true;
        this.finish();
      }
    };
  }
  clear(){this.pre=[];this.frames=[];this.warm=0;this.quiet=0;this.samples=0}
  finish(){
    if(this.samples<.1*sampleRate||this.samples>=6*sampleRate){
      this.port.postMessage({invalid:true});
    }else{
      const pcm=new Int16Array(this.samples);
      let i=0;
      for(const buf of this.frames)for(const x of buf)pcm[i++]=Math.round(Math.max(-1,Math.min(1,x))*32767);
      this.port.postMessage({pcm:pcm.buffer},[pcm.buffer]);
    }
    this.clear();
  }
  process(inputs){
    const channel=inputs[0]?.[0];
    if(!channel||this.muted)return true;
    let energy=0;
    for(const x of channel)energy+=x*x;
    const rms=Math.sqrt(energy/channel.length);
    const voiced=rms>Math.max(.008,this.noise*3.1);
    if(!this.frames.length){
      if(!voiced)this.noise=.96*this.noise+.04*rms;
      this.pre.push(channel.slice());
      if(this.pre.length>Math.ceil(.22*sampleRate/channel.length))this.pre.shift();
      this.warm=voiced?this.warm+channel.length:0;
      if(!this.hold&&this.warm<.032*sampleRate)return true;
      this.frames=this.pre;this.samples=this.frames.length*channel.length;
      this.port.postMessage({start:true});
    }else{
      this.frames.push(channel.slice());this.samples+=channel.length;
    }
    this.quiet=voiced?0:this.quiet+channel.length;
    if(this.samples>=6*sampleRate){
      // Never dispatch the tail of a sentence whose negation may have been cut.
      this.muted=true;this.finish();
    }else if(!this.hold&&this.quiet>.4*sampleRate)this.finish();
    return true;
  }
}
registerProcessor('sentence-capture',SentenceCapture);
