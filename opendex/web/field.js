/* One coordinate system for the local target, read-only plan and event inspection.
   No input listeners, clock, storage, permissions or transport in this renderer. */
'use strict';
window.DexField = (() => {
  const pads = [
    {x:235, y:362, r:124, label:'移动', ink:'#59f5d4'},
    {x:725, y:362, r:124, label:'瞄准', ink:'#78afff'},
    {x:235, y:117, r:40, label:'蓄力', ink:'#ffc175'},
    {x:725, y:117, r:40, label:'闪避', ink:'#cc9aff'}
  ];
  const tau = Math.PI * 2;
  const mono = 'ui-monospace, "SFMono-Regular", Consolas, monospace';
  const sans = '"Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif';
  const icons = [
    'M0-15 6-8M0-15-6-8M0 15 6 8M0 15-6 8M-15 0-8 6M-15 0-8-6M15 0 8 6M15 0 8-6',
    'M-15 0h7M8 0h7M0-15v7M0 8v7M0-11a11 11 0 1 0 .01 0M-1 0h2',
    'M4-17-12 2H0L-3 17 13-3H1Z',
    'M-12-12 0 0-12 12M2-12 14 0 2 12'
  ].map(d=>new Path2D(d));
  const up = new Path2D('M0 13V-13M-10-3 0-13 10-3');

  function create(canvas){
    const base=document.createElement('canvas');
    base.width=canvas.width=960;
    base.height=canvas.height=600;
    let g=base.getContext('2d',{alpha:false});
    const disk=(x,y,r,fill,edge,width=1)=>{
      g.beginPath();g.arc(x,y,r,0,tau);
      if(fill){g.fillStyle=fill;g.fill()}
      if(edge){g.strokeStyle=edge;g.lineWidth=width;g.stroke()}
    };
    function line(x,y,X,Y,ink,width=1){
      g.beginPath();g.moveTo(x,y);g.lineTo(X,Y);
      g.lineWidth=width;g.strokeStyle=ink;g.stroke();
    }
    function label(str,x,y,ink,size=16,face=mono,align='center',weight=600){
      g.textAlign=align;g.textBaseline='middle';g.font=weight+' '+size+'px '+face;
      g.fillStyle=ink;g.fillText(str,x,y);
    }
    function halo(x,y,r,ink,alpha){
      const gradient=g.createRadialGradient(x,y,0,x,y,r);
      gradient.addColorStop(0,ink+alpha);gradient.addColorStop(1,ink+'00');
      g.fillStyle=gradient;g.fillRect(x-r,y-r,r*2,r*2);
    }
    function arc(x,y,r,from,to,ink,w){
      g.strokeStyle=ink;g.lineWidth=w;
      g.beginPath();g.arc(x,y,r,from*tau,to*tau);g.stroke();
    }
    function ticks(x,y,r,ink){
      for(let n=0;n<100;n++){
        const a=n*tau/100, major=n%5===0, t=major?10:5;
        line(x+(r-t)*Math.cos(a),y+(r-t)*Math.sin(a),
             x+r*Math.cos(a),y+r*Math.sin(a),ink+(major?'ad':'50'),major?2:1.45);
      }
    }
    function surface(){
      const bg=g.createLinearGradient(0,0,0,600);
      bg.addColorStop(0,'#0b1722');bg.addColorStop(.6,'#0c1720');bg.addColorStop(1,'#09111a');
      g.fillStyle=bg;g.fillRect(0,0,960,600);
      halo(480,-40,575,'#348dad','1f');
      // The dot raster, cross marks and 100 divisions are baked once.
      for(let x=0;x<=960;x+=20)for(let y=0;y<=600;y+=20){
        if(x%100===80&&y%100===0){
          line(x-4,y+.5,x+4,y+.5,'#7299ab44');
          line(x+.5,y-4,x+.5,y+4,'#7299ab44');
        }else{g.fillStyle='#86b0c72c';g.fillRect(x,y,1.45,1.45)}
      }
      for(let i=0;i<4;i++){
        const x=i%2?936:24,y=i<2?24:576;
        line(x,y,x+(i%2?-20:20),y,'#7698ab99',2);
        line(x,y,x,y+(i<2?20:-20),'#7698ab99',2);
      }
      g.save();g.setLineDash([3,7]);
      line(480,38,480,218,'#8bb1c866');line(480,406,480,559,'#8bb1c866');g.restore();
      for(const y of [56,208,416,545])disk(480,y,3,'#7090a1');
      for(let i=0;i<2;i++){
        const {x,y,r,ink}=pads[i];
        halo(x,y,282,ink,'20');
        // Traces connect the two pairs to the centre of the board.
        g.save();g.translate(480,0);if(!i)g.scale(-1,1);
        const path=new Path2D('M22 110H83L118 75H166L183 92 M33 117H87L120 84H161L178 101 M22 463H76L117 504H139');
        g.strokeStyle=ink+'38';g.lineWidth=1.2;g.stroke(path);
        disk(22,110,3,ink+'99');disk(22,463,3,ink+'99');
        g.restore();
        disk(x,y,r+21,'#07111a','#405563',1.1);
        disk(x,y,r+16,'#101e2a','#05101a',4);
        for(let k=0;k<4;k++)arc(x,y,r+17,.022+k/4,.228+k/4,ink+'8f',2);
        const bed=g.createRadialGradient(x,y-10,15,x,y,r+10);
        bed.addColorStop(0,'#142639');bed.addColorStop(.82,'#0d1b28');bed.addColorStop(1,'#07121a');
        disk(x,y,r+10,bed,ink+'49');
        halo(x,y-22,142,ink,'1c');
        ticks(x,y,r+5,ink);
        for(const radius of [109,84,59])disk(x,y,radius,null,ink+'3d');
        line(x-110,y,x+110,y,ink+'42');line(x,y-110,x,y+110,ink+'42');
        for(let k=0;k<4;k++){
          g.save();g.translate(x,y);g.rotate(k*tau/4);
          g.fillStyle=ink;g.beginPath();g.moveTo(-5,-116);g.lineTo(5,-116);g.lineTo(0,-108);g.fill();
          g.restore();
        }
        label('F'+(i+1),x-25,544,ink,19,mono,'right');
        label(pads[i].label,x-10,543,'#e2edf8',22,sans,'left');
      }
      label('活动触点',480,252,'#b3c8d9',19,sans,'center',500);
      label('TOUCH',470,45,'#8da6b6',14,mono,'right');
      label('FIELD',491,45,'#8da6b6',14,mono,'left');
      for(let i=2;i<4;i++){
        const {x,y,ink,r}=pads[i];
        halo(x,y,90,ink,'1c');
        disk(x,y,r+10,'#09131e',ink+'65');
        disk(x,y,r+5,ink+'0f',ink+'43');
        for(let n=0;n<4;n++)arc(x,y,r+5,n/4+.035,n/4+.215,ink+'ae',2);
      }
    }
    function key(x,y,ink,i,on,lifted){
      const r=i<2?38:36;
      if(on)halo(x,y,78,ink,'70');
      disk(x,y+5,r+2,'#030910aa');
      const cap=g.createLinearGradient(x,y-r,x,y+r);
      cap.addColorStop(0,on?'#f4ffff':'#334455');
      cap.addColorStop(.36,on?ink:'#1c3041');
      cap.addColorStop(1,on?ink+'bc':'#142031');
      disk(x,y,r,cap,on?'#e8fffe':ink+'aa',1.8);
      disk(x,y,r-5,on?ink:ink+'0c',on?'#ffffff99':ink+'44');
      if(lifted){
        g.save();g.setLineDash([4,5]);disk(x,y,r-2,'#0c1723',ink,1.8);g.restore();
      }
      g.save();g.translate(x,y);g.strokeStyle=on?'#0c1d2a':ink;
      g.lineJoin='round';g.lineCap='round';g.lineWidth=2.7;
      g.stroke(lifted?up:icons[i]);g.restore();
    }
    surface();
    g=canvas.getContext('2d',{alpha:false});
    return function paint(points,paths=[],lifted=[],caption=''){
      g.drawImage(base,0,0);
      const count=points.filter(Boolean).length;
      label(String(count),478,317,count?'#ecfffb':'#c0d8e9',69,mono,'right',500);
      label('/4',484,326,'#7895a8',27,mono,'left');
      for(let i=0;i<4;i++){
        const {x,y,ink,label:name}=pads[i], point=points[i], trail=paths[i]||[];
        const released=lifted.includes(i)&&!point;
        const on=!!point;
        const [X,Y]=point||[x,y];
        const xTick=450+i*20;
        line(xTick-6,378,xTick+6,378,on?ink:'#314859',5);
        if(i>1){
          const left=i===2, side=left?'right':'left';
          const tx=x+(left?-70:70);
          label('F'+(i+1),tx,y-15,ink,18,mono,side);
          label(released?'已抬起':name,tx,y+14,released?ink:'#deedfa',21,sans,side);
        }
        if(on&&i<2){
          arc(x,y,141,-.5,.5,ink+'9a',3);
          disk(x,y,8,ink+'67',ink,2);
          line(x,y,X,Y,ink+'ab',4);
          g.save();g.lineCap='round';
          for(let n=1;n<trail.length;n++){
            g.globalAlpha=.14+.85*n/trail.length;
            line(...trail[n-1],...trail[n],ink,4);
          }
          g.restore();
        }
        key(X,Y,ink,i,on,i>1&&released);
      }
      if(caption)label(caption,480,551,'#93aebe',15);
    };
  }
  return {pads,create};
})();
