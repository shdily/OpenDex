// Audio-thread endpointing. Neither idle silence nor partial transcripts are commands.
class SentenceCapture extends AudioWorkletProcessor {
  constructor(){
    super();
    this.noise=.002;
    this.clear();
  }
  clear(){
    this.pre=[];this.frames=[];this.warm=0;this.silence=0;this.samples=0;
  }
  process(inputs){
    const channel=inputs[0]?.[0];
    if(!channel)return true;
    let power=0;
    for(const x of channel)power+=x*x;
    const rms=Math.sqrt(power/channel.length);
    const voiced=rms>Math.max(.008,this.noise*3.1);
    if(!this.frames.length){
      if(!voiced)this.noise=.96*this.noise+.04*rms;
      this.pre.push(channel.slice());
      if(this.pre.length>Math.ceil(.22*sampleRate/channel.length))this.pre.shift();
      this.warm=voiced?this.warm+channel.length:0;
      if(this.warm<.032*sampleRate)return true;
      this.frames=this.pre;
      this.samples=this.frames.length*channel.length;
      this.port.postMessage({start:true});
    }else{
      this.frames.push(channel.slice());
      this.samples+=channel.length;
    }
    this.silence=voiced?0:this.silence+channel.length;
    if(this.silence>.4*sampleRate||this.samples>=6*sampleRate){
      if(this.samples>=6*sampleRate){
        this.port.postMessage({tooLong:true});
      }else{
        const pcm=new Int16Array(this.samples);
        let index=0;
        for(const frame of this.frames)for(const x of frame)pcm[index++]=Math.round(Math.max(-1,Math.min(1,x))*32767);
        this.port.postMessage({pcm:pcm.buffer},[pcm.buffer]);
      }
      this.clear();
    }
    return true;
  }
}
registerProcessor('sentence-capture',SentenceCapture);
