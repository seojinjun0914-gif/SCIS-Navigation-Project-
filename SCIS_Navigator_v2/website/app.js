'use strict'
const $=s=>document.querySelector(s)
const panels=$('#panel'), popup=$('#popup'), modal=$('#modal'), sheet=$('#sheet')
const mobile=()=>matchMedia('(max-width:830px)').matches
const esc=q=>String(q??'').replace(/[&<>"']/g,ch=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'})[ch])
const icon=k=>'<svg aria-hidden="true" viewBox="0 0 24 24">'+(glyphs[k]||glyphs.MapPin)+'</svg>'
const translations=['English','中文','Français','한국어']
const t=(key,...args)=>(copyText[key]?.[lang]??key).replace(/\{(\d+)\}/g,(_,i)=>args[i]??'')
const text=(q)=>poi[q.name]?.[lang===3?6:lang]||q.name
const building=b=>b==='Gate'?t('gate'):t('bld',b)
const floor=f=>f==='all'?t('allf'):f==='lowerLevel'?t('lowerLevel'):t('level',f.slice(5))
const subtitle=q=>q.b==='Gate'?t('level',1):building(q.b)+' · '+floor(q.f)
const nameField=q=>q?text(q)+(q.name==='CANTEEN'?' · '+floor(q.f):''):''
const storage={
  get(k,d){try{return JSON.parse(localStorage.getItem('scis-map-v1/'+k)??'null')??d}catch{return d}},
  set(k,v){try{localStorage.setItem('scis-map-v1/'+k,JSON.stringify(v));return true}catch{return false}}
}
let lang=Number(storage.get('language',0))
if(![0,1,2,3].includes(lang))lang=0
const saved=new Set([storage.get('saved',[])].flat().filter(s=>typeof s==='string'))
const ui={leg:-1,plan:null,fullPlan:false,page:'map',mode:'3D',floor:'all',from:null,to:null,lift:false,closed:false,search:'',building:'all',filter:'all',active:null,pending:false,result:null,step:-1}
let graph,nodes=[],rooms=[],floors=[],gate,steps=[],counter,server=false,sessionKnown=false,requestId=null,timer,toastId,focused=null,choices=[],cursor=-1,returnTo='to'
const colors=[['#007955','#e0f5ea'],['#3868bf','#e9f0ff'],['#c4690b','#fff0db'],['#8050bd','#f2ebfc'],['#cf495d','#ffe9ec']]
const kids=['LOWER SCHOOL LIBRATY','CANTEEN','THEATER','SCHOOL CLINIC','US Gym','WELCOMECENTER']
const acts=(a,label,content,cls='icon',extra='')=>'<button type="button" aria-label="'+esc(label)+'" title="'+esc(label)+'" class="'+cls+'" data-action="'+a+'" '+extra+'>'+content+'</button>'
const ib=(a,label,key,cls,extra)=>acts(a,label,icon(key),cls,extra)
const option=(k,v,chosen)=>'<option value="'+esc(k)+'" '+(k===chosen?'selected':'')+'>'+esc(v)+'</option>'
const optionList=(arr,value,show)=>arr.map(k=>option(k,show(k),value)).join('')
const toggle=(action,label,state)=>'<button type="button" class="switchline" data-action="'+action+'" role="switch" aria-checked="'+state+'">'+(action==='lift'?icon('Accessibility'):icon('RouteOff'))+'<span>'+label+'</span><span class="switch"></span></button>'
const picker=(id,label,active,items,cls='',symbol='')=>'<label class="picker '+cls+'">'+(symbol?icon(symbol):'')+'<span>'+esc(active)+'</span>'+icon('ChevronDown')+'<select aria-label="'+esc(label)+'" id="'+id+'">'+items+'</select></label>'
const sorted=(a,b)=>text(a).localeCompare(text(b),['en','zh','fr','ko'][lang],{numeric:true})||floors.indexOf(a.f)-floors.indexOf(b.f)
const fit=(p='normal')=>{if(p==='compact')panels.scrollTop=0;sheet.classList.toggle('open',p==='open');sheet.classList.toggle('compact',p==='compact');$('#handle').setAttribute('aria-label',t(p==='open'?'collapse':'expand'));$('#handle').setAttribute('aria-expanded',String(p==='open'))}
function toast(msg){clearTimeout(toastId);$('#toast').textContent=msg;$('#toast').classList.add('show');toastId=setTimeout(()=>$('#toast').classList.remove('show'),3300)}
function header(){
  document.documentElement.lang=['en','zh-CN','fr','ko'][lang]
  $('#header').innerHTML='<button class="brand" data-action="home"><img src="'+(document.querySelector('link[rel=icon]')?.href||"logo.svg")+'" alt=""><b>SCIS</b><i></i><span>'+t('nav')+'</span></button>'+
    '<nav>'+[['map','Map'],['dir','BookOpen'],['saved','Bookmark']].map(([k,ic])=>acts(k,t(k),icon(ic)+t(k),ui.page===k?'on':'',ui.page===k?'aria-current="page"':'')).join('')+'</nav>'+
    '<div class="tools row"><label class="lang">'+icon('Globe')+'<span>'+translations[lang]+'</span>'+icon('ChevronDown')+'<select id="language" aria-label="'+t('language')+'">'+translations.map((t,i)=>option(i,t,lang)).join('')+'</select></label><i></i>'+ib('help',t('help'),'CircleHelp')+'</div>'
}
function toolbar(){
  $('#toolbar').innerHTML=picker('floor',t('floor'),floor(ui.floor),optionList(['all',...floors],ui.floor,floor),'control','Layers')+
  '<div class="toggle">'+['2D','3D'].map(m=>acts('mode',m,icon(m==='3D'?'Box':'Map')+m,ui.mode===m?'on':'','data-mode="'+m+'" aria-pressed="'+(ui.mode===m)+'"')).join('')+'</div>'
  $('#maptools').innerHTML=(ui.mode==='3D'?'<div class="tower rotate">'+ib('rotate',t('rotate'),'Rotate3D','tool')+'</div>':'')+
  '<div class="tower">'+ib('plus',t('plus'),'Plus','tool')+'<hr>'+ib('minus',t('minus'),'Minus','tool')+'</div><div class="tower">'+ib('reset',t('reset'),'Scan','tool')+'</div>'
  $('#guidance').innerHTML=(ui.floor!=='all'?acts('allfloor',ui.result?t('fitRoute'):t('allf'),icon('Layers')+(ui.result?t('fitRoute'):t('allf')),'outline'):'<div class="note">'+icon('Hand')+t(ui.mode==='3D'?'motion':'pan')+'<span>·</span>'+t('scroll')+'</div>')
  if(ui.result&&!ui.plan&&ui.leg<0){
    $('#guidance').innerHTML=acts('reveal',t('floorPlan'),icon('Layers')+t('floorPlan'),'outline')
  }
  $('#map').setAttribute('aria-label',t('nav'));$('#model').setAttribute('aria-label',t('mapHelp'))
}
function mark(q){
  const spec=poi[q.name], choice=spec?.[4]??({A:0,B:1,C:2}[q.b]??0)
  return '<span class="mark" style="--dye:'+colors[choice][0]+';--wash:'+colors[choice][1]+'">'+icon(spec?.[3]||'DoorClosed')+'</span>'
}
const bookmark=q=>ib('save',(saved.has(q.key)?t('remove'):t('save'))+' '+nameField(q),'Bookmark','icon'+(saved.has(q.key)?' saved':''),'data-i="'+q.i+'" aria-pressed="'+saved.has(q.key)+'"')
const detail=q=>'<span><strong>'+esc(text(q))+'</strong><small>'+esc(subtitle(q))+'</small></span>'
const row=(q,pick=false,idx=-1)=>'<div class="place" '+(pick?'id="opt'+idx+'" role="option" aria-selected="false"':'')+'><button type="button" class="placebtn" data-action="'+(pick?'choose':'select')+'" data-i="'+q.i+'" '+(pick?'tabindex="-1"':'')+'>'+mark(q)+detail(q)+'</button>'+(pick?'':bookmark(q))+'</div>'
const popular=()=>kids.map(n=>rooms.find(q=>q.name===n&&q.f!=='lowerLevel')).filter(Boolean)
function field(which){
  let start=which==='from',label=t(start?'start':'end'),q=ui[which]
  return '<div class="field"><span class="pin '+(start?'start':'end')+'">'+(start?'':icon('MapPin'))+'</span><label for="'+which+'"><span class="small">'+label+'</span><input id="'+which+'" type="text" role="combobox" aria-autocomplete="list" aria-controls="results" aria-expanded="false" autocomplete="off" spellcheck="false" placeholder="'+t('findroom')+'" value="'+esc(nameField(q))+'"></label>'+(q?ib('erase',t('clearField')+' · '+label,'X','icon erase','data-which="'+which+'"'):'')+'</div>'
}
function planner(){
  return '<div class="spread title"><h1>'+t('title')+'</h1><div class="row">'+ib('options',t('alt'),'SlidersHorizontal')+ib('clear',t('clear'),'RotateCcw')+'</div></div>'+
    '<div class="entry"><div class="fields">'+field('from')+field('to')+ib('swap',t('reverse'),'ArrowUpDown','icon','id="swap"')+'</div><div id="results" class="results" role="listbox" hidden></div></div>'+
    toggle('lift',t('elevator'),ui.lift)+(ui.closed?'<div class="alert">'+icon('Info')+t('blocked')+'</div>':'')+
    '<button class="primary" id="find" data-action="find" '+(ui.pending?'disabled':'')+'>'+icon('Route')+t(ui.pending?'loading':'find')+'</button>'+
    '<div class="spread sub"><h2>'+t('popular')+'</h2><button class="link" data-action="dir">'+t('all')+icon('ChevronRight')+'</button></div>'+
    '<div id="popular">'+popular().map(q=>row(q)).join('')+'</div>'
}
function normalize(q){return String(q).toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g,'').normalize('NFC').replace(/[^a-z0-9가-힣ㄱ-ㅎㅏ-ㅣ\u3400-\u9fff]+/g,' ').trim()}
function matches(q,term){
  const query=normalize(term)
  const info=normalize([q.name,...(poi[q.name]||[]).slice(0,3),poi[q.name]?.[5]||'',poi[q.name]?.[6]||'',q.b+'동',q.b,q.f,building(q.b),floor(q.f),'building '+q.b].join(' '))
  return query.split(/ +/).every(part=>info.includes(part))||info.replaceAll(' ','').includes(query.replaceAll(' ',''))
}
function rank(rooms,term){
  const s=normalize(term).replaceAll(' ','')
  const score=q=>[text(q),q.name].reduce((r,name)=>{let n=normalize(name).replaceAll(' ','');return Math.min(r,n===s?0:n.startsWith(s)?1:2)},2)
  return rooms.filter(q=>matches(q,term)).sort((a,b)=>score(a)-score(b)||sorted(a,b))
}
function optionItems(which,input=''){
  const box=$('#results'),el=$('#'+which)
  if(!box||!el)return
  const pinned=rooms.filter(q=>saved.has(q.key))
  choices=input.trim()?rank(rooms,input):[...new Set([gate,...pinned,...popular(),...rooms.slice().sort(sorted)])]
  cursor=-1;box.innerHTML=choices.map((q,i)=>row(q,true,i)).join('')||'<p class="small">'+t('nomatch')+'</p>'
  box.hidden=false;el.setAttribute('aria-expanded','true');el.removeAttribute('aria-activedescendant')
  box.style.top=(el.closest('.field').offsetTop+el.closest('.field').offsetHeight)+'px'
  box.scrollTop=0
}
function complete(which){
  let list=rank(rooms,$('#'+which).value),q=list[0]
  if(!q||!$('#'+which).value.trim()||list.filter(r=>text(q)===text(r)).length>1)return null
  return q
}
function hideChoices(){
  const box=$('#results')
  if(box)box.hidden=true
  if(focused&&$('#'+focused)){
    let el=$('#'+focused);el.value=nameField(ui[focused]);el.setAttribute('aria-expanded','false');el.removeAttribute('aria-activedescendant')
  }
  focused=null;cursor=-1;choices=[]
}
function directory(){
  let all=ui.page==='dir',b=ui.building
  return '<div class="spread title"><h1>'+t(ui.page)+'</h1>'+ib('map',t('back'),'X')+'</div>'+
    '<label class="search">'+icon('Search')+'<input id="query" type="search" value="'+esc(ui.search)+'" placeholder="'+t('search')+'" aria-label="'+t('search')+'" autocomplete="off"></label>'+
    (all?'<div class="filters row">'+picker('build-filter',t('allb'),b==='all'?t('allb'):building(b),optionList(['all',...Object.keys(graph.planes)],b,x=>x==='all'?t('allb'):building(x)))+picker('dir-floor',t('floor'),floor(ui.filter),optionList(['all',...(b==='all'?floors:Object.keys(graph.planes[b]))],ui.filter,floor))+'</div>':'')+'<div id="listing"></div>'
}
function lists(){
  const all=ui.page==='dir',items=rank(rooms.filter(q=>all?((ui.building==='all'||q.b===ui.building)&&(ui.filter==='all'||q.f===ui.filter)):saved.has(q.key)),ui.search)
  $('#listing').innerHTML='<div class="spread caption"><h2>'+t('labels')+' ('+items.length+')</h2><span class="small">'+(all?'':t('savedHere'))+'</span></div>'+
    (items.length?items.map(q=>row(q)).join(''):'<div class="empty">'+t(!all&&!saved.size?'empty':'nomatch')+'</div>'+(!all?'<button data-action="dir" class="primary">'+t('browse')+'</button>':''))
}
function setTarget(k,q){
  invalidate();hideChoices();ui[k]=q;ui.page='map';returnTo='to'
  if(ui.floor!=='all'&&q&&ui.floor!==q.f)ui.floor='all'
  CampusView.reset();fit();render()
}
function selectPlace(q){
  let dest=returnTo
  if(!ui.from&&ui.to)dest='from'
  if(q===ui[dest==='from'?'to':'from']){showPlace(q);fit('compact');return}
  setTarget(dest,q)
}
function invalidate(){
  clearTimeout(timer);ui.pending=false;requestId=null;ui.result=null;ui.step=-1;ui.leg=-1;ui.plan=null;ui.fullPlan=false;steps=[];popup.hidden=true
}
function directions(){
  let r=ui.result;steps=buildSteps(r)
  let stairs=steps.some(s=>s.key==='Stairs'),elev=steps.some(s=>s.key==='Lift')
  const chip=(i,k)=>'<span class="tag">'+icon(i)+t(k)+'</span>'
  const notice=k=>'<div class="alert">'+icon('TriangleAlert')+'<span>'+t(k)+'</span></div>'
  return '<div class="spread title result-title"><h1>'+t('directions')+'</h1>'+acts('expand',t('step'),icon('ChevronUp')+t('step'),'reopen')+ib('edit',t('change'),'X')+'</div>'+
    '<div class="itinerary"><h2>'+esc(nameField(ui.from))+' → '+esc(nameField(ui.to))+'</h2><p>'+esc(subtitle(ui.to))+'</p><div class="row">'+(stairs?chip('Stairs','stairs'):'')+(elev?chip('Lift','lift'):'')+(!stairs&&!elev?chip('Footprints',sameLevel(ui.from,ui.to)?'sameLevel':'nostair'):'')+'</div>'+
    '<button class="primary guide-start" data-action="step" data-i="0">'+icon('Navigation')+t('startGuide')+'</button></div>'+
    (ui.lift&&stairs?notice('warning'):'')+(r.blocked?notice('blocked'):'')+(r.unavailable?notice('unavail'):'')+
    '<div class="spread caption"><h2>'+t('step')+'</h2><button class="link" data-action="edit">'+t('change')+'</button></div><p class="small">'+t('highlight')+'</p><div id="steps">'+
    steps.map((step,i)=>'<button type="button" data-action="step" data-i="'+i+'" class="step '+(ui.step===i?'on':'')+'"><span class="mark">'+icon(step.key)+'</span><span><strong>'+esc(step.title)+'</strong><small>'+esc(step.sub)+'</small></span></button>').join('')+'</div>'+
    '<div class="row result-actions"><button class="outline" data-action="swap">'+icon('ArrowUpDown')+t('reverse')+'</button><button class="primary" data-action="clear">'+t('new')+'</button></div>'
}
function pathFor(table,start,end){
  if(!table||table[1][end]==null)return null
  let path=[],i=end
  while(i!=null&&i>=0&&path.length<=nodes.length){
    path.unshift(i);if(i===start)return {path,cost:table[1][end],blocked:ui.closed}
    i=table[0][i]
  }
  return null
}
function received(r){
  ui.pending=false;clearTimeout(timer);requestId=null
  if(!r||r.error||!Array.isArray(r.path)||r.path[0]!==ui.from.i||r.path.at(-1)!==ui.to.i){
    render();toast(t(r?.error==='service'?'error':'noRoute'));return
  }
  const path=r.path.map(i=>nodes[i])
  ui.result={...r,path,legs:asLegs(path)}
  ui.leg=ui.result.legs.findLastIndex(l=>l.q.b!=='Gate')
  ui.fullPlan=false;ui.plan=null;ui.page='map';ui.step=-1;ui.floor='all'
  CampusView.reset();fit(mobile()?'compact':'normal');render()
}
function findRoute(){
  if(ui.pending)return
  if(focused&&$('#'+focused).value!==nameField(ui[focused])){
    let q=complete(focused)
    if(q)ui[focused]=q
    else{toast(t('missing'));return}
  }
  hideChoices()
  if(!ui.from||!ui.to){$('#'+(!ui.from?'from':'to')).focus();return}
  if(ui.from===ui.to){toast(t('different'));$('#to').focus();return}
  if(server){
    ui.pending=true;requestId=Date.now().toString(36)+'-'+Math.random().toString(36).slice(2)
    send('setComponentValue',{dataType:'json',value:{id:requestId,start:ui.from.i,end:ui.to.i,lift:ui.lift,lang:['en','zh','fr','ko'][lang]}})
    timer=setTimeout(()=>received({error:'service'}),18000);render()
  }else received(pathFor(graph.routes[Number(ui.lift)+2*Number(ui.closed)][ui.from.i],ui.from.i,ui.to.i))
}
function showDialog(which){
  const options=which==='options'
  const txt=(s)=>'<p>'+t(s)+'</p>',head=k=>'<h3>'+t(k)+'</h3>'
  modal.innerHTML='<div class="spread"><h2>'+t(options?'alt':'help')+'</h2>'+ib('close',t('close'),'X')+'</div>'+
  (options?toggle('lift',t('elevator'),ui.lift)+txt('rule')+(!server?toggle('avoid',t('avoid'),ui.closed)+txt('preview'):''):
   head('title')+txt('usage')+txt('mapHelp')+head('elevator')+txt('rule')+head('data')+txt('notePlan')+txt('note')+
   (!server?txt('aboutPreview'):'')+'<p><a target="_blank" rel="noopener noreferrer" href="https://maps.app.goo.gl/2cq2XVDDU6D6Qiet8">'+t('view360')+'</a></p>'+
   (counter?'<p>'+t('visits')+' · '+esc(counter)+'</p>':'')+
   '<p><a target="_blank" rel="noopener noreferrer" href="https://scis-campus-navigation-ufguztqdqytt9jbaudhepn.streamlit.app/">'+t('original')+'</a></p>')+
  '<button class="primary" data-action="close">'+t('ok')+'</button>'
  if(!modal.open)modal.showModal()
}
function showPlace(q){
  if(!q){popup.hidden=true;return}
  if(typeof q==='string'){showBuilding(q);return}
  popup.innerHTML='<div class="detail">'+mark(q)+'<div>'+detail(q)+'</div>'+bookmark(q)+ib('dismiss',t('close'),'X')+'</div>'+
    '<button class="primary" data-action="dest" data-i="'+q.i+'">'+icon('MapPin')+t('placeTo')+'</button>'+
    '<div class="spread">'+acts('origin',t('placeFrom'),t('placeFrom'),'link','data-i="'+q.i+'"')+acts('floor-room',t('floorView'),t('floorView'),'link','data-i="'+q.i+'"')+'</div>'
  popup.hidden=false
}
function showBuilding(b){
  if(b==='Gate'){showPlace(gate);return}
  popup.innerHTML='<div class="spread"><h2>'+building(b)+'</h2>'+ib('dismiss',t('close'),'X')+'</div><span class="small">'+t('choices')+'</span>'+
  Object.keys(graph.planes[b]).map(f=>'<button class="choice" data-action="level" data-b="'+b+'" data-f="'+f+'">'+icon('Layers')+'<span>'+floor(f)+'</span><small>'+rooms.filter(q=>q.b===b&&q.f===f).length+'</small>'+icon('ChevronRight')+'</button>').join('')+
  '<button class="primary" data-action="listbuilding" data-b="'+b+'">'+t('browse')+'</button>';popup.hidden=false
}
function updateMap(){
  if(ui.result)steps=buildSteps(ui.result)
  toolbar()
  Atlas.update()
  CampusView.set({...ui,nodes,planes:graph.planes,path:ui.result?.path,pick:showPlace,name:text,building,esc,icon,t,shortPlace,shaft,stepNode:steps[ui.step]?.q})
}
function render(keep=false){
  let scroll=keep?panels.scrollTop:0
  popup.hidden=true;hideChoices();header()
  panels.innerHTML=ui.page!=='map'?directory():ui.result?directions():planner()
  if(ui.page!=='map')lists()
  panels.scrollTop=scroll
  updateMap()
}
function page(p,b='all'){
  if(p==='map'){fit(ui.result&&mobile()?'compact':'normal');ui.page=p}
  else{fit('open');ui.page=p;ui.search='';ui.building=b;ui.filter='all'}
  render()
}
function level(f,q,b){
  ui.floor=f;popup.hidden=true;CampusView.reset()
  ui.plan=null;ui.fullPlan=false
  if(f==='all'){
    ui.leg=ui.result?ui.result.legs.findLastIndex(l=>l.q.b!=='Gate'):-1
  }else{
    const key=q?.b||b
    ui.leg=ui.result?.legs.findLastIndex(l=>l.q.f===f&&l.q.b!=='Gate'&&(!key||l.q.b===key))??-1
    if(ui.leg===-1&&key&&key!=='Gate')ui.plan={b:key,f,q}
  }
  if((q||b)&&mobile())fit('compact')
  updateMap()
}
function save(q){
  const removing=saved.has(q.key)
  if(removing)saved.delete(q.key);else saved.add(q.key)
  const stored=storage.set('saved',[...saved])
  toast(t(removing?'removed':stored?'add':'session'))
  if(ui.page==='saved')lists()
  document.querySelectorAll('[data-action="save"][data-i="'+q.i+'"]').forEach(btn=>{btn.classList.toggle('saved',!removing);btn.setAttribute('aria-pressed',String(!removing));btn.title=t(removing?'save':'remove')+' '+nameField(q);btn.setAttribute('aria-label',btn.title)})
}
function resetRoute(home){
  invalidate();ui.from=home?gate:null;ui.to=null;ui.floor='all';ui.page='map';if(home){ui.lift=false;ui.closed=false;ui.mode='3D'}
  fit();CampusView.reset();render()
}
function handleButton(el){
  let {action:a,i,which,mode,b,f}=el.dataset,q=nodes[Number(i)]
  if(a!=='choose'&&a!=='find')hideChoices()
  switch(a){
    case 'expand':fit(sheet.classList.contains('open')?'compact':ui.result?'open':sheet.classList.contains('compact')?'normal':'open');break
    case 'map':case 'dir':case 'saved':page(a);break
    case 'home':resetRoute(true);break
    case 'clear':resetRoute(false);break
    case 'erase':setTarget(which,null);$('#'+which).focus();break
    case 'choose':if(focused){let k=focused;setTarget(k,q);if(!ui[k==='from'?'to':'from'])$('#'+(k==='from'?'to':'from')).focus()}break
    case 'select':selectPlace(q);break
    case 'save':save(q);break
    case 'find':findRoute();break
    case 'swap':{let redo=!!ui.result;invalidate();[ui.from,ui.to]=[ui.to,ui.from];render();if(redo)findRoute();break}
    case 'edit':invalidate();level('all');fit();render();break
    case 'lift':case 'avoid':{
      let key=a==='lift'?'lift':'closed';ui[key]=!ui[key];invalidate();render(true)
      if(modal.open){showDialog('options');modal.querySelector('[data-action="'+a+'"]').focus()}
      else document.querySelector('[data-action="lift"]').focus({preventScroll:true})
      break
    }
    case 'options':case 'help':showDialog(a);break
    case 'close':modal.close();break
    case 'dismiss':popup.hidden=true;break
    case 'mode':ui.mode=mode;popup.hidden=true;CampusView.reset();updateMap();break
    case 'plus':case 'minus':CampusView.zoom(a==='plus'?1.32:1/1.32);break
    case 'rotate':CampusView.rotate();break
    case 'reset':case 'allfloor':ui.step=-1;level('all');document.querySelectorAll('.step.on').forEach(s=>s.classList.remove('on'));break
    case 'room':showPlace(q);break
    case 'transit':toast(shaft(q)+' · '+subtitle(q));break
    case 'building':showBuilding(b);break
    case 'level':ui.step=-1;level(f,null,b);break
    case 'listbuilding':page('dir',b);break
    case 'floor-room':ui.step=-1;level(q.f,q);break
    case 'origin':case 'dest':setTarget(a==='origin'?'from':'to',q);break
    case 'reveal':ui.step=-1;level('all');break
    case 'hide-plan':ui.step=-1;ui.leg=-1;ui.plan=null;ui.fullPlan=false;popup.hidden=true;render(true);break
    case 'grow-plan':ui.fullPlan=!ui.fullPlan;popup.hidden=true;updateMap();break
    case 'leg':ui.leg=Number(i);ui.step=-1;ui.plan=null;ui.floor='all';popup.hidden=true;CampusView.reset();render(true);break
    case 'browse-plan':level(f,null,b);break
    case 'finish':ui.step=-1;level('all');fit(mobile()?'compact':'normal');render();break
    case 'step':case 'previous':case 'next':{
      ui.step=a==='step'?Number(i):Math.max(0, Math.min(steps.length-1,ui.step+(a==='next'?1:-1)))
      const n=steps[ui.step].q
      document.querySelectorAll('.step').forEach(btn=>btn.classList.toggle('on',Number(btn.dataset.i)===ui.step))
      if(mobile()){panels.scrollTop=0;fit('compact')}
      else $('.step.on')?.scrollIntoView({block:'nearest'})
      ui.floor='all';ui.plan=null;ui.leg=steps[ui.step].leg
      if(n.b==='Gate')ui.fullPlan=false
      popup.hidden=true;CampusView.reset();updateMap();break
    }
  }
}
document.addEventListener('click',e=>{
  let btn=e.target.closest('[data-action]')
  if(btn){handleButton(btn);return}
  if(e.target===modal){let r=modal.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)modal.close()}
  if(!e.target.closest('.entry'))hideChoices()
})
document.addEventListener('change',e=>{
  const el=e.target
  if(el.id==='language'){lang=Number(el.value);storage.set('language',lang);render(true)}
  if(el.id==='select-stop')handleButton({dataset:{action:'leg',i:el.value}})
  if(el.id==='floor'){ui.step=-1;level(el.value);document.querySelectorAll('.step.on').forEach(s=>s.classList.remove('on'))}
  if(el.id==='build-filter'){ui.building=el.value;ui.filter='all';render()}
  if(el.id==='dir-floor'){ui.filter=el.value;lists()}
})
document.addEventListener('focusin',e=>{
  let el=e.target
  if(['from','to'].includes(el.id)){
    hideChoices();focused=el.id;returnTo=el.id
    if(mobile()){fit('open');panels.scrollTop=0}
    el.select();optionItems(el.id)
  }else if(!el.closest('.entry')&&!el.closest('#find'))hideChoices()
})
document.addEventListener('input',e=>{
  let el=e.target
  if(el.id==='query'){ui.search=el.value;lists()}
  else if(['from','to'].includes(el.id)){focused=el.id;optionItems(el.id,el.value)}
})
document.addEventListener('keydown',e=>{
  if(e.key==='Escape'){
    if(focused){hideChoices();e.target.blur()}
    else if(!popup.hidden)popup.hidden=true
    else if(!modal.open&&ui.fullPlan){ui.fullPlan=false;updateMap()}
    else if(!modal.open&&ui.page!=='map')page('map')
    return
  }
  if(!focused||e.target.id!==focused||e.isComposing)return
  if(e.key==='ArrowDown'||e.key==='ArrowUp'){
    e.preventDefault();if(!choices.length)return
    cursor=(cursor+(e.key==='ArrowDown'?1:cursor<0?0:-1)+choices.length)%choices.length
    document.querySelectorAll('#results .place').forEach((el,i)=>{el.classList.toggle('active',cursor===i);el.setAttribute('aria-selected',cursor===i)})
    $('#opt'+cursor).scrollIntoView({block:'nearest'});e.target.setAttribute('aria-activedescendant','opt'+cursor)
  }else if(e.key==='Enter'){
    e.preventDefault()
    let choice=cursor>=0?choices[cursor]:complete(focused)
    if(choice)handleButton({dataset:{action:'choose',i:choice.i}})
    else toast(t('missing'))
  }else if(e.key==='Tab'){
    let which=focused,q=complete(which)
    if(q&&e.target.value!==nameField(ui[which])){ui[which]=q;invalidate();updateMap()}
    hideChoices()
  }
})
let touchY=0,suppress=false
$('#handle').onpointerdown=e=>{touchY=e.clientY;suppress=false;e.currentTarget.setPointerCapture(e.pointerId)}
$('#handle').onpointerup=e=>{let dy=e.clientY-touchY;if(Math.abs(dy)>15){suppress=true;fit(dy<0?'open':'compact')}}
$('#handle').onclick=e=>{if(suppress){suppress=false;e.stopPropagation()}}

