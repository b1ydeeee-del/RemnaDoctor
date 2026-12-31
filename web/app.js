'use strict';
const $ = id => document.getElementById(id);
const clock = t => new Date(t*1000).toLocaleTimeString('ru-RU');
const labels = {ok:'В сети',bad:'Нет связи',off:'Отключена',wait:'Подключение'};
const problems = {
 config:'Проверьте PANEL_URL (HTTPS) и PANEL_TOKEN в .env. Нужны оба значения.',
 dns:'Имя панели не разрешается. Проверьте адрес и DNS в окружении RemnaDoctor.',
 connect:'Не удалось подключиться к панели. Проверьте порт HTTPS и доступность обратного прокси.',
 tls:'Не удалось проверить TLS. Проверьте домен, цепочку сертификатов и время на сервере.',
 timeout:'Истекло время ожидания. Проверьте доступность панели и задержки сети.',
 api:'Ошибка чтения ответа. Проверьте журналы панели и обратного прокси.',
 schema:'Неожиданный формат ответа или превышены 4 МиБ. Проверьте путь API и версию панели.'
};
const rules = {timeout:'Тайм-ауты',refused:'Отказ в соединении',dns:'Ошибки DNS',tls:'Ошибки TLS',auth:'Ошибки доступа',memory:'Нехватка памяти'};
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
 $('empty').textContent=!data.nodes?'Нет данных от панели':list.length?'':'Нет подходящих нод';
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
 $('mode').textContent=d.demo?'Демо':d.standalone?'Агенты':'Панель';
 $('cards').replaceChildren();
 const count=s=>d.nodes?.filter(n=>n.state===s).length||0;
 const err=d.error, failed=count('bad'), active=(d.nodes||[]).length-count('off');
 card('API панели',d.api?'HTTP '+d.api:'—',d.nodes?'Ответ получен':'Нет данных',d.nodes?'ok':'bad');
 card('DNS панели',d.dns?'В норме':err==='dns'?'Ошибка':'—',d.dns?'Имя разрешено':'Нет результата',d.dns?'ok':err==='dns'?'bad':'off');
 card('Сертификат TLS',d.tls!=null?d.tls+' дн.':err==='tls'?'Ошибка':'—',d.tls!=null?'До истечения срока':'Нет результата',d.tls!=null?(d.tls<14?'wait':'ok'):err==='tls'?'bad':'off');
 card('Ноды в сети',d.nodes?count('ok')+' / '+active:'—',d.nodes?'Без связи: '+failed+' · Выкл.: '+count('off'):'Нет данных',failed?'bad':count('wait')?'wait':active?'ok':'off');
 $('content').classList.toggle('standalone',!!d.standalone);
 table();chart(d.history);details(d);fleet(d);
 $('ms').textContent=d.ms==null?'—':d.ms+' мс';
 $('logs').replaceChildren();
 const hits=Object.entries(d.logs||{}).filter(([,v])=>v);
 for(const [key,value] of hits){
  const row=el('div',null,'bar');
  row.append(el('span',rules[key]),el('span',value,'tag wait'));
  $('logs').append(row);
 }
 $('logs').append(el('p',d.logs===null?'Файл не подключён':d.logs===false?'Не удалось прочитать файл':hits.length?'Совпадения в последних 500 строках (до 256 КиБ)':'Совпадений нет'));
 const tips=[];
 if(d.storage===false)tips.push('История не сохранена. Проверьте права на каталог data, свободное место и целостность файла.');
 if(d.telegram==='failed')tips.push('Telegram не подтвердил доставку. Проверьте подключение, токен и доступ бота к чату.');
 if(d.telegram==='config')tips.push('Для уведомлений нужны TG_BOT_TOKEN и TG_CHAT_ID.');
 if(err)tips.push(problems[err]);
 else if(!d.standalone&&d.api!==200)tips.push([401,403].includes(d.api)?'Проверьте токен API и разрешения на чтение нод.':d.api===429?'Увеличьте INTERVAL в .env.':'Проверьте адрес панели и маршрут /api/nodes. Перенаправления отключены.');
 if(d.tls!=null&&d.tls<14)tips.push('Сертификат скоро истечёт. Проверьте автоматическое продление.');
 for(const n of d.nodes||[])if(n.state==='bad')tips.push(n.name+(n.hint?' · '+n.hint:'')+' — панель потеряла связь. Проверьте состояние контейнера ноды и его журнал, затем доступность ноды из сети панели.');
 if(count('wait'))tips.push('Дождитесь следующей проверки. Если подключение затянулось, проверьте журнал панели.');
 if(d.logs===false)tips.push('Проверьте LOG_FILE, подключение тома и права чтения.');
 if(hits.length)tips.push('Сверьте время ошибок в журнале со временем сбоя. Совпадения могут относиться к прошлым событиям.');
 if(!tips.length)tips.push(d.standalone?'Контроль VPS включён. Статус каждого агента показан выше.':active?'Проверки прошли без замечаний.':'Нет активных нод для оценки.');
 $('tips').replaceChildren(...tips.map(s=>el('p',s)));
}
async function refresh(run=false){
 try{
  if(run)await fetch('/check',{method:'POST',headers:{'X-Doctor':'1'}});
  const r=await fetch('/status',{signal:AbortSignal.timeout(4000)});
  if(!r.ok)throw Error();
  const d=await r.json();
  if(d.time&&d.time!==data?.time)render(d);
  else if(d.time&&d.serverTime)fleet(d);
  $('alert').hidden=true;
  $('save').disabled=!data;
  $('run').disabled=d.busy||!d.time||Date.now()/1000-d.time<5;
  $('stamp').textContent=d.busy||!d.time?'Идёт проверка…':'Обновлено в '+clock(d.time)+' · Каждые '+d.interval+' с';
 }catch{
  $('alert').hidden=false;
  $('alert').textContent='Нет связи с RemnaDoctor. Данные могут быть устаревшими.';
  $('run').disabled=false;
 }
}
$('run').onclick=()=>{$('run').disabled=true;refresh(true);};
$('filter').onchange=table;
$('save').onclick=()=>{
 const {events,nodes,resources,telegram,agents,serverTime,...summary}=data;
 const report={...summary,nodes:nodes?.map(({state,users,version},i)=>({state,users,version,name:'node-'+(i+1)}))??null};
 const a=el('a');
 a.href=URL.createObjectURL(new Blob([JSON.stringify(report,null,2)],{type:'application/json'}));
 a.download='remnadoctor-'+data.time+'.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
};
refresh();setInterval(()=>refresh(),2000);

