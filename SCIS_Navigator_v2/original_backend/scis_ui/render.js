/* Orthographic renderer. The illustrative facades are separate from survey coordinates.
   All floor plans, route positions and floor changes use the supplied graph. */
const CampusView = (() => {
  const canvas = document.getElementById('model'); let ctx = canvas.getContext('2d')
  const markerBox = document.getElementById('markers')
  const palette = {
    A:['#079777','#daf3e9','#acdfcf','#087961'],
    B:['#4975d2','#e0eafa','#b4cdf1','#355fb4'],
    C:['#dd852c','#fff0cf','#ffc77e','#c26a19'],
    Gate:['#146454','#def4e3','#c2e9cd','#095848']
  }
  const lot=[[-78,-50],[-21,-50],[-17,-59],[18,-59],[21,-50],[76,-50],[76,11],[88,15],[88,68],[-38,68],[-38,47],[-78,47]]
  const blocks=Geo.blocks
  const initial=-.265
  let view, w, h, zoom=1, turn=initial, pan=[0,0], scale, ox,oy, c,s,k,v, labels, hits, frame, lastSig
  const depths = {lowerLevel:-3,level1:2,level2:8,level3:14,level4:20,level5:26}
  const depth = (b,f)=> b==='Gate'?1:depths[f]||1
  const dark = (color,n) => {let val=parseInt(color.slice(1),16);return 'rgb('+[16,8,0].map(a=>Math.max(0,Math.min(255, (val>>a&255)+n))).join(',')+')'}
  function project(x,y,z=0){return [(x*c-y*s)*scale+ox,(-x*s*k-y*c*k-z*v)*scale+oy]}
  function center(r,z=0){return project((r[0]+r[1])/2,(r[2]+r[3])/2,z)}
  function boxPts(r,z){let [a,b,d,e]=r;return [[a,d,z],[b,d,z],[b,e,z],[a,e,z]]}
  function inset(r,d){return [r[0]+d,r[1]-d,r[2]+d,r[3]-d]}
  function points(P){return P.map(q=>project(...q))}
  function path(P,fill,stroke,lw=1,closed=true){
    if(!P.length)return
    ctx.beginPath();ctx.moveTo(...P[0]);for(let i=1;i<P.length;i++)ctx.lineTo(...P[i])
    if(closed)ctx.closePath()
    if(fill){ctx.fillStyle=fill;ctx.fill()}
    if(stroke){ctx.strokeStyle=stroke;ctx.lineWidth=lw;ctx.stroke()}
  }
  const poly=(P,col,stroke,lw)=>path(points(P),col,stroke,lw)
  const line=(P,col,wd)=>path(points(P),null,col,wd*scale,false)
  const flat=(r,z,col,stroke,lw)=>poly(boxPts(r,z),col,stroke,lw)
  function oval(x,y,rx,ry,col,stroke=null,lw=1){
    ctx.beginPath();ctx.ellipse(x,y,rx,ry,0,0,Math.PI*2);ctx.fillStyle=col;ctx.fill()
    if(stroke){ctx.strokeStyle=stroke;ctx.lineWidth=lw;ctx.stroke()}
  }
  function faces(r,a,b){
    let [x,X,y,Y]=r,arr=[]
    if(c>0)arr.push([[x,y],[X,y],1])
    else arr.push([[x,Y],[X,Y],-1])
    if(s>0)arr.push([[x,Y],[x,y],-1])
    else arr.push([[X,y],[X,Y],-1])
    return arr.map(([p,q,shade])=>({p,q,shade,quad:[[...p,a],[...q,a],[...q,b],[...p,b]]}))
  }
  function solid(r,a,b,col,side,edge){
    for(let f of faces(r,a,b))poly(f.quad,f.shade>0?side:edge)
    flat(r,b,col)
  }
  function shadow(dx,dy,blur,color,draw){
    ctx.save();ctx.shadowOffsetX=dx*scale*ratio();ctx.shadowOffsetY=dy*scale*ratio();ctx.shadowBlur=blur*scale*ratio();ctx.shadowColor=color;draw();ctx.restore()
  }
  function roundLot(dy,fill) {
    const p=points(lot).map(([x,y])=>[x,y+dy*scale])
    ctx.beginPath();ctx.moveTo((p[0][0]+p.at(-1)[0])/2,(p[0][1]+p.at(-1)[1])/2)
    p.forEach(([x,y],i)=>ctx.arcTo(x,y,...p[(i+1)%p.length],6*scale))
    ctx.closePath();ctx.fillStyle=fill;ctx.fill()
  }
  function textOnMap(word,x,y,z,size,ink,angle=0){
    let pt=project(x,y,z)
    ctx.save();ctx.translate(...pt);ctx.rotate(angle)
    ctx.fillStyle=ink;ctx.textAlign='center';ctx.textBaseline='middle';ctx.font='700 '+size+'px DM, Arial, sans-serif'
    ctx.fillText(word,0,0);ctx.restore()
  }
  function pitch(){
    // Field along Building C, with two touchlines, penalty areas and goal frames.
    const x=30,X=79,y=21,Y=58,m=(x+X)/2,n=(y+Y)/2
    flat([x-2,X+2,y-2,Y+2],0,'#d89772')
    for(let i=0;i<10;i++)flat([x+4.9*i,x+4.9*(i+1)+.05,y,Y],0,i%2?'#7aba75':'#83c47a')
    const white='#f7fff0e0'
    flat([x+1.5,X-1.5,y+1.5,Y-1.5],0,null,white,Math.max(1,scale*.22))
    line([[m,y+1.5],[m,Y-1.5]],white,.25)
    poly(Array.from({length:36},(_,i)=>[m+5.6*Math.cos(i*.17453),n+5.6*Math.sin(i*.17453)]),null,white,Math.max(1,scale*.22))
    oval(...project(m,n),scale*.34,scale*k*.34,white)
    for(let d of [1,-1]){
      let a=d===1?x+1.5:X-1.5
      for(const [wd,dep] of [[10,7],[5.3,2.7]])line([[a,n-wd],[a+d*dep,n-wd],[a+d*dep,n+wd],[a,n+wd]],white,.24)
      line([[a,n-3,0],[a,n-3,2.3],[a,n+3,2.3],[a,n+3,0]],'#fff',.4)
      for(let i=-3;i<=3;i++)line([[a,n+i,2.3],[a-1.3*d,n+i,0]],'#ffffffba',.2)
    }
  }
  const walks=[[[0,-50],[-26,-6]],[[0,-50],[27,-6]],[[0,-50],[23,25]],
    [[-26,-6],[27,-6]],[[27,-6],[23,25]],[[-27,16],[23,25]],
    [[-28,-6],[1,19]],[[0,-50],[0,-7]],[[0,-6],[0,21]],[[23,14],[69,14]],[[26,14],[26,39]]]
  function land(){
    shadow(.7,2.2,4.1,'#193d4333',()=>roundLot(1.7,'#a2bfaf'))
    roundLot(.85,'#c7e3d4');roundLot(0,'#cfe7c5')
    ctx.save();ctx.clip()
    flat([-68,66,-41,21],0,'#ddd4bb')
    flat([-24,27,-39,30],0,'#eae1cb')
    flat([-16,16,-58,-32],0,'#d1ccc2')
    for(let r of Object.values(blocks))flat(inset(r,-2.7),0,'#ededdf')
    for(let r of [[-70,-31,25,60],[5,22,-36,-10],[-21,-5,-35,-10],[-21,-6,-2,14],[4,18,-2,14],[-69,-24,-48,-38],[23,70,-48,-37]]){
      flat(r,0,'#fff7e4');flat(inset(r,.8),0,'#add398')
    }
    for(const p of walks)line(p,'#d3c0a4',6.2)
    for(const p of walks)line(p,'#f6eedf',5.5)
    for(let i=-12;i<=12;i+=3)flat([i,i+1.5,-56,-53],0,'#ffffffbd')
    for(const [x,y] of [[-16,-2],[7,-10],[-12,-10],[9,-2],[-15,8],[8,11],[-19,-28],[13,-27]]){
      solid([x,x+4.6,y,y+1.3],.3,1,'#bc8558','#9d653c','#a9744b')
      line([[x,y+1.3,1.8],[x+4.6,y+1.3,1.8]],'#916043',.6)
    }
    pitch()
    ctx.restore()
    for(let [x,y] of [[-18,3],[12,6],[-13,-15],[9,-20],[15,-30],[-16,-29]]){
      for(let j=0;j<9;j++){
        const ang=Math.PI*2*j/9
        oval(...project(x+3*Math.cos(ang),y+2.5*Math.sin(ang),.8),scale*1.42,scale*1.04,j%3===1?'#689e5c':'#86b673')
      }
    }
  }
  let seed=213
  function rand(){seed=(seed*16807)%2147483647;return seed/2147483647}
  const treeRows=[
    [-74,-33,-74,21,8],[-67,-44,-21,-44,7],[21,-44,67,-44,7],[71,-36,71,12,8],
    [-69,24,-35,24,5],[-73,28,-73,41,3],[-68,42,-32,42,6],[-32,60,23,64,8],
    [32,64,81,64,7],[84,21,84,58,6],[37,16,67,16,4],[-18,-27,-18,-15,3],
    [18,-31,18,-22,2],[-12,14,-7,14,2],[17,6,17,14,2],[-10,-51,-16,-51,2],[10,-51,16,-51,2]
  ]
  const trees=treeRows.flatMap(([x,y,a,b,n])=>Array.from({length:n},(_,i)=>{
    let t=i/(n-1);return [x+(a-x)*t+(rand()-.5)*2,y+(b-y)*t+(rand()-.5)*2,1.6+rand()*1.55,rand()]
  }))
  trees.push([-15,3,3.8,1],[10,-19,3.5,1],[-9,-32,2.6,1],[12,9,4.1,2],[-19,-1,3.6,2],[23,-30,2.7,1])
  function tree(x,y,r,p){
    const [X,Y]=project(x,y,0),R=r*scale
    oval(X+R*.63,Y+R*.2,R*1.28,R*k*.87,'#3277542b')
    line([[x,y,0],[x,y,r*1.9]],'#937b56',.48)
    if(p===2&&v>.1){
      for(let j=0;j<4;j++){
        let mid=Y-v*R*(1+j*.8),W=R*(1.24-j*.2)
        path([[X-W,mid],[X,mid-1.8*W],[X+W,mid],[X,mid+.25*W]],['#206e56','#307d55','#509368','#73ad6c'][j])
      }return
    }
    const greens = p>=1?['#c5798b','#eb9eb1','#ffc5d2']:[['#499866','#70b881','#97d58f'],['#358768','#52a67a','#7ac38b'],['#5a9d65','#89c77b','#afdd8d'],['#337d60','#4ca272','#72be83']][Math.floor(p*4)]
    let top=Y-(v>.1?v:.64)*R*1.57
    oval(X,top,R,R*1.08,greens[0]);oval(X-.12*R,top-.2*R,.92*R,.94*R,greens[1]);oval(X-.27*R,top-.43*R,.66*R,.62*R,greens[2])
    if(p===1)for(let i=0;i<8;i++)oval(X+Math.sin(i*.78)*R*.78,top-R*.24+Math.cos(i*.78)*R*.78,R*.41,R*.4,greens[1+i%2])
  }
  // Cream masonry, tall arched windows and recessed glazing from the courtyard.
  function facades(rect,bottom,top,floors,key){
    const height=(top-bottom)/floors
    for(const {p,q,shade,quad} of faces(rect,bottom,top)){
      const front=p[1]===rect[2]&&p[1]===q[1],east=p[0]===q[0]&&p[0]===rect[1],sun=shade>0
      const d=Math.hypot(q[0]-p[0],q[1]-p[1]),n=Math.round(d/(key==='A'?4.6:5.1))
      let a=(q[0]-p[0])/d, b=(q[1]-p[1])/d
      const at=(j,z)=>[p[0]+a*j,p[1]+b*j,z]
      const wall=(j,m,h,H,color)=>poly([at(j,h),at(m,h),at(m,H),at(j,H)],color)
      poly(quad,sun?'#f7ebcf':'#d5c7ac')
      wall(0,d,bottom,bottom+height,sun?'#e2d8c4':'#beaf96')
      for(let j=0;j<d;j+=2.5)for(let l=0;l<4;l++)wall(j+(l%2)*.7,Math.min(d,j+2.3+(l%2)*.7),bottom+1.3*l,bottom+1.3*l+1.2,(j+l)%4<2?'#ffffff35':'#927e6415')
      for(let row=0;row<floors;row++){
        let lo=bottom+row*height+1.15,hi=bottom+(row+1)*height-1.15
        for(let i=0;i<n;i++){
          let mid=d*(i+.5)/n,hw=(key==='A'?1.28:1.48)
          if(key==='C'&&front&&Math.abs(mid-d*.5)<6.4)continue
          if(key==='A'&&east&&Math.abs(mid-d*.5)<8)continue
          if(key==='B'&&front&&Math.abs(mid-d*.5)<8)continue
          if(key==='C'&&east&&Math.abs(mid-d*.5)<3.8)continue
          if(key==='A'){
            wall(mid-hw,mid+hw,lo,hi,sun?'#779aa7':'#527783')
            wall(mid-hw,mid+hw,hi-.41,hi,'#35525e')
          }else{
            const arc=Array.from({length:9},(_,i)=>at(mid+hw*Math.cos(i*Math.PI/8),hi-.79+.8*Math.sin(i*Math.PI/8)))
            poly([at(mid-hw,lo),at(mid+hw,lo),...arc],sun?'#68939b':'#4d737b','#465859',Math.max(.48,.15*scale))
            wall(mid-hw,mid+hw,hi-.89,hi-.76,'#f5ede0')
          }
          wall(mid-.08,mid+.08,lo,hi,sun?'#fefaf0':'#dbd9c6')
          wall(mid-hw-.17,mid+hw+.17,lo-.19,lo,'#fff6dc')
          if((i+row)%3===1)wall(mid-hw+.11,mid-.15,lo+.09,hi-.82,'#a0bcc3')
        }
        wall(0,d,hi+.86,hi+1.05,sun?'#d6c7ac':'#b6aa95')
      }
      for(let j of [0,d-.78])wall(j,j+.78,bottom,top,sun?'#fff7e6':'#ebdcc1')
      wall(0,d,top-.63,top,sun?'#ab9b85':'#847d70')
    }
  }
  function glazing(r,lo,hi,cols,rows){
    solid(r,lo,hi,'#b6d3d0','#7ba7ad','#5b8f95')
    for(const {p,q} of faces(r,lo,hi)){
      const at=(u,h)=>[p[0]+u*(q[0]-p[0]),p[1]+u*(q[1]-p[1]),h]
      poly([at(0,lo),at(0,hi),at(.62,hi)],'#e2fffd35')
      for(let j=0;j<=cols;j++)line([at(j/cols,lo),at(j/cols,hi)],'#e2e7d9',.18)
      for(let j=0;j<=rows;j++){const z=lo+(hi-lo)*j/rows;line([at(0,z),at(1,z)],'#405e65',.16)}
    }
  }
  function portico(key,r,top){
    const [x,X,y,Y]=r
    if(key==='A'&&s<0){
      const at=-6
      for(let j=0;j<5;j++)solid([X+1,X+7-j,at-10,at+10],0,.35+j*.32,'#e4dfd2','#b1a793','#bdb8ab')
      glazing([X-.2,X+1.2,at-7.5,at+7.5],1.6,top-2,6,7)
      for(let j=0;j<10;j++){
        const yy=at-8.7+j*1.36+(j>=5?5.2:0)
        const col=['#eb5848','#3170b8','#f4c33d','#278e6b','#d14b48'][j%5]
        line([[X+2,yy,1],[X+2,yy,6.6]],'#fff',.18)
        poly([[X+2,yy,6.6],[X+3.5,yy+.74,6.3],[X+3.5,yy+.74,4.5],[X+2,yy,4.8]],col)
        line([[X+2,yy,5.9],[X+3.5,yy+.74,5.5]],'#fff3d9',.26)
      }
    }
    if(key==='B'){
      if(c>0){
        solid([36.5,56.5,y-3,y+.2],0,top+.7,'#f4ead4','#e5d9be','#c2b39d')
        glazing([41,52,y-3.2,y-2.96],.2,top-5,4,4)
        if(c>.5)textOnMap('SCIS',46.5,y-3.28,top-2.8,2*scale,'#26435b',Math.atan2(-s*k,c))
      }
      const cover=(p,q,n)=>{
        const a=(u,z)=>[p[0]+u*(q[0]-p[0]),p[1]+u*(q[1]-p[1]),z]
        for(let i=0;i<=n;i++)line([a(i/n,0),a(i/n,4.9)],'#fcf6dd',.54)
        line([a(0,4.9),a(1,4.9)],'#faf6ea',.9)
        line([a(0,5.16),a(1,5.16)],'#97b6af',.32)
      }
      if(s>0||Math.abs(s)<.6){flat([x-4,x,-32,12],4.65,'#c5ddda92');cover([x-4,-32],[x-4,12],9)}
      if(c>0){flat([x-4,56,y-4,y],4.8,'#dce5d7bd');cover([x-4,y-4],[56,y-4],7)}
    }
    if(key==='C'){
      if(s<0)glazing([X-.2,X+1.8,38,46],0,top-2.5,4,5)
      if(c<=0)return
      for(let j=0;j<4;j++)solid([-7,7,y-9+j,y],0,.3+j*.36,'#eee4d2','#beb6a3','#b3a892')
      const b=y-4,T=top+3,cap=T+5.9
      solid([-6.7,6.7,b,y+.1],1.4,T,'#ede2c8','#e4d6b9','#bcae90')
      poly([[-6.7,b,T],[0,b,cap],[6.7,b,T]],'#e4d6b9')
      for(let j=0;j<14;j++)for(let i=0;i<6;i++){
        let xx=-6.65+i*2.18
        flatWall(xx,b,1.5+j*1.26,2.02,1.19,(i+j)%3===1?'#e9e0d055':'#aa876316')
      }
      glazing([-4.2,4.2,b-.09,b+.04],1.4,top-3.1,5,5)
      const side=s<0?7:-7
      poly([[0,b,cap],[0,b+7,cap],[side,b+7,T],[side,b,T]],'#945b47')
      line([[-7,b-.1,T],[0,b-.1,cap],[7,b-.1,T]],'#fff8e9',.67)
      if(c>.24){
        const [cx,cy]=project(0,b-.22,T+.65),radius=2.03*scale
        ctx.save();ctx.translate(cx,cy);ctx.transform(c,-s*k,0,v,0,0)
        oval(0,0,radius,radius,'#fffbea','#394c57',.27*scale)
        for(let j=0;j<12;j++){
          const angle=j*Math.PI/6
          path([[Math.cos(angle)*radius*.77,Math.sin(angle)*radius*.77],[Math.cos(angle)*radius*.96,Math.sin(angle)*radius*.96]],null,'#384657',.16*scale,false)
        }
        path([[-radius*.51,-radius*.34],[0,0],[radius*.26,-radius*.7]],null,'#384451',.28*scale,false)
        ctx.restore()
        textOnMap('SCIS',0,b-.3,top-.94,2.33*scale,'#293f59',Math.atan2(-s*k,c))
      }
    }
  }
  function flatWall(x,y,z,w,h,col){poly([[x,y,z],[x+w,y,z],[x+w,y,z+h],[x,y,z+h]],col)}
  function roof(key,r,z){
    const [x,X,y,Y]=r
    if(key==='C'){
      // Two terracotta ridges end in gables at the side of the playing field.
      const ends=s<0?X:x
      for(let j of (c>=0?[1,0]:[0,1])){
        let lo=y+(Y-y)*j/2,hi=lo+(Y-y)/2,m=(lo+hi)/2
        poly([[ends,lo,z],[ends,m,z+3],[ends,hi,z]],'#e5d9bb')
        for(let [yy,fill] of [[lo,'#c28464'],[hi,'#9c624f']]){
          poly([[x,yy,z],[X,yy,z],[X,m,z+3],[x,m,z+3]],fill)
          for(let l=x+1;l<X;l+=1.8)line([[l,m,z+3],[l,yy,z]],'#ffdda42b',.17)
        }
        line([[x,m,z+3],[X,m,z+3]],'#e8aa82',.38)
        line([[ends,lo,z],[ends,m,z+3],[ends,hi,z]],'#fff9e6',.5)
      }
      return
    }
    flat(inset(r,.5),z,'#c7c4b6');flat(inset(r,1.2),z,'#e9e7dd')
    const wing=[x+4,X-5,y+4,Y-7]
    solid(wing,z,z+1.4,'#fcfaf2','#c0bcb1','#acac9f')
    flat(inset(wing,.7),z+1.4,key==='A'?'#e0e2de':'#ccd5d2')
    for(let k=y+6;k<Y-7;k+=2.7)line([[x+5,k,z+1.4],[X-6,k,z+1.4]],'#f6f8f4',.27)
    for(let a of [0,1]){
      let vr=[x+7+a*6,x+12+a*6,Y-19,Y-9]
      solid(vr,z+1.4,z+2.8,'#f4fafa','#b5bfbc','#9aabae')
      for(let i=0;i<2;i++)oval(...project((vr[0]+vr[1])/2,Y-16.5+i*5,z+2.9),1.5*scale,1.5*k*scale,'#93a6a6','#f2f7f1',.6)
    }
    if(key==='A')for(let i=0;i<2;i++){
      let rr=[X-21,X-8,y+7+i*5.5,y+11+i*5.5]
      solid(rr,z+1.45,z+2.3,'#89a9b2','#557989','#6d889b')
      for(let l=X-20.9;l<X-8;l+=3.12)line([[l,rr[2],z+2.4],[l,rr[3],z+2.4]],'#e2f1ef',.25)
    }
  }
  const layer=document.createElement('canvas')
  function shell(key,r,z){
    let n={A:5,B:3,C:3}[key]
    solid(inset(r,-.5),0,.7,'#e2dacc','#b6b0a3','#aea494')
    if(v>.1)facades(r,.7,z,n,key)
    solid(inset(r,-.48),z,z+.5,'#f7f3e7','#fffaf0','#d9d1ba')
    roof(key,r,z+.5)
    if(v>.1)portico(key,r,z)
  }
  function building(key,r){
    const active=view.path?.some(q=>q.b===key)
    const top={A:30,B:18,C:18}[key]
    const high=v>.1?top:0
    if(!view.path)shell(key,r,high)
    else{
      // Composite the entire exterior once so overlapping windows and walls
      // do not accidentally cancel out the cutaway.
      const base=ctx
      if(layer.width!==canvas.width||layer.height!==canvas.height){layer.width=canvas.width;layer.height=canvas.height}
      ctx=layer.getContext('2d');ctx.setTransform(1,0,0,1,0,0);ctx.clearRect(0,0,layer.width,layer.height)
      ctx.setTransform(ratio(),0,0,ratio(),0,0);ctx.lineJoin=ctx.lineCap='round'
      shell(key,r,high)
      ctx=base;ctx.save();ctx.globalAlpha=active ? .34 : .65;ctx.drawImage(layer,0,0,w,h);ctx.restore()
      if(active){
        for(const f of Object.keys(view.planes[key])){
          let z=depth(key,f)
          if(v>.1){
            flat(r,z,'#f7ffff15','#5b787c50',.85)
            for(const [x,y] of boxPts(r,z))line([[x,y,0],[x,y,top]],'#49697024',.12)
          }
        }
      }
    }
    hits.push([points(boxPts(r,high)),key])
    if(v>.1)for(let face of faces(r,0,high))hits.push([points(face.quad),key])
    return high
  }
  function gate(){
    for(let x of [-8,5]){
      solid([x,x+3,-52,-47],0,6.8,'#f7faf8','#e2d6bd','#b8ae95')
      solid([x-.3,x+3.3,-52.3,-46.7],6.8,7.6,'#dddac6','#375c61','#2b484d')
    }
    solid([-8.4,8.4,-52,-47],5.6,7.2,'#779d97','#165b54','#144c46')
    solid([8,14,-51,-45],0,4,'#e2d5c7','#fffdf9','#99b4b8')
    solid([7.5,14.5,-51.5,-44.5],4,4.7,'#82b8aa','#166b5f','#224f4e')
    if(v>.1&&c>.5)textOnMap('SCIS',0,-52,6.4,1.5*scale,'#fff',Math.atan2(-s*k,c))
    hits.push([points(boxPts(blocks.Gate,4)),'Gate'])
  }
  function bridges(){
    if(!v)return
    for(let [z,x,u] of [[6,-46,-11],[12,-54,-7]]){
      let a=(t,k)=>[x+(u-x)*t,12+13*t,k]
      poly([a(0,z),a(1,z),a(1,z+3.7),a(0,z+3.7)],'#719ea4')
      for(let i=0;i<1;i+=.067)line([a(i,z),a(i,z+3.7)],'#e4ece4',.28)
      line([a(0,z),a(1,z)],'#f5eee2',.61)
      poly([a(0,z+3.7),a(1,z+3.7),[u,29,z+3.7],[x,16,z+3.7]],'#e6e1d3')
    }
  }
  function model(){
    const jobs=[]
    const add=(x,y,fn)=>jobs.push({d:-s*x-c*y,fn})
    for(let key of ['A','B','C']){
      let r=blocks[key]
      let cast=[[r[0],r[2]],[r[1],r[2]],[r[1]+5,r[2]-4],[r[1]+5,r[3]-4],[r[1],r[3]],[r[0],r[3]]]
      poly(cast,view.path?'#516a7e13':'#3445622a')
      add((r[0]+r[1])/2,(r[2]+r[3])/2,()=>{
        let top=building(key,r)
        if(!hasEnd(key))label(key,center(r,top+2))
      })
    }
    add(-32,20,bridges)
    add(0,-49,gate)
    for(let q of trees)add(q[0],q[1],()=>tree(...q))
    jobs.sort((a,b)=>a.d-b.d).forEach(a=>a.fn())
    if(!hasEnd('Gate'))label('Gate',project(0,-49,10))
    if(!view.path&&w>480&&c>.7)textOnMap(view.t('field'),55,49,.1,Math.min(16,Math.max(10,scale*2.74)),'#215b38',Math.atan2(-s*k,c)+(c<0?Math.PI:0))
    if(view.path)cutaway()
  }
  function cutaway(){
    const legs=view.result.legs
    for(let leg of legs.filter(l=>l.q.b!=='Gate').sort((a,b)=>floorIndex(a.q.f)-floorIndex(b.q.f))){
      const {q}=leg,hot=view.leg===leg.index, show=hot||(!legs.some(l=>l.index===view.leg&&l.q.b===q.b)&&leg.points.length>1)
      const z=depth(q.b,q.f),r=blocks[q.b]
      if(show||v>.1)flat(inset(r,.7),z,show?'#f4fbf7cb':'#d6fff544',show?'#198b79':'#22887561',show?1.7:1.05)
      if(show){
        let qs=view.nodes.filter(p=>sameLevel(p,q)&&Geo.inside(q.b,p))
        for(const group of Geo.corridors(qs)){
          let ps=group.map(p=>coords(p,true))
          line(ps,'#9eafaa',1.65);line(ps,'#ffffff',1.24)
        }
        for(const p of qs.filter(p=>p.t!=='corridor')){
          let [x,y]=coords(p,true),at=project(x,y,z),end=p===view.to||p===view.from
          const col=transit(p)?'#7551af':end?(p===view.from?'#088563':'#e15031'):palette[p.b][0]
          flat([x-1.42,x+1.42,y-1.55,y+1.55],z,col+(end?'ee':'63'),col,.7)
          if(end)oval(...at,7,7,col,'#fff',1.4)
          if(hot&&p.t==='classroom'&&!end&&zoom>=1.25)label(q.b,[at[0],at[1]-5],p,'mini')
          if(!transit(p))hits.push([[...at,Math.max(5,scale*.9)],p])
        }
      }
    }
  }
  function hasEnd(key){return [view.from,view.to].some(q=>q&&q.b===key)}
  function label(key,[x,y],room=null,kind='',color='',anchor=null){
    const name=room?view.name(room)+(view.path&&room.b!=='Gate'&&kind!=='mini'?' · '+shortLevel(room.f):''):view.building(key)
    const main=kind==='from'||kind==='to'
    let mark=main?view.icon(kind==='from'?'CircleDot':'MapPin'):kind==='mini'?'':'<span class="badge" aria-hidden="true">'+(key==='Gate'?view.icon('Landmark'):key)+'</span>'
    const cls='maplabel '+(main?'endpoint':kind)
    const action=room?'data-action="room" data-i="'+room.i+'"':'data-action="building" data-b="'+key+'"'
    const bg=color||(kind==='from'?'#00795b':kind==='to'?'#dc5138':palette[key][0])
    if(x<-60||x>w+60||y<-20||y>h+55)return
    labels.push({x,y,anchor,priority:main?0:kind==='mini'?3:1,html:'<button class="'+cls+'" style="--color:'+bg+';" '+action+'>'+mark+'<span>'+view.esc(name)+'</span></button>'})
  }
  function coords(q,raised=true) {
    return [...Geo.pos(q),raised?depth(q.b,q.f):.8]
  }
  function plan(){
    const f=view.floor
    const renderNodes=view.nodes.filter(q=>q.f===f)
    for(let key of ['A','B','C']){
      let r=blocks[key]
      if(!view.planes[key][f]){flat(r,.1,'#f5faf3aa','#becfc7',1);continue}
      const colors=palette[key]
      solid(inset(r,-.5),.1,.75,colors[0],colors[3],colors[3])
      flat(r,.8,colors[1])
      hits.push([points(boxPts(r,1)),key])
      if(!hasEnd(key)&&zoom<1.75)label(key,center(r,1.1))
    }
    for(let group of Geo.corridors(renderNodes)){
      const pts=group.map(p=>coords(p,false))
      line(pts,'#b4c8c8',2.3);line(pts,'#fff',1.8)
    }
    if(f==='level1'&&!hasEnd('Gate'))label('Gate',project(0,-49,1))
    for(let q of renderNodes) {
      const [x,y]=project(...coords(q,false))
      if(q.t==='classroom'){
        let color=palette[q.b][3],rad=Math.max(3,Math.min(scale*.68,6))
        oval(x,y,rad,rad,color,'#fff',1.6)
        hits.push([[x,y,Math.max(rad,10)],q])
        if(zoom>=1.45&&q!==view.from&&q!==view.to&&q.b!=='Gate')label(q.b,[x,y-8],q,'mini')
      }else if(transit(q)&&q.b!=='Gate'){
        ctx.fillStyle='#7044a8';ctx.fillRect(x-5,y-5,10,10)
        ctx.strokeStyle='white';ctx.lineWidth=1.4;ctx.strokeRect(x-5,y-5,10,10)
      }
    }
  }
  function route(){
    const full=view.floor==='all', seq=view.path||[],active=seq.length>0
    const show=q=>full||q.f===view.floor
    const at=q=>project(...coords(q,full))
    const seg=[]
    for(let i=1;i<seq.length;i++){
      let a=seq[i-1],b=seq[i]
      if(show(a)&&show(b))seg.push({a,b,p:at(a),q:at(b),rise:a.f!==b.f})
    }
    const width=Math.max(4,Math.min(7,scale*1.12))
    for(const {p,q} of seg)path([p,q],null,'white',width+4,false)
    for(const {p,q,rise} of seg)path([p,q],null,rise?'#774dc2':'#008563',width,false)
    let d=0
    for(const {p,q,rise} of seg){
      const dx=q[0]-p[0],dy=q[1]-p[1],len=Math.hypot(dx,dy)
      for(let l=17-d;l<len;l+=32){
        if(l<0)continue
        ctx.save();ctx.translate(p[0]+dx*l/len,p[1]+dy*l/len);ctx.rotate(Math.atan2(dy,dx))
        path([[-2,-2.35],[1,0],[-2,2.35]],null,'#ffffff',1.75,false);ctx.restore()
      }
      d=(d+len)%32
    }
    for(let l of (view.result?.legs||[])){
      const a=l.last,b=l.after
      if(!transit(a)||!transit(b)||a.b!==b.b||a.f===b.f)continue
      for(let n of [a,b])if(show(n))oval(...at(n),4.6,4.6,'white','#7149b0',2.4)
      if(l.points.length===1||!show(a))continue
      let end=b,i=l.index+1
      while(view.result.legs[i]?.points.length===1&&view.result.legs[i]?.after?.name===a.name)end=view.result.legs[i++].after
      const msg=view.shaft(a)+' · '+shortLevel(a.f)+' → '+shortLevel(end.f)
      const [x,y]=at(a)
      labels.push({x:x+(x<w/2?-1:1)*Math.min(w*.17,112),y:y+28,priority:.5,anchor:[x,y,'#7545ac'],html:'<span class="maplabel transit">'+view.icon(a.t==='stair'?'Stairs':'Lift')+view.esc(msg)+'</span>'})
    }
    if(view.stepNode&&show(view.stepNode)){
      const p=at(view.stepNode)
      oval(...p,15,15,'#08795a30');oval(...p,7,7,'#007959','white',2.6)
    }
    for(const [type,q] of [['from',view.from],['to',view.to]]){
      if(!q||!show(q))continue
      let [x,y]=at(q)
      if(full&&q.b==='Gate'&&!active)y=project(0,-49,8)[1]
      else if(full&&!active&&view.from?.b!==view.to?.b)[x,y]=center(blocks[q.b],{A:30,B:19,C:21}[q.b])
      const color=type==='from'?'#00795b':'#d64a31'
      let y1=(type==='to'&&view.from?.b===q.b||q.b==='Gate'&&active)?y+(w>550?47:38):y-18
      if(y1>h-12)y1=y-20
      if(y1<52)y1=y+63
      oval(x,y,10,10,color+'33');oval(x,y,5.5,5.5,color,'white',2.5)
      label(q.b,[x,y1],q,type,color,[x,y,color])
    }
  }
  function fit(){
    let mobile=w<=560,split=h<505&&!!view.path
    let top=split?(mobile?45:58):mobile?52:75,bottom=split?(mobile?23:27):mobile?27:58
    let pad=mobile?13:Math.max(22,w*.042)
    let skip=mobile?25:32
    let availableX=w-2*pad-skip,availableY=Math.max(100,h-top-bottom)
    let theta=view.mode==='2D'?0:turn;c=Math.cos(theta);s=Math.sin(theta)
    k=view.mode==='2D'?1:Math.max(.41,Math.min(.66,.8*availableY/availableX))
    if(view.floor!=='all'&&view.mode==='3D')k=Math.min(.83,k+.12)
    v=Math.sqrt(1-k*k)
    scale=1;ox=oy=0
    const cloud=lot.map(q=>[...q,0])
    for(let b of ['A','B','C'])cloud.push(...boxPts(blocks[b],view.floor==='all'?{A:32,B:21,C:24}[b]:2))
    const pts=points(cloud),x=pts.map(p=>p[0]),y=pts.map(p=>p[1])
    const left=Math.min(...x),right=Math.max(...x),up=Math.min(...y),down=Math.max(...y)
    scale=Math.min(availableX/(right-left),availableY/(down-up))*zoom
    ox=w/2-skip*.25-(right+left)*scale/2+pan[0]
    oy=(h+top-bottom)/2-(up+down)*scale/2+pan[1]
    if(focus){
      let p=project(...focus);ox+=w/2-p[0]+pan[0]
      oy+=(h+top-bottom)/2-p[1]+pan[1]
    }
  }
  function ratio(){return Math.min(window.devicePixelRatio||1,2)}
  function paint(){
    frame=null
    if(!view)return
    w=canvas.clientWidth;h=canvas.clientHeight
    if(!w||!h)return
    const d=ratio()
    if(canvas.width!==Math.round(w*d)||canvas.height!==Math.round(h*d)){
      canvas.width=Math.round(w*d);canvas.height=Math.round(h*d)
    }
    ctx.setTransform(d,0,0,d,0,0);ctx.clearRect(0,0,w,h)
    ctx.lineJoin='round';ctx.lineCap='round'
    fit();hits=[];labels=[]
    land()
    if(view.floor==='all')model()
    else plan()
    route()
    labels.sort((a,b)=>a.priority-b.priority)
    const markup=labels.map(l=>l.html).join('')
    if(markup!==lastSig){markerBox.innerHTML=markup;lastSig=markup}
    let items=[...markerBox.children]
    const dims=items.map(el=>[el.offsetWidth,el.offsetHeight])
    const used=[],obstacles=[]
    if(view.path)for(let n of view.path){
      if(view.floor!=='all'&&view.floor!==n.f)continue
      let xy=project(...coords(n,view.floor==='all'))
      obstacles.push(xy)
    }
    // Prefer open space for each label. Keep walkable lines, zoom controls and
    // previous labels clear. A callout follows any displaced endpoint.
    items.forEach((el,i)=>{
      const {x:x0,y:y0,priority,anchor}=labels[i],[width,height]=dims[i]
      const dx=width/2+4,maxX=w-dx
      let score=Infinity,x=x0,y=y0
      const minTop=window.innerWidth<=830?53:76
      const maxH=h-8
      const evaluate=(X,Y)=>{
        X=Math.max(dx,Math.min(maxX,X))
        const top=(X-dx<164||X+dx>w-176)?minTop:6
        Y=Math.min(maxH,Math.max(top+height,Y))
        let loss=Math.hypot(X-x0,Y-y0)
        if(loss>=score)return
        if(X+dx>w-(w<600?48:65)&&Y>h-(w<600?165:225))loss+=260
        if(used.some(([A,B,W,H])=>Math.abs(X-A)<(W+width)*.5+4&&Y>B-H-6&&B>Y-height-6))return
        for(const [a,b] of obstacles){
          if(Math.abs(a-X)<dx+2&&b>Y-height-5&&b<Y+7)loss+=46
        }
        if(loss<score){score=loss;x=X;y=Y}
      }
      evaluate(x0,y0)
      if(score!==0&&priority<=1){
        for(const a of [0,1,-1,2,-2,3,-3])for(const b of [0,1,-1,2,-2]){
          evaluate(x0+b*(width*.62+6),y0+a*(height+7))
        }
      }
      let hide=score===Infinity
      el.classList.toggle('leader',!!anchor)
      if(!hide){
        used.push([x,y,width,height])
        if(anchor){
          const [a,b,col]=anchor,tx=Math.max(x-width*.4,Math.min(x+width*.4,a)),ty=Math.max(y-height,Math.min(y,b))
          const dx=tx-a,dy=ty-b,d=Math.hypot(dx,dy)
          if(d>6){
            const src=[a+dx*6/d,b+dy*6/d]
            path([src,[tx,ty]],null,'#ffffffcf',3.2,false)
            path([src,[tx,ty]],null,col,1.55,false)
          }
        }
      }
      el.style.visibility=hide?'hidden':'visible';el.style.left=x+'px';el.style.top=y+'px'
    })
  }
  function draw(){if(!frame)frame=requestAnimationFrame(paint)}
  let focus=null
  function reset(){turn=initial;focus=null;pan=[0,0];zoom=1;draw()}
  function centerOn(pt,z=2.4){focus=pt;zoom=z;pan=[0,0];draw()}
  function changeZoom(amount,x=w/2,y=h/2){
    let old=zoom;zoom=Math.max(.63,Math.min(7,zoom*amount))
    const nz=zoom/old
    pan[0]=(pan[0]-(x-w/2))*nz+(x-w/2);pan[1]=(pan[1]-(y-h/2))*nz+(y-h/2)
    clamp();draw()
  }
  function clamp(){pan=pan.map((q,i)=>Math.max(-[w,h][i]*zoom*.59,Math.min([w,h][i]*zoom*.59,q)))}
  const rotate=()=>{turn+=Math.PI/2;draw()}
  function inside(x,y,P){
    if(typeof P[0]==='number')return Math.hypot(x-P[0],y-P[1])<P[2]
    let is=false
    for(let i=0,j=P.length-1;i<P.length;j=i++) {
      let a=P[i],b=P[j];if((a[1]>y)!=(b[1]>y)&&x<(b[0]-a[0])*(y-a[1])/(b[1]-a[1])+a[0])is=!is
    }
    return is
  }
  let pointers=new Map(),moved=false,travel=0
  const local=e=>{let rect=canvas.getBoundingClientRect();return [e.clientX-rect.left,e.clientY-rect.top]}
  const gap=()=>{let [a,b]=[...pointers.values()];return Math.hypot(a[0]-b[0],a[1]-b[1])}
  canvas.onpointerdown=e=>{
    if(!pointers.size){moved=false;travel=0}
    canvas.setPointerCapture(e.pointerId);pointers.set(e.pointerId,local(e))
  }
  canvas.onpointermove=e=>{
    const prev=pointers.get(e.pointerId),[x,y]=local(e)
    if(!prev){canvas.style.cursor=hits?.some(([p])=>inside(x,y,p))?'pointer':'grab';return}
    if(pointers.size>=2){
      moved=true;const old=gap();pointers.set(e.pointerId,[x,y]);if(old>5)changeZoom(gap()/old);return
    }
    const dx=x-prev[0],dy=y-prev[1];pointers.set(e.pointerId,[x,y]);travel+=Math.hypot(dx,dy)
    if(travel<4)return
    moved=true;canvas.style.cursor='grabbing'
    if(view.mode==='3D'&&zoom<=1.05&&!e.shiftKey)turn+=dx*.009
    else {pan[0]+=dx;pan[1]+=dy;clamp()}
    draw()
  }
  canvas.onpointercancel=e=>{pointers.delete(e.pointerId);moved=true}
  canvas.onpointerup=e=>{
    pointers.delete(e.pointerId);canvas.style.cursor='grab'
    if(moved||!view)return
    let [x,y]=local(e),pair=[...hits].reverse().find(([p])=>inside(x,y,p))
    view.pick(pair?.[1])
  }
  canvas.addEventListener('wheel',e=>{e.preventDefault();changeZoom(Math.exp(-Math.max(-150,Math.min(150,e.deltaY))*.002),...local(e))},{passive:false})
  canvas.onkeydown=e=>{
    if(e.key==='+'||e.key==='=')changeZoom(1.25)
    else if(e.key==='-')changeZoom(.8)
    else if(e.key==='Home')reset()
    else if(e.key==='r'&&view.mode==='3D')rotate()
    else if(e.key.startsWith('Arrow')){
      const keys={ArrowUp:[0,32],ArrowDown:[0,-32],ArrowLeft:[32,0],ArrowRight:[-32,0]}
      pan=pan.map((p,i)=>p+keys[e.key][i]);clamp();draw()
    }else return
    e.preventDefault()
  }
  new ResizeObserver(draw).observe(canvas)
  document.fonts.ready.then(draw)
  return {set(data){view=data;draw()},zoom:changeZoom,reset,rotate,centerOn}
})()
