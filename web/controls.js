'use strict';
const byId=id=>document.getElementById(id);
const panel=sessionStorage.getItem('profile')||'default';
const route=path=>path+'?panel='+encodeURIComponent(panel);
function choose(id){
 sessionStorage.setItem('profile',id);
 location.reload();
}
function updateProfiles(d){
 const select=byId('panels');
 if(select.dataset.items===JSON.stringify(d.panels))return;
 select.dataset.items=JSON.stringify(d.panels);
 select.replaceChildren(...Object.entries(d.panels).map(([id,name])=>
  new Option(id==='default'?tr('Основной профиль'):name,id,false,id===panel)));
}
byId('panels').onchange=e=>choose(e.target.value);
byId('lang').textContent=english?'RU':'EN';
byId('lang').onclick=()=>{localStorage.setItem('lang',english?'ru':'en');location.reload();};
function setTheme(dark){
 document.documentElement.classList.toggle('dark',dark);
 byId('theme').textContent=tr(dark?'Светлая тема':'Тёмная тема');
 localStorage.setItem('theme',dark?'dark':'light');
}
setTheme(localStorage.getItem('theme')==='dark');
byId('theme').onclick=()=>setTheme(!document.documentElement.classList.contains('dark'));
function resetFeedback(){
 byId('feedback').textContent='';
 byId('paircode').textContent='';
 byId('paircode').hidden=true;
}
function toggleForm(){
 resetFeedback();
 const op=byId('action').value;
 byId('credentials').hidden=op!=='panel';
 byId('labelName').hidden=op==='remove';
 byId('nick').required=op!=='remove';
 byId('url').required=byId('token').required=op==='panel';
 byId('target').textContent=op==='panel'?'':tr('Профиль')+' · '+(byId('panels').selectedOptions[0]?.text||'');
 byId('nick').placeholder=op==='panel'?'Production':tr('Точное имя ноды');
}
byId('settings').onclick=()=>{
 byId('action').querySelector('[value=remove]').disabled=panel==='default';
 toggleForm();byId('setup').showModal();
};
byId('action').onchange=toggleForm;
byId('close').onclick=()=>byId('setup').close();
byId('setup').onclose=()=>{byId('config').reset();resetFeedback();};
byId('config').onsubmit=async e=>{
 e.preventDefault();resetFeedback();
 const action=byId('action').value,name=byId('nick').value.trim();
 if(['remove','revoke'].includes(action)&&!confirm(tr('Удалить выбранное подключение и его метрики?')))return;
 byId('apply').disabled=true;
 try{
  const args=action==='panel'?{action,name,url:byId('url').value.trim(),token:byId('token').value.trim()}:{action,name};
  const r=await fetch(route('/settings'),{method:'POST',headers:{'X-Doctor':'1','Content-Type':'application/json',
   Authorization:'Bearer '+byId('secret').value.trim()},body:JSON.stringify(args)});
  if(!r.ok){
   byId('feedback').textContent=r.status===403?tr('Неверный ключ администратора'):tr('Проверьте поля и уникальность имени и адреса. Подключения из .env меняются в файле.');
   return;
  }
  const value=await r.json();
  if(value.code){
   byId('feedback').textContent=tr('Код действует 10 минут. На VPS запустите sudo python3 agent.py --pair https://metrics.example.org со своим доменом и введите код.');
   byId('paircode').hidden=false;
   byId('paircode').textContent=value.code;
  }else choose(value.panel);
 }catch{byId('feedback').textContent=tr('Ошибка запроса');}
 finally{byId('apply').disabled=false;}
};
let sequence=0;
function historyControls(d){
 const node=byId('device'),last=node.value;
 node.replaceChildren(new Option(tr('Сервер RemnaDoctor'),''),...(d.agents||[]).map(x=>new Option(x.name,x.name)));
 if([...node.options].some(o=>o.value===last))node.value=last;
 loadChart();
}
async function loadChart(){
 const id=++sequence,host=byId('device').value,days=Number(byId('range').value);
 const chart=byId('trend'),legend=byId('legend');
 try{
  let points;
  if(data.demo){
   const count=days===1?288:days===7?336:360;
   const shift=host.length+days;
   points=Array.from({length:count},(_,i)=>[data.time-(count-1-i)*86400*days/count,
    Math.round(32+14*Math.sin(i/9+shift)+9*Math.cos(i/3)+18*(i%47===3)),
    Math.round(56+6*Math.cos(i/19+shift)),Math.round(70+i/count*5)]);
  }else{
   const r=await fetch(route('/series')+'&days='+days+'&host='+encodeURIComponent(host));
   if(!r.ok)throw Error();
   points=await r.json();
  }
  if(id!==sequence)return;
  chart.replaceChildren();legend.replaceChildren();
  function draw(tag,attrs){
   const elem=document.createElementNS(chart.namespaceURI,tag);
   for(const [k,v] of Object.entries(attrs))elem.setAttribute(k,v);
   chart.append(elem);return elem;
  }
  for(const n of [0,25,50,75,100]){
   const y=156-n*1.4;
   draw('path',{d:'M50 '+y+'h864',stroke:'currentColor',opacity:.14});
   draw('text',{x:0,y:y+4,fill:'currentColor','font-size':14}).textContent=n+'%';
  }
  const stamp=t=>new Date(t*1000).toLocaleString(locale,{month:'short',day:'numeric',hour:'2-digit',minute:'2-digit'});
  let populated=false;
  ['CPU',tr('ОЗУ'),tr('Диск')].forEach((label,index)=>{
   const color=['#0aa68c','#8381ed','#d8902d'][index];
   let path='',join=false,peak=null;
   points.forEach(([t,...values],i)=>{
    const v=values[index];
    if(v==null){join=false;return;}
    populated=true;
    peak=Math.max(peak,v);
    const x=50+i*864/(points.length-1),y=156-v*1.4;
    path+=(join?'L':'M')+x+' '+y;
    if(!join||i===points.length-1)draw('circle',{cx:x,cy:y,r:3,fill:color});
    join=true;
   });
   if(path)draw('path',{d:path,stroke:color,fill:'none','stroke-width':2.3});
   legend.append(el('span',label+' · '+(peak==null?'—':peak+'%'),'line'+index));
  });
  byId('begin').textContent=stamp(points[0][0]);
  byId('finish').textContent=stamp(points.at(-1)[0]);
  if(!populated)byId('note').textContent=tr('Нет измерений за этот период');
  if(populated)byId('note').textContent=tr('Максимумы на графике. Интервал')+' · '+({1:5,7:30,30:120}[days])+tr(' мин')+(data.demo?' · '+tr('Демо'):'');
 }catch{if(id===sequence){chart.replaceChildren();legend.replaceChildren();byId('note').textContent=tr('Ошибка запроса');}}
}
byId('range').onchange=byId('device').onchange=loadChart;
