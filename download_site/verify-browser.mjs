import {Browser} from 'file:///C:/Users/Patrick/.codex/skills/taste-skill/scripts/lib/cdp.mjs';
import {writeFileSync} from 'node:fs';
const browser = await Browser.launch();
const results = [];
try {
  for (const width of [1440,768,390]) {
    const page = await browser.newPage({width,height:900});
    await page.goto(process.argv[2] || 'http://127.0.0.1:8773/');
    const initial = await page.eval(() => ({title:document.title,overflow:document.documentElement.scrollWidth>innerWidth,windows:!document.querySelector('#windows').hidden,href:document.querySelector('.button').getAttribute('href')}));
    if (initial.overflow || !initial.windows || !initial.href.endsWith('.exe')) throw Error(JSON.stringify(initial));
    await page.eval(() => document.querySelector('[data-platform="macos"]').click());
    const mac = await page.eval(() => !document.querySelector('#macos').hidden && document.querySelector('#windows').hidden && !document.querySelector('#macos a[download]'));
    if (!mac) throw Error('macOS availability failed');
    await page.eval(() => { document.querySelector('[data-platform="windows"]').click(); document.querySelector('details summary').click(); });
    const faq = await page.eval(() => document.querySelector('details').open);
    if (!faq || page.consoleErrors.length) throw Error('FAQ interaction or JavaScript failed');
    await page.eval(() => document.querySelector('[data-platform="macos"]').focus());
    await page.send('Input.dispatchKeyEvent',{type:'keyDown',key:'Enter',code:'Enter',windowsVirtualKeyCode:13});
    await page.send('Input.dispatchKeyEvent',{type:'keyUp',key:'Enter',code:'Enter',windowsVirtualKeyCode:13});
    if (await page.eval(() => document.querySelector('#macos').hidden)) throw Error('Keyboard activation failed');
    await page.eval(() => document.querySelector('[data-platform="windows"]').click());
    await page.screenshot({path:`download_site/build/browser-${width}.png`,format:'png',fullPage:true});
    results.push({width,...initial,macUnavailable:true,faqWorks:true});
    await page.close();
  }
  writeFileSync('download_site/build/browser-verification.json',JSON.stringify(results,null,2));
  console.log(JSON.stringify(results));
} finally {await browser.close();}
