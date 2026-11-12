import { Browser, sleep } from 'file:///C:/Users/Patrick/.codex/skills/taste-skill/scripts/lib/cdp.mjs';
import { writeFileSync, readFileSync, copyFileSync, mkdirSync } from 'node:fs';
const base='http://127.0.0.1:8769';
const out='diagnostics/admin-visual';mkdirSync(out,{recursive:true});
const browser=await Browser.launch();
const results=[];
try {
  const page=await browser.newPage();await page.goto(`${base}/admin`);
  await page.eval(()=>{document.getElementById('adminKey').value='wrong';document.getElementById('loginForm').requestSubmit();});
  await sleep(400);
  if(!await page.eval(()=>document.getElementById('error').textContent.includes('non valida')))throw Error('Missing invalid-key feedback');
  await page.eval(()=>{document.getElementById('adminKey').value='preview-only-'.repeat(4);document.getElementById('loginForm').requestSubmit();});
  await sleep(400);
  if(!await page.eval(()=>!document.getElementById('dashboard').hidden&&document.querySelectorAll('#requests tr').length===6))throw Error('Dashboard load failed');
  await page.eval(()=>document.querySelector('#requests button').click());
  if(!await page.eval(()=>document.getElementById('detail').open&&document.getElementById('prompt').textContent.includes('sintetico')))throw Error('Request detail failed');
  await page.eval(()=>{document.getElementById('detail').close();document.getElementById('maintenance').click();document.getElementById('maintenanceEnabled').checked=true;document.getElementById('maintenanceMessage').value='Manutenzione di prova';document.getElementById('maintenanceForm').requestSubmit(document.querySelector('#maintenanceForm [type=submit]'));});
  await sleep(400);
  if(!await page.eval(()=>document.getElementById('serviceTitle').textContent.includes('manutenzione')))throw Error('Maintenance failed');
  await page.eval(()=>{document.getElementById('maintenance').click();document.getElementById('maintenanceEnabled').checked=false;document.getElementById('maintenanceForm').requestSubmit(document.querySelector('#maintenanceForm [type=submit]'));});await sleep(300);
  await page.eval(()=>{document.querySelector('#users button').click();document.getElementById('userForm').requestSubmit(document.querySelector('#userForm [type=submit]'));});await sleep(300);
  if(!await page.eval(()=>document.getElementById('users').textContent.includes('Revocato')))throw Error('Revoke failed');
  await page.eval(()=>{document.querySelector('#users button').click();document.getElementById('userForm').requestSubmit(document.querySelector('#userForm [type=submit]'));});await sleep(300);
  await page.eval(()=>{document.getElementById('area').value='review';document.getElementById('filters').requestSubmit();});await sleep(300);
  if(!await page.eval(()=>document.querySelectorAll('#requests tr').length===3))throw Error('Area filter failed');
  await page.eval(()=>{document.getElementById('area').value='';document.getElementById('filters').requestSubmit();});await sleep(300);
  for(const width of [1440,768,390]) {
    await page.setViewport({width,height:width===390?844:1000});await sleep(150);
    const overflow=await page.eval(()=>document.documentElement.scrollWidth>innerWidth);
    if(overflow)throw Error(`Page overflow at ${width}`);
    await page.screenshot({path:`${out}/console-${width}.png`,format:'png',fullPage:true});results.push({width,overflow});
  }
  const html=await page.eval(()=>{const clone=document.documentElement.cloneNode(true);clone.querySelectorAll('script').forEach(n=>n.remove());clone.querySelectorAll('[href^="/"],[src^="/"]').forEach(n=>{for(const a of ['href','src']){if(n.getAttribute(a)?.startsWith('/'))n.setAttribute(a,location.origin+n.getAttribute(a));}});return '<!doctype html>'+clone.outerHTML;});
  writeFileSync(`${out}/snapshot.html`,html.replace(/<section id="login"[\s\S]*?<\/section>/,'').replace(`${base}/admin/console.css`,'console.css'));
  const assets='paper_agent_server/paperagent_server/admin/';
  writeFileSync(`${out}/console.css`,readFileSync(assets+'console.css','utf8').replaceAll('/admin/',''));
  for(const font of ['Inter-Regular.ttf','Inter-SemiBold.ttf'])copyFileSync(assets+font,`${out}/${font}`);
  await page.eval(()=>{document.getElementById('refresh').click();document.getElementById('logout').click();});await sleep(400);
  if(!await page.eval(()=>document.getElementById('dashboard').hidden&&document.querySelectorAll('#requests tr').length===0))throw Error('Logout race exposed data');
  if(page.consoleErrors.length)throw Error(page.consoleErrors.join('\n'));
  writeFileSync(`${out}/result.json`,JSON.stringify({passed:true,checks:['invalid key','login','prompt','maintenance on/off','revoke/restore','area filter','logout race'],viewports:results},null,2));
  console.log('PASS admin interactions and 3 responsive widths; no browser exceptions.');
} finally {await browser.close();}