$('#panel').addEventListener('pointerdown',e=>{if(mobile()&&sheet.classList.contains('compact')&&!e.target.closest('button'))fit()})
function boot(data){
  graph=data;nodes=graph.nodes.map((q,i)=>({...q,i}))
  rooms=nodes.filter(q=>q.t==='classroom')
  floors=[...new Set(rooms.map(q=>q.f))].sort((a,b)=>(parseInt(a.slice(5))||0)-(parseInt(b.slice(5))||0))
  gate=rooms.find(q=>q.b==='Gate');ui.from=gate;fit();render()
}
const send=(type,payload)=>window.parent.postMessage({isStreamlitMessage:true,type:'streamlit:'+type,...payload},location.origin)
if(window.SCIS_MAP)boot(window.SCIS_MAP)
else if(window.SCIS_EMBEDDED){
  server=true
  window.addEventListener('message',event=>{
    if(event.source!==window.parent||event.origin!==location.origin||event.data?.type!=='streamlit:render')return
    let {campus,response,visits}=event.data.args
    counter=visits
    if(!graph&&campus)boot(campus)
    if(requestId&&requestId===response?.id)received(response)
    if(!sessionKnown){sessionKnown=true;send('setFrameHeight',{height:Math.max(650,Math.min(970,window.screen.availHeight-150))})}
  })
  send('componentReady',{apiVersion:1})
}
