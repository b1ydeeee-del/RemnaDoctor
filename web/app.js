'use strict';
const $ = id => document.getElementById(id);
const clock = t => new Date(t*1000).toLocaleTimeString(locale);
const labels = {ok:tr('В сети'),bad:tr('Нет связи'),off:tr('Отключена'),wait:tr('Подключение')};
const problems = {
 config:tr('Проверьте PANEL_URL (HTTPS) и PANEL_TOKEN в .env. Нужны оба значения.'),
 dns:tr('Имя панели не разрешается. Проверьте адрес и DNS в окружении RemnaDoctor.'),
 connect:tr('Не удалось подключиться к панели. Проверьте порт HTTPS и доступность обратного прокси.'),
 tls:tr('Не удалось проверить TLS. Проверьте домен, цепочку сертификатов и время на сервере.'),
 timeout:tr('Истекло время ожидания. Проверьте доступность панели и задержки сети.'),
 api:tr('Ошибка чтения ответа. Проверьте журналы панели и обратного прокси.'),
 schema:tr('Неожиданный формат ответа или превышены 4 МиБ. Проверьте путь API и версию панели.')
};
const rules = {timeout:tr('Тайм-ауты'),refused:tr('Отказ в соединении'),dns:tr('Ошибки DNS'),tls:tr('Ошибки TLS'),auth:tr('Ошибки доступа'),memory:tr('Нехватка памяти')};
let data;
function el(tag, text, cls){
 const e=document.createElement(tag);
 if(text!=null)e.textContent=text;
 if(cls)e.className=cls;
 return e;
}
function card(label,value,note,state){
 const c=el('article'), top=el('div',null,'bar');
 top.append(el('span',label),el('i',null,state));
 c.append(top,el('b',value),el('small',note));
 $('cards').append(c);
}
function table(){
 const list=(data.nodes||[]).filter(n=>!$('filter').value||n.state===$('filter').value);
 $('rows').replaceChildren();
 $('empty').textContent=!data.nodes?tr('Нет данных от панели'):list.length?'':tr('Нет подходящих нод');
 for(const n of list){
  const tr=el('tr'), state=el('td'), tag=el('span',labels[n.state],'tag '+n.state);
  tag.prepend(el('i'));state.append(tag);
  tr.append(el('td',n.name),state,el('td',n.version),el('td',n.users??'—'));
  $('rows').append(tr);
 }
}
function chart(history){
 const svg=$('chart'), max=Math.max(1,...history.map(p=>p[1]))*1.12;
 svg.replaceChildren();
 function draw(tag,attrs){
  const e=document.createElementNS(svg.namespaceURI,tag);
  for(const [k,v] of Object.entries(attrs))e.setAttribute(k,v);
  svg.append(e);
 }
 for(const y of [10,50,90])draw('path',{d:'M0 '+y+'h340',stroke:'#e6edf2','stroke-dasharray':'4 4'});
 let last;
 history.forEach(([t,v],i)=>{
  const x=4+332*i/Math.max(1,history.length-1),y=90-84*v/max;
  if(v===null){draw('circle',{cx:x,cy:90,r:3,fill:'#c84455'});last=null;return;}
  if(last){
   draw('path',{d:'M'+last.x+' '+last.y+' L'+x+' '+y+' V90 H'+last.x+' Z',fill:'#ddf7f0'});
   draw('line',{x1:last.x,y1:last.y,x2:x,y2:y,stroke:'#059d82','stroke-width':2.5,'stroke-linecap':'round'});
  }
  if(!last||i===history.length-1)draw('circle',{cx:x,cy:y,r:3,fill:'#059d82'});
  last={x,y};
 });
 $('from').textContent=clock(history[0][0]);
 $('to').textContent=clock(history.at(-1)[0]);
}
function render(d){
 data=d;
 $('content').hidden=false;
 $('mode').textContent=d.demo?tr('Демо'):d.standalone?tr('Агенты'):tr('Панель');
 $('cards').replaceChildren();
 const count=s=>d.nodes?.filter(n=>n.state===s).length||0;
 const err=d.error, failed=count('bad'), active=(d.nodes||[]).length-count('off');
 card(tr('API панели'),d.api?'HTTP '+d.api:'—',d.nodes?tr('Ответ получен'):tr('Нет данных'),d.nodes?'ok':'bad');
 card(tr('DNS панели'),d.dns?tr('В норме'):err==='dns'?tr('Ошибка'):'—',d.dns?tr('Имя разрешено'):tr('Нет результата'),d.dns?'ok':err==='dns'?'bad':'off');
 card(tr('Сертификат TLS'),d.tls!=null?d.tls+tr(' дн.'):err==='tls'?tr('Ошибка'):'—',d.tls!=null?tr('До истечения срока'):tr('Нет результата'),d.tls!=null?(d.tls<14?'wait':'ok'):err==='tls'?'bad':'off');
 card(tr('Ноды в сети'),d.nodes?count('ok')+' / '+active:'—',d.nodes?tr('Без связи: ')+failed+tr(' · Выкл.: ')+count('off'):tr('Нет данных'),failed?'bad':count('wait')?'wait':active?'ok':'off');
 $('content').classList.toggle('standalone',!!d.standalone);
 table();chart(d.history);details(d);fleet(d);
 $('ms').textContent=d.ms==null?'—':d.ms+tr(' мс');
 $('logs').replaceChildren();
 const hits=Object.entries(d.logs||{}).filter(([,v])=>v);
 for(const [key,value] of hits){
  const row=el('div',null,'bar');
  row.append(el('span',rules[key]),el('span',value,'tag wait'));
  $('logs').append(row);
 }
 $('logs').append(el('p',d.logs===null?tr('Файл не подключён'):d.logs===false?tr('Не удалось прочитать файл'):hits.length?tr('Совпадения в последних 500 строках (до 256 КиБ)'):tr('Совпадений нет')));
 const tips=[];
 if(d.storage===false)tips.push(tr('История не сохранена. Проверьте права на каталог data, свободное место и целостность файла.'));
 if(d.telegram==='failed')tips.push(tr('Telegram не подтвердил доставку. Проверьте подключение, токен и доступ бота к чату.'));
 if(d.telegram==='config')tips.push(tr('Для уведомлений нужны TG_BOT_TOKEN и TG_CHAT_ID.'));
 if(err)tips.push(problems[err]);
 else if(!d.standalone&&d.api!==200)tips.push([401,403].includes(d.api)?tr('Проверьте токен API и разрешения на чтение нод.'):d.api===429?tr('Увеличьте INTERVAL в .env.'):tr('Проверьте адрес панели и маршрут /api/nodes. Перенаправления отключены.'));
 if(d.tls!=null&&d.tls<14)tips.push(tr('Сертификат скоро истечёт. Проверьте автоматическое продление.'));
 for(const n of d.nodes||[])if(n.state==='bad')tips.push(n.name+(n.hint?' · '+translateEvent(n.hint):'')+tr(' — панель потеряла связь. Проверьте состояние контейнера ноды и его журнал, затем доступность ноды из сети панели.'));
 if(count('wait'))tips.push(tr('Дождитесь следующей проверки. Если подключение затянулось, проверьте журнал панели.'));
 if(d.logs===false)tips.push(tr('Проверьте LOG_FILE, подключение тома и права чтения.'));
 if(hits.length)tips.push(tr('Сверьте время ошибок в журнале со временем сбоя. Совпадения могут относиться к прошлым событиям.'));
 if(!tips.length)tips.push(d.standalone?tr('Контроль VPS включён. Статус каждого агента показан выше.'):active?tr('Проверки прошли без замечаний.'):tr('Нет активных нод для оценки.'));
 $('tips').replaceChildren(...tips.map(s=>el('p',s)));
}
async function refresh(run=false){
 try{
  if(run)await fetch(route('/check'),{method:'POST',headers:{'X-Doctor':'1'}});
  const r=await fetch(route('/status'),{signal:AbortSignal.timeout(4000)});
  if(r.status===404&&panel!=='default'){choose('default');return;}
  if(!r.ok)throw Error();
  const d=await r.json();
  updateProfiles(d);
  if(d.time&&(d.time!==data?.time||data?.demo!==d.demo||data?.agents?.length!==d.agents?.length)){render(d);historyControls(d);}
  else if(d.time&&d.serverTime)fleet(d);
  $('alert').hidden=true;
  $('save').disabled=!data;
  $('run').disabled=d.busy||!d.time||Date.now()/1000-d.time<5;
  $('stamp').textContent=d.busy||!d.time?tr('Идёт проверка…'):tr('Обновлено в ')+clock(d.time)+tr(' · Каждые ')+d.interval+tr(' с');
 }catch{
  $('alert').hidden=false;
  $('alert').textContent=tr('Нет связи с RemnaDoctor. Данные могут быть устаревшими.');
  $('run').disabled=false;
 }
}
$('run').onclick=()=>{$('run').disabled=true;refresh(true);};
$('filter').onchange=table;
$('save').onclick=()=>{
 const {events,nodes,resources,telegram,agents,serverTime,panels,...summary}=data;
 const report={...summary,nodes:nodes?.map(({state,users,version},i)=>({state,users,version,name:'node-'+(i+1)}))??null};
 const a=el('a');
 a.href=URL.createObjectURL(new Blob([JSON.stringify(report,null,2)],{type:'application/json'}));
 a.download='remnadoctor-'+data.time+'.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
};
refresh();setInterval(()=>refresh(),2000);

