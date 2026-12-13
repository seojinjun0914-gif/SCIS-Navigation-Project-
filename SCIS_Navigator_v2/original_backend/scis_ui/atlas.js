/* The detail panel is vector-based. Anchors stay at original room coordinates,
   even when text must be offset because of a nearby label or duplicate point. */
const Atlas=(()=>{
  const box=document.getElementById('atlas'),map=document.getElementById('map')
  let active
  const svg=(tag,attr,inner='')=>'<'+tag+' '+attr+'>'+inner+'</'+tag+'>'
  const ln=(a,b,color,w)=>svg('path','d="M'+a.join(' ')+' L'+b.join(' ')+'" stroke="'+color+'" stroke-width="'+w+'"')
  const circ=(a,r,c,edge='none',lw=1.4)=>svg('circle','cx="'+a[0]+'" cy="'+a[1]+'" r="'+r+'" fill="'+c+'" stroke="'+edge+'" stroke-width="'+lw+'"')
  const rect=(x,y,w,h,c,b,r=6)=>svg('rect','x="'+x+'" y="'+y+'" width="'+w+'" height="'+h+'" rx="'+r+'" fill="'+c+'" stroke="'+b+'"')
  const poly=(ps,c,w)=>svg('polyline','points="'+ps.map(p=>p.join(',')).join(' ')+'" fill="none" stroke="'+c+'" stroke-width="'+w+'" stroke-linecap="round" stroke-linejoin="round"')
  const describe=q=>transit(q)?shaft(q):text(q)
  const fitText=document.createElement('canvas').getContext('2d')
  function routePoints(leg,b){
    if(!leg)return []
    let inside=leg.points.filter(q=>Geo.inside(b,q))
    // The entrance to B is stored at the other end of an outdoor connector.
    if(b==='B'&&leg.q.f==='level1'){
      const entry=nodes.find(q=>q.b==='B'&&q.name==='connectToBuildingAAndC-p0')
      if(entry&&leg.before&&leg.before.b!==b)inside.unshift(entry)
      if(entry&&leg.after&&leg.after.b!==b)inside.push(entry)
    }
    return inside
  }
  function plot(){
    const el=box.querySelector('.drawing')
    if(!el||!active||!el.clientHeight||!el.clientWidth)return
    const {b,f,leg,focus}=active
    const all=nodes.filter(q=>q.b===b&&q.f===f&&Geo.inside(b,q))
    const pins=all.filter(q=>q.t!=='corridor')
    if(!pins.length){el.innerHTML='';return}
    const small=el.clientWidth<470, crowded=pins.length>13,expanded=ui.fullPlan
    const W=Math.max(350,el.clientWidth),H=Math.max(crowded?244:180,el.clientHeight)
    const fs=expanded&&!small?15:small?(crowded?11.5:12.5):Math.min(15,Math.max(12,Math.min(W/40,H/19)))
    const h=Math.round(fs+10)
    fitText.font='700 '+fs+'px DM, Arial, sans-serif'
    const xvals=all.map(q=>q.xyz[0]),yvals=all.map(q=>q.xyz[1])
    const minX=Math.min(...xvals),maxX=Math.max(...xvals),minY=Math.min(...yvals),maxY=Math.max(...yvals)
    // The same gate-facing orientation as the unrotated campus view.
    const px=Math.min(W*.20, Math.max(48,W*.115)),py=Math.max(30,H*.135)
    const sx=(W-2*px)/Math.max(1,maxY-minY),sy=(H-2*py)/Math.max(1,maxX-minX)
    const anchor=q=>[W/2+((maxY+minY)/2-q.xyz[1])*sx,H/2+((maxX+minX)/2-q.xyz[0])*sy]
    const route=routePoints(leg,b)
    const walks=Geo.corridors(all).map(seq=>seq.map(anchor))
    const line=route.map(anchor).filter((p,i,a)=>!i||Math.hypot(p[0]-a[i-1][0],p[1]-a[i-1][1])>.5)
    let bg='',strokes='',labels='',dots='',arrows=''
    const c={A:'#e3f2ed',B:'#e8effb',C:'#f6eddf'}[b]
    bg+=rect(10,8,W-20,H-16,c,'#c8d8d4',15)
    for(const row of walks)if(row.length>1)bg+=poly(row,'#c0d1ce',13)
    for(const row of walks)if(row.length>1)bg+=poly(row,'#ffffff',11)
    const occupied=[],pinSpots=pins.map(anchor)
    const used=q=>leg?.points.includes(q)
    const priority=q=>q===ui.to?0:q===ui.from?1:used(q)||q===focus?2:transit(q)?3:4
    const arranged=pins.slice().sort((q,r)=>priority(q)-priority(r)||q.i-r.i)
    // Place each label near the actual point without covering a previous one,
    // the path, or a different room's anchor. Draw a leader back to its dot.
    const segs=[]
    for(let i=1;i<line.length;i++){
      const [x,y]=line[i-1],dx=line[i][0]-x,dy=line[i][1]-y,L=Math.hypot(dx,dy)
      for(let j=0;j<=L;j+=6)segs.push([x+j*dx/L,y+j*dy/L])
      if(L>30){
        for(let j=L/2%76||L/2;j<L-9;j+=76)if(j>10){
          arrows+=svg('path','d="M-3 -3 L1 0 L-3 3" transform="translate('+(x+dx*j/L)+' '+(y+dy*j/L)+') rotate('+(Math.atan2(dy,dx)*180/Math.PI)+')" stroke="white" stroke-width="2" fill="none" stroke-linecap="round"')
        }
      }
    }
    for(const q of arranged){
      const [x,y]=anchor(q),shaftPin=transit(q)
      const main=q===ui.to, start=q===ui.from, high=used(q)||q===focus
      let name=shaftPin?q.name.replace(/^(Stairs|Elevator)/,''):text(q)
      let width=Math.min(W*.46,Math.max(35,Math.ceil(fitText.measureText(name).width)+(shaftPin?30:13)))
      const rx=width/2, ry=h/2
      const clip=(n,a,b)=>Math.max(a,Math.min(b,n))
      let bx,by,score=Infinity
      function consider(X,Y){
        X=clip(X,rx+3,W-rx-3);Y=clip(Y,ry+3,H-ry-3)
        let cost=Math.hypot(X-x,Y-y)+((!shaftPin&&Math.abs(X-x)<rx&&pinSpots.some(([u,v])=>Math.abs(u-x)<5&&Math.abs(v-y)>0&&Math.abs(v-y)<h*1.75))?14:0)
        if(cost>=score)return
        for(const [u,v,ww] of occupied){
          const dx=(ww+width)/2+2-Math.abs(X-u),dy=h+2-Math.abs(Y-v)
          if(dx>0&&dy>0)cost+=5000+dx*dy
        }
        if(cost>=score)return
        for(const [u,v] of pinSpots)if(Math.abs(X-u)<rx+3&&Math.abs(Y-v)<ry+3)cost+=170
        for(const [u,v] of segs)if(Math.abs(X-u)<rx+4&&Math.abs(Y-v)<ry+4)cost+=18
        if(cost<score){score=cost;bx=X;by=Y}
      }
      // Keep aligned rows visually ordered, particularly the tightly spaced C wing.
      const sign=y<=H/2?-1:1
      for(let direction of [x<W/2?-1:1,x<W/2?1:-1])consider(x+direction*(rx+7),y)
      for(let row=0;row<=4;row++){
        for(const dir of [sign,-sign])for(let dx of [0,-1,1,-2,2,-3,3,-4,4])
          consider(x+dx*width*.45,y+dir*(ry+6+row*(h+3)))
        for(let dir of [-1,1])consider(x+dir*(rx+7+row*width),y)
      }
      if(score>=5000)for(let u=rx+3;u<=W-rx;u+=6)for(let v=ry+3;v<=H-ry;v+=5)consider(u,v)
      occupied.push([bx,by,width])
      const color=main?'#cb462c':start?'#007858':shaftPin?(high?'#6240ac':'#495c6e'):high?'#007858':'#667e80'
      const filled=main||start||shaftPin||high
      const label=describe(q)+' · '+subtitle(q)
      strokes+=ln([x,y],[bx,by],color,1.15)
      let inside=rect(-rx,-ry,width,h,filled?color:'#ffffff',filled?color:'#bfd1ce',5)
      if(shaftPin)inside+=svg('g','transform="translate('+(-rx+5)+' -7) scale(.58)" fill="none" stroke="white" stroke-width="2.3" stroke-linejoin="round"',glyphs[q.t==='elevator'?'Lift':'Stairs'])
      const maxWidth=width-(shaftPin?24:8)
      inside+=svg('text','x="'+(shaftPin?8:0)+'" y="'+fs*.34+'" font-size="'+fs+'" fill="'+(filled?'white':'#2a434b')+'" font-weight="700" text-anchor="middle" '+(fitText.measureText(name).width>maxWidth?'textLength="'+maxWidth+'" lengthAdjust="spacingAndGlyphs"':''),esc(name))
      const click=shaftPin?'data-action="transit"':'data-action="room"'
      const attrs='class="atlaspin" role="button" tabindex="0" aria-label="'+esc(label)+'" '+click+' data-i="'+q.i+'" transform="translate('+bx+' '+by+')"'
      labels+=svg('g',attrs,svg('title','',esc(label))+inside)
    }
    if(line.length>1)bg+=poly(line,'#ffffff',10)+poly(line,'#007c60',6.5)+arrows
    if(line.length)bg+=circ(line[0],5.2,'white','#007c60',3)+circ(line.at(-1),5.5,'#007c60','#fff',2)
    for(const q of arranged.reverse()){
      let main=q===ui.to,mark=q===ui.from||main||used(q)||q===focus
      const color=main?'#e14930':transit(q)?(mark?'#643dac':'#405c72'):mark?'#007858':'#749397'
      if(main)dots+=circ(anchor(q),10,'#f65d392e','#dc452c',1.5)
      dots+=circ(anchor(q),mark?5.2:2.9,color,'white',mark?1.7:1)
    }
    if(focus?.t==='corridor'&&Geo.inside(b,focus))dots+=circ(anchor(focus),7,'#fff','#007e62',3)
    el.innerHTML='<svg viewBox="0 0 '+W+' '+H+'" role="group" aria-label="'+esc(building(b)+' · '+floor(f))+'">'+bg+strokes+dots+labels+'</svg>'
  }
  const resize=new ResizeObserver(()=>requestAnimationFrame(plot))
  function update(){
    resize.disconnect()
    const leg=ui.result?.legs[ui.leg],step=steps[ui.step]
    let b=ui.plan?.b||leg?.q.b,f=ui.plan?.f||leg?.q.f
    const guide=!!(step&&ui.result&&ui.step>=0)
    const gate=b==='Gate'
    box.hidden=!b||ui.page!=='map'
    map.classList.toggle('split',!box.hidden&&!gate)
    map.classList.toggle('takeover',!box.hidden&&ui.fullPlan&&!gate)
    box.classList.toggle('gateonly',gate)
    if(box.hidden){box.innerHTML='';active=null;return}
    const focus=ui.plan?.q||step?.q
    active={b,f,leg,focus}
    const final=leg&&sameLevel(leg.q,ui.to),origin=leg&&sameLevel(leg.q,ui.from)
    const label=step?step.title:final?text(ui.to):origin?text(ui.from):focus?text(focus):leg&&transit(leg.last)?shaft(leg.last):t('floorPlan')
    const mode=guide?(ui.step+1)+' / '+steps.length:final?t('destFloor'):origin?t('fromFloor'):leg?t('midFloor'):t('floorPlan')
    const main=gate?t('gate'):building(b)+' · '+floor(f)
    const other=ui.result?ui.result.legs.filter(l=>l.q.b!=='Gate'):[]
    const done=ui.step===steps.length-1
    const toggles=gate?'':ib('grow-plan',t(ui.fullPlan?'shrinkPlan':'expandPlan'),ui.fullPlan?'Shrink':'Expand','icon')
    const close=ib(guide?'finish':'hide-plan',t(guide?'fitRoute':'hidePlan'),'X')
    const nav=guide?'<div class="travel">'+ib('previous',t('previous'),'ChevronRight','icon back',ui.step===0?'disabled':'')+
       '<span>'+esc(step.sub)+'</span>'+(done?ib('finish',t('ok'),'Check','icon'):ib('next',t('next'),'ChevronRight','icon'))+'</div>':''
    let tabs=''
    if(leg&&other.length>1&&!guide){
      tabs='<div class="stoplist" role="group" aria-label="'+t('selectFloor')+'">'+other.map((v,i)=>(i?icon('ChevronRight'):'')+
        acts('leg',subtitle(v.q),shortPlace(v.q),v.index===ui.leg?'stop on':'stop','data-i="'+v.index+'" aria-pressed="'+(v.index===ui.leg)+'"')).join('')+'</div>'
    }else if(!leg&&!gate){
      tabs='<div class="stoplist">'+Object.keys(graph.planes[b]).map(k=>acts('browse-plan',floor(k),shortLevel(k),k===f?'stop on':'stop','data-b="'+b+'" data-f="'+k+'"')).join('')+'</div>'
    }
    if(leg&&!guide&&other.length>2){
      const pos=other.indexOf(leg)
      const jump=(n,iconTitle)=>ib('leg',t(iconTitle),'ChevronRight','icon jump '+(n<pos?'back':''),other[n]?'data-i="'+other[n].index+'"':'disabled')
      const title=shortPlace(leg.q)+' ('+(pos+1)+'/'+other.length+')'
      tabs='<div class="longStops">'+tabs+'</div><div class="compactStops">'+jump(pos-1,'prevFloor')+
        picker('select-stop',t('selectFloor'),title,other.map((v,l)=>option(v.index,(l+1)+' · '+subtitle(v.q),leg.index)).join(''))+jump(pos+1,'nextFloor')+'</div>'
    }
    const helper=leg&&leg.after&&leg.after.b===b&&transit(leg.last)?landingTitle(leg.last,leg.after)+' · '+shaft(leg.last):
      leg&&leg.after&&leg.after.b!=='Gate'?t('link',building(leg.after.b)):final?nearRooms(ui.to,8).slice(0,2).map(text).join(' · '):''
    const info=!guide&&helper?'<span class="aux">'+esc(final?t('arriveBy',helper):helper)+'</span>':''
    box.innerHTML='<div class="atlas-controls">'+toggles+close+'</div><div class="floorInfo"><div class="floor-ref"><span>'+esc(mode)+'</span><strong>'+esc(main)+'</strong></div>'+
      '<div class="floorTitle '+(final&&!guide?'dest':'')+'">'+icon(step?.key||(final?'MapPin':origin?'CircleDot':'Layers'))+esc(label)+'</div>'+info+tabs+nav+
      (!gate?'<p class="planNote">'+t('planNote')+'</p>':'')+'</div>'+(!gate?'<div class="drawing"></div>':'')
    const el=box.querySelector('.drawing')
    if(el){resize.observe(el);plot()}
    const stops=box.querySelector('.stoplist'),chosen=stops?.querySelector('.on')
    if(chosen){stops.scrollTop=chosen.offsetTop-stops.offsetTop-stops.clientHeight/2+chosen.clientHeight/2;stops.scrollLeft=chosen.offsetLeft-stops.offsetLeft-stops.clientWidth/2+chosen.clientWidth/2}
  }
  document.fonts.ready.then(plot)
  box.addEventListener('keydown',e=>{
    if(!e.target.matches('.atlaspin')||!['Enter',' '].includes(e.key))return
    e.preventDefault();handleButton(e.target)
  })
  return {update}
})()
