'use strict';
const $ = id => document.getElementById(id);
const refreshSeconds = 5;
let token = '', paused = false, busy = false, snapshot = null, pendingAction = null, generation = 0;
const areas = {chat:'Chat', settings:'Impostazioni', document:'Documento', review:'Revisione', library:'Libreria', sources:'Fonti'};
const outcomes = {running:'In corso', done:'Completata', error:'Errore', interrupted:'Interrotta', cancelled:'Annullata'};
const clock = seconds => seconds == null ? '—' : new Date(seconds * 1000).toLocaleString('it-IT');
const duration = seconds => seconds == null ? '—' : `${seconds.toLocaleString('it-IT',{maximumFractionDigits:1})} s`;
function error(message) { const target=document.querySelector('dialog[open] [role="alert"]')||$('error'); target.textContent=message; target.hidden=!message; }
function element(tag, text, className='') { const el=document.createElement(tag); if(text!=null)el.textContent=text; el.className=className; return el; }
async function api(path, method='GET', body) {
  const response=await fetch(path,{method,headers:{Authorization:`Bearer ${token}`,'Content-Type':'application/json'},
    body:body==null?undefined:JSON.stringify(body),cache:'no-store',credentials:'omit',signal:AbortSignal.timeout(15000)});
  if(response.status===401)throw new Error('Chiave amministrativa non valida o revocata.');
  const value=await response.json();
  if(!response.ok)throw new Error(typeof value.detail==='string'?value.detail:`Richiesta non completata (${response.status}).`);
  return value;
}
function empty(body, columns, message) { const tr=element('tr'); const td=element('td',message,'empty');td.colSpan=columns;tr.append(td);body.append(tr); }
function render(data) {
  snapshot=data;
  $('freshness').textContent=`Aggiornato ${clock(data.at)} · controllo ogni ${refreshSeconds} secondi`;
  $('presenceHelp').textContent=`Connesso: app in primo piano e contatto negli ultimi ${data.onlineSeconds} secondi.`;
  $('requestsCount').textContent=data.metrics.requests.toLocaleString('it-IT');
  $('runningCount').textContent=data.metrics.running;
  $('errorsCount').textContent=data.metrics.errors;
  $('duration').textContent=`${duration(data.metrics.meanSeconds)} / ${duration(data.metrics.p95Seconds)}`;
  $('online').textContent=`${data.users.filter(u=>u.online).length} connessi / ${data.users.length} registrati`;
  $('serviceTitle').textContent=data.status.maintenance?'Servizio in manutenzione':'Servizio disponibile';
  $('serviceMessage').textContent=data.status.maintenance?(data.status.message||'Nuove richieste sospese.'):'Le nuove richieste sono abilitate.';
  $('retention').textContent=`Conservazione: ${data.retentionDays} giorni. Testo richieste ${data.capturePrompts?'abilitato dopo informativa':'disabilitato'}.`;
  const users=$('users');users.replaceChildren();
  for(const user of data.users){
    const row=element('tr'); const who=element('td',user.holder);who.append(element('small',`${user.platform||'Sistema non dichiarato'} · ${user.version||'versione non dichiarata'}`));
    const state=user.revoked?'Revocato':user.online?'Connesso':'Offline';
    const action=element('button','Gestisci'); action.addEventListener('click',()=>openUser(user));
    const control=element('td');control.append(action);
    row.append(who,element('td',state,'status'),element('td',clock(user.last_seen),'muted'),control);users.append(row);
  }
  if(!data.users.length)empty(users,4,'Nessun computer ha ancora effettuato l’accesso.');
  const list=$('areas');list.replaceChildren();
  const max=Math.max(1,...data.areas.map(a=>a.requests));
  for(const item of data.areas){const row=element('div',null,'areaRow');const line=element('div');line.append(element('span',areas[item.area]||item.area),element('span',String(item.requests),'num'));const bar=element('meter');bar.min=0;bar.max=max;bar.value=item.requests;bar.setAttribute('aria-label',`${areas[item.area]||item.area}: ${item.requests} richieste`);row.append(line,bar);list.append(row);}
  if(!data.areas.length)list.append(element('p','Nessuna richiesta nel periodo.','empty'));
  const requests=$('requests');requests.replaceChildren();
  for(const item of data.requests){const row=element('tr');const who=element('td',item.holder);who.append(element('small',`${item.method} ${item.path}`));
    const action=element('td');if(item.prompt!=null){const button=element('button','Leggi');button.addEventListener('click',()=>{$('prompt').textContent=item.prompt;$('detail').showModal();});action.append(button);}else action.textContent='Non raccolto';
    row.append(who,element('td',areas[item.area]||item.area),element('td',clock(item.started),'muted'),element('td',duration(item.seconds),'num'),element('td',outcomes[item.outcome]||item.outcome,`status ${['error','interrupted'].includes(item.outcome)?'error':''}`),action);requests.append(row);}
  if(!data.requests.length)empty(requests,6,'Nessuna richiesta corrisponde ai filtri.');
}
async function refresh(){
  if(!token||busy)return;busy=true;$('refresh').disabled=true;const current=generation;
  try{const query=new URLSearchParams({hours:$('hours').value,holder:$('holder').value.trim(),area:$('area').value});
    const data=await api(`/v1/admin/overview?${query}`);if(current!==generation)return;render(data);error('');$('login').hidden=true;$('dashboard').hidden=false;$('logout').hidden=false;
  }catch(e){if(current===generation)error(e.message+(snapshot?' I valori già visualizzati potrebbero essere superati.':''));}finally{busy=false;$('refresh').disabled=false;}
}
$('loginForm').addEventListener('submit',async e=>{e.preventDefault();token=$('adminKey').value.trim();await refresh();if(!$('dashboard').hidden)$('adminKey').value='';});
$('logout').addEventListener('click',()=>{generation++;token='';snapshot=null;pendingAction=null;$('dashboard').hidden=true;$('logout').hidden=true;$('login').hidden=false;$('users').replaceChildren();$('requests').replaceChildren();$('prompt').textContent='';$('adminKey').value='';error('');$('adminKey').focus();});
$('filters').addEventListener('submit',e=>{e.preventDefault();refresh();});$('refresh').addEventListener('click',refresh);
$('pause').addEventListener('click',()=>{paused=!paused;$('pause').textContent=paused?'Riprendi aggiornamenti':'Pausa aggiornamenti';$('pause').setAttribute('aria-pressed',String(paused));});
setInterval(()=>{if(!paused&&!document.hidden&&!document.querySelector('dialog[open]')&&!document.activeElement.closest('tbody'))refresh();},refreshSeconds*1000);
$('maintenance').addEventListener('click',()=>{$('maintenanceEnabled').checked=snapshot.status.maintenance;$('maintenanceMessage').value=snapshot.status.message||'';$('maintenanceDialog').showModal();});
$('cancelMaintenance').addEventListener('click',()=>$('maintenanceDialog').close());
$('maintenanceForm').addEventListener('submit',async e=>{e.preventDefault();const button=e.submitter;button.disabled=true;try{await api('/v1/admin/maintenance','PUT',{enabled:$('maintenanceEnabled').checked,message:$('maintenanceMessage').value});$('maintenanceDialog').close();await refresh();}catch(err){error(err.message);}finally{button.disabled=false;}});
function openUser(user){
  $('userActionTitle').textContent=user.holder;
  const help=$('userActionHelp');help.replaceChildren();
  const label=element('label','Operazione');const select=element('select');
  for(const [value,text] of [[user.revoked?'restore':'revoke',user.revoked?'Riattiva accesso':'Revoca accesso'],['reset_device','Scollega il computer']]){const option=element('option',text);option.value=value;select.append(option);}
  label.append(select);help.append(label,element('p','La revoca blocca le nuove richieste. Scollegando il computer, il prossimo accesso associa nuovamente la chiave; i dati locali restano sul vecchio dispositivo.'));
  pendingAction={key:user.key_hash,select};$('userDialog').showModal();
}
$('cancelUser').addEventListener('click',()=>$('userDialog').close());
$('userForm').addEventListener('submit',async e=>{e.preventDefault();const button=e.submitter;button.disabled=true;try{await api(`/v1/admin/users/${pendingAction.key}`,'POST',{action:pendingAction.select.value});$('userDialog').close();await refresh();}catch(err){error(err.message);}finally{button.disabled=false;}});
