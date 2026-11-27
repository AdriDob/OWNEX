const { chromium } = require('playwright');
const fs = require('fs');
const TOKEN = fs.readFileSync(process.env.HOME + '/.cache/qa_token.txt','utf8').trim();
(async()=>{
  const b = await chromium.launch();
  const ctx = await b.newContext({viewport:{width:1440,height:900}});
  await ctx.addInitScript(t=>{try{localStorage.setItem('CATEYE-token',t)}catch{}},TOKEN);
  const p = await ctx.newPage();
  await p.goto('http://localhost:5173/earning/verify/superteam',{waitUntil:'domcontentloaded'});
  await p.waitForSelector('.splash-container',{state:'detached',timeout:25000}).catch(()=>{});
  await p.waitForTimeout(1500);
  // list fixed overlays
  const overlays = await p.evaluate(()=>{
    return [...document.querySelectorAll('body > div, .fixed')].filter(el=>{
      const s=getComputedStyle(el); const r=el.getBoundingClientRect();
      return (s.position==='fixed'||s.position==='absolute') && r.width>200 && r.height>200 && +s.zIndex>50;
    }).map(el=>`${el.tagName}.${el.className.toString().slice(0,80)} z=${getComputedStyle(el).zIndex}`);
  });
  console.log('OVERLAYS:', JSON.stringify(overlays,null,1));
  const btn = p.locator('button',{hasText:'Marcar requisitos revisados'}).first();
  console.log('btn count:', await btn.count());
  if(await btn.count()){
    try{ await btn.click({timeout:5000}); console.log('click OK'); }
    catch(e){ console.log('click FAIL:', e.message.split('\n')[0]); }
  }
  await p.screenshot({path:'qa/screenshots-e2e/debug-verify.png'});
  await b.close();
})();
