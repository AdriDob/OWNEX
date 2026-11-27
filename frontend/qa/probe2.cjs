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
  const info = await p.evaluate(()=>{
    const el=[...document.querySelectorAll('div.fixed.inset-0')].find(d=>getComputedStyle(d).zIndex==='100');
    if(!el) return null;
    return {html: el.outerHTML.slice(0,800), text: el.innerText?.slice(0,400)};
  });
  console.log(JSON.stringify(info,null,1));
  await b.close();
})();