function duration(s){
 if(s<60)return s+' с';
 if(s<3600)return Math.floor(s/60)+' мин';
 if(s<86400)return Math.floor(s/3600)+' ч '+Math.floor(s%3600/60)+' мин';
 return Math.floor(s/86400)+' дн. '+Math.floor(s%86400/3600)+' ч';
}
function journal(){
 const dest=$('events'),scope=$('scope').value;
 dest.replaceChildren();
 const sorted=[...data.events].sort((a,b)=>(a.end!==null)-(b.end!==null)||(b.end??b.start)-(a.end??a.start));
 for(const e of sorted){
  const active=e.end===null,kind=e.change?'changes':active?'open':'closed';
  if(scope&&scope!==kind)continue;
  const item=el('div',null,'event'),top=el('div',null,'bar');
  const stamp=t=>new Date(t*1000).toLocaleString('ru-RU',{day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit'});
  const badge=e.change?'Параметры':active?'Открыто':e.outcome;
  top.append(el('b',e.name),el('span',badge,'tag '+(e.change?'off':active?'bad':e.outcome==='Связь восстановлена'?'ok':'off')));
  let period=stamp(e.start);
  if(!e.change)period+=(active?' → …':' → '+stamp(e.end))+' · '+duration(Math.max(0,(e.end??data.time)-e.start));
  item.append(top,el('p',e.reason),el('small',period));
  dest.append(item);
 }
 if(!dest.childElementCount)dest.append(el('p','Событий пока нет','muted'));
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
  const gb=v=>(v/1e9).toLocaleString('ru-RU',{maximumFractionDigits:2});
  const eta=t.eta===0?'Лимит исчерпан':t.eta==null?'Для прогноза нужен час наблюдений и рост расхода':'До лимита ≈ '+duration(t.eta)+' при темпе за '+duration(t.window);
  traffic.append(title,bar,el('small',gb(t.used)+' из '+gb(t.limit)+' ГБ'),el('p',eta));
 }
 if(!traffic.childElementCount)traffic.append(el('p',d.nodes?'Нет нод с учётом трафика и лимитом':'Нет данных от панели'));
 for(const [k,name] of Object.entries({cpu:'CPU',ram:'ОЗУ',disk:'Диск'})){
  const v=d.resources[k],row=el('div',null,'bar');
  row.append(el('span',name),el('b',v==null?'—':v+'%',v>=90?'bad':''));
  resources.append(row);
 }
 const tg={off:'выключен',config:'не настроен',ready:'настроен',failed:'ошибка доставки',sent:'доставлено'};
 resources.append(el('p','Telegram · '+tg[d.telegram]));
}
$('scope').onchange=journal;

function fleet(d){
 const hosts=$('hosts'),agents=d.agents||[];
 $('fleet').hidden=!agents.length;
 if(!agents.length)return;
 $('coverage').textContent=agents.filter(a=>a.state==='ok').length+' из '+agents.length+' передают данные';
 hosts.replaceChildren();
 for(const a of agents){
  const row=el('div',null,'host'),header=el('div'),metrics=el('div',null,'metrics');
  const matches=(d.nodes||[]).filter(n=>n.name===a.name);
  const state=matches.length===1?matches[0].state:null;
  const last=a.seen?'Обновлено '+duration(Math.max(0,(d.serverTime||d.time)-a.seen))+' назад':'Данных ещё нет';
  const status={ok:'На связи',bad:'Нет данных',wait:'Ожидание'};
  header.append(el('b',a.name),el('small',last));
  row.append(header,el('span',status[a.state],'tag '+a.state));
  for(const [k,label] of Object.entries({cpu:'CPU',ram:'ОЗУ',disk:'Диск'})){
   const v=a.state==='ok'?a[k]:null,box=el('div');
   box.append(el('small',label),el('b',v==null?'—':v+'%',v>=90?'bad':''));
   metrics.append(box);
  }
  let note=d.standalone?'Автономный режим':!d.nodes?'Панель недоступна':state?'Нода · '+labels[state]:'Нет однозначного совпадения имени';
  if(a.state==='ok'&&state==='bad')note='Агент отвечает. Проверьте службу ноды и её связь с панелью.';
  if(a.state==='bad')note=state==='ok'?'Нода в сети. Проверьте агент и доставку метрик.':'Проверьте агент и сеть. Состояние VPS неизвестно.';
  row.append(metrics,el('p',note));
  hosts.append(row);
 }
}
