/* Split the original graph path at changes of building and level. An intermediate
   landing is a floor to inspect, never an instruction to leave the stairs. */
const transit=q=>q?.t==='stair'||q?.t==='elevator'
const shaft=q=>t(q.t==='elevator'?'lift':'stairs')+' '+q.name.replace(/^(Stairs|Elevator)/,'')
const sameLevel=(a,b)=>!!a&&!!b&&a.b===b.b&&a.f===b.f
const floorIndex=f=>f==='lowerLevel'?0:Number(f.slice(5))
const shortLevel=f=>f==='lowerLevel'?(lang===3?'지하':lang===1?'地下':'LL'):floorIndex(f)+(lang===3?'층':lang===1?'楼':'F')
const shortPlace=q=>q.b==='Gate'?t('gate'):q.b+' · '+shortLevel(q.f)
const distance=(q,r)=>Math.hypot(r.xyz[0]-q.xyz[0],r.xyz[1]-q.xyz[1])
const nearRooms=(q,limit=8)=>rooms.filter(a=>a!==q&&sameLevel(a,q)&&distance(a,q)<=limit).sort((a,b)=>distance(a,q)-distance(b,q))
function asLegs(path){
  const legs=[]
  for(const q of path){
    if(!sameLevel(legs.at(-1)?.q,q))legs.push({q,points:[],index:legs.length})
    legs.at(-1).points.push(q)
  }
  return legs.map((leg,i)=>({...leg,first:leg.q,last:leg.points.at(-1),before:legs[i-1]?.points.at(-1),after:legs[i+1]?.q}))
}
function landingTitle(a,b){
  return t(floorIndex(a.f)<floorIndex(b.f)?'up':'down',floor(b.f))
}
// Only describe turns on long, straight corridor runs. Do not infer door
// orientation from the last line between the hallway and a classroom.
function cornerHints(leg){
  let p=leg.points.filter((v,i,a)=>!i||distance(v,a[i-1])>.1),turns=[]
  for(let i=1;i<p.length-1;i++){
    const q=p[i]
    if(q.t!=='corridor'||q.name.startsWith('connect'))continue
    let j=i-1,k=i+1
    while(j>0&&distance(q,p[j])<7)j--
    while(k<p.length-1&&distance(q,p[k])<7)k++
    if(distance(q,p[j])<7||distance(q,p[k])<7||p[k].t!=='corridor'||p[j].t!=='corridor')continue
    const [x,y]=q.xyz,ax=x-p[j].xyz[0],ay=y-p[j].xyz[1],bx=p[k].xyz[0]-x,by=p[k].xyz[1]-y
    const dot=(ax*bx+ay*by)/distance(q,p[j])/distance(q,p[k])
    const ref=nearRooms(q,6.2)[0]
    if(!ref||Math.abs(dot)>.28||[leg.first,leg.last].includes(ref))continue
    if(turns.length&&distance(turns.at(-1).q,q)<12)continue
    turns.push({q,left:ax*by-ay*bx>0,title:t(ax*by-ay*bx>0?'leftTurn':'rightTurn',text(ref))})
  }
  return turns
}
function buildSteps(route){
  const out=[],legs=route.legs
  function add(i,q,key,title,sub=subtitle(q)){
    out.push({leg:i,q,key,title,sub})
  }
  add(0,legs[0].first,'CircleDot',t('go',text(legs[0].first)),legs[0].q.b==='Gate'?t('gate'+(legs[0].after?.b||'Hint')):subtitle(legs[0].first))
  for(const {index:i,first:q,last,before,after,points} of legs){
    if(before&&q.b!==before.b&&q.b!=='Gate'){
      const door=points.find(n=>n.t==='classroom'&&n.name!=='ENTRANCE'&&n!==route.path.at(-1))
      let title=before.b==='Gate'?(door?t('enterVia',building(q.b),text(door)):t('enter',building(q.b))):t('link',building(q.b))
      add(i,q,'Signpost',title,before.b==='Gate'?subtitle(q):t('connection',before.b,q.b)+' · '+floor(q.f))
    }
    if(q.b==='Gate')continue
    if(before&&before.b===q.b&&transit(q)){
      const intermediate=i>1&&legs[i-1].points.length===1&&legs[i-2].q.b===q.b&&legs[i-2].last.name===q.name
      if(!intermediate){
        let dest=i
        while(legs[dest].points.length===1&&legs[dest+1]?.q.b===q.b&&legs[dest+1].q.name===q.name)dest++
        const end=legs[dest].first
        add(dest,end,q.t==='elevator'?'Lift':'Stairs',landingTitle(before,end)+' · '+shaft(q),building(q.b)+' · '+floor(before.f)+' → '+floor(end.f))
        if(dest!==i)continue
      }else if(points.length===1)continue
    }
    const turns=cornerHints(legs[i])
    for(const hint of turns)add(i,hint.q,hint.left?'CornerUpLeft':'CornerDownRight',hint.title)
    if(after&&after.b!=='Gate'&&after.b!==q.b&&distance(q,last)>10&&q.f!=='level1')
      add(i,points.find(n=>n.name.startsWith('connectToBuilding'))||last,'Footprints',t('nextLink',t('connection',q.b,after.b)))
    if(after&&after.b===q.b&&transit(last)&&distance(q,last)>3)
      add(i,last,'Footprints',t('wayTo',shaft(last)))
    else if(!after&&distance(q,last)>7&&!turns.length)
      add(i,points[Math.floor(points.length/2)],'Footprints',t('wayTo',text(last)))
    if(after?.b==='Gate')add(i,last,'Signpost',t('outside'))
  }
  const last=route.path.at(-1),near=nearRooms(last,8)[0]
  add(legs.length-1,last,'MapPin',t('arrive',text(last)),subtitle(last)+(near?' · '+t('arriveBy',text(near)):''))
  return out
}

// Gate faces the clock tower. Left and right wings use the same quarter turn
// as the map data. Shared points on a bridge must map to the very same pixel.
const Geo=(()=>{
  const blocks={A:[-70,-24,-33,18], B:[27,66,-33,15], C:[-26,26,24,60],Gate:[-8,8,-52,-47]}
  const local=(b,x,y)=>b==='A'?[-26-(y-18)*.76,-6+(x-22)*1.06]:
    b==='B'?[27-(y+30)*.78,-6+(x-22)*1.06]:b==='C'?[50-y*1.04,24+(x-65)*.8]:[0,-49]
  function pos(q){
    const [x,y]=q.xyz
    if(x===-30&&y===-30)return [0,-49]
    if(y<=-30)return local('B',x,y)
    if(x>=65)return local('C',x,y)
    if(q.name.startsWith('connectToBuilding')&&x>42){
      const f=floorIndex(q.f)
      let a=local('A',42,f===1?20:f===2?47.8:55),b=local('C',65,f===1?26:f===2?57.5:55)
      let u=(x-42)/23
      return [a[0]+u*(b[0]-a[0]),a[1]+u*(b[1]-a[1])]
    }
    return local(q.b==='Gate'?'A':q.b,x,y)
  }
  const inside=(b,q)=>{
    const [x,y]=q.xyz
    return q.b===b&&(b==='A'?x<=42&&y>=10:b==='C'?x>=65:b==='B'?y<=-30:x===-30)
  }
  const corridors=(list)=>{
    const groups={}
    for(const q of list.filter(q=>q.t==='corridor')){
      const id=q.b+'_'+q.f+'_'+q.name.replace(/-p\d+$/,'')
      ;(groups[id]??=[]).push(q)
    }
    return Object.values(groups)
  }
  return {blocks,local,pos,inside,corridors}
})()