function duration(s){
 if(s<60)return s+tr(' с');
 if(s<3600)return Math.floor(s/60)+tr(' мин');
 if(s<86400)return Math.floor(s/3600)+tr(' ч ')+Math.floor(s%3600/60)+tr(' мин');
 return Math.floor(s/86400)+tr(' дн. ')+Math.floor(s%86400/3600)+tr(' ч');
}
function journal(){
 const dest=$('events'),scope=$('scope').value;
 dest.replaceChildren();
 const sorted=[...data.events].sort((a,b)=>(a.end!==null)-(b.end!==null)||(b.end??b.start)-(a.end??a.start));
 for(const e of sorted){
  const active=e.end===null,kind=e.change?'changes':active?'open':'closed';
  if(scope&&scope!==kind)continue;
  const item=el('div',null,'event'),top=el('div',null,'bar');
  const stamp=t=>new Date(t*1000).toLocaleString(locale,{day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit'});
  const badge=e.change?tr('Параметры'):active?tr('Открыто'):translateEvent(e.outcome);
  top.append(el('b',eventName(e.name)),el('span',badge,'tag '+(e.change?'off':active?'bad':e.outcome==='Связь восстановлена'?'ok':'off')));
  let period=stamp(e.start);
  if(!e.change)period+=(active?' → …':' → '+stamp(e.end))+' · '+duration(Math.max(0,(e.end??data.time)-e.start));
  item.append(top,el('p',translateEvent(e.reason)),el('small',period));
  dest.append(item);
 }
 if(!dest.childElementCount)dest.append(el('p',tr('Событий пока нет'),'muted'));
}
function details(d){
 journal();
 const traffic=$('traffic'),resources=$('resources');
 traffic.replaceChildren();resources.replaceChildren();
 for(const n of d.nodes||[]){
  const t=n.traffic;
  if(!t)continue;
  const pct=Math.min(100,t.used/t.limit*100),bar=el('progress');
  bar.max=100;bar.value=pct;bar.setAttribute('aria-label',n.name);
  const title=el('div',null,'bar');
  title.append(el('b',n.name),el('b',Math.floor(pct)+'%',pct>=85?'bad':'ok'));
  const gb=v=>(v/1e9).toLocaleString(locale,{maximumFractionDigits:2});
  const eta=t.eta===0?tr('Лимит исчерпан'):t.eta==null?tr('Для прогноза нужен час наблюдений и рост расхода'):tr('До лимита ≈ ')+duration(t.eta)+tr(' при темпе за ')+duration(t.window);
  traffic.append(title,bar,el('small',gb(t.used)+tr(' из ')+gb(t.limit)+tr(' ГБ')),el('p',eta));
 }
 if(!traffic.childElementCount)traffic.append(el('p',d.nodes?tr('Нет нод с учётом трафика и лимитом'):tr('Нет данных от панели')));
 for(const [k,name] of Object.entries({cpu:'CPU',ram:tr('ОЗУ'),disk:tr('Диск')})){
  const v=d.resources[k],row=el('div',null,'bar');
  row.append(el('span',name),el('b',v==null?'—':v+'%',v>=90?'bad':''));
  resources.append(row);
 }
 const tg={off:tr('выключен'),config:tr('не настроен'),ready:tr('настроен'),failed:tr('ошибка доставки'),sent:tr('доставлено')};
 resources.append(el('p','Telegram · '+tg[d.telegram]));
}
$('scope').onchange=journal;

function fleet(d){
 const hosts=$('hosts'),agents=d.agents||[];
 $('fleet').hidden=!agents.length;
 if(!agents.length)return;
 $('coverage').textContent=agents.filter(a=>a.state==='ok').length+tr(' из ')+agents.length+tr(' передают данные');
 hosts.replaceChildren();
 for(const a of agents){
  const row=el('div',null,'host'),header=el('div'),metrics=el('div',null,'metrics');
  const matches=(d.nodes||[]).filter(n=>n.name===a.name);
  const state=matches.length===1?matches[0].state:null;
  const last=a.seen?tr('Обновлено ')+duration(Math.max(0,(d.serverTime||d.time)-a.seen))+tr(' назад'):tr('Данных ещё нет');
  const status={ok:tr('На связи'),bad:tr('Нет данных'),wait:tr('Ожидание')};
  header.append(el('b',a.name),el('small',last));
  row.append(header,el('span',status[a.state],'tag '+a.state));
  for(const [k,label] of Object.entries({cpu:'CPU',ram:tr('ОЗУ'),disk:tr('Диск')})){
   const v=a.state==='ok'?a[k]:null,box=el('div');
   box.append(el('small',label),el('b',v==null?'—':v+'%',v>=90?'bad':''));
   metrics.append(box);
  }
  let note=d.standalone?tr('Автономный режим'):!d.nodes?tr('Панель недоступна'):state?tr('Нода · ')+labels[state]:tr('Нет однозначного совпадения имени');
  if(a.state==='ok'&&state==='bad')note=tr('Агент отвечает. Проверьте службу ноды и её связь с панелью.');
  if(a.state==='bad')note=state==='ok'?tr('Нода в сети. Проверьте агент и доставку метрик.'):tr('Проверьте агент и сеть. Состояние VPS неизвестно.');
  row.append(metrics,el('p',note));
  hosts.append(row);
 }
}
