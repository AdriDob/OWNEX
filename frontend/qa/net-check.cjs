const { chromium } = require('playwright');
const path = require('path'); const fs = require('fs');
const HOME = process.env.HOME;
const exe = path.join(HOME, '.cache/ms-playwright/chromium-1234/chrome-linux64/chrome');
(async () => {
  const browser = await chromium.launch({ headless: true, executablePath: fs.existsSync(exe) ? exe : undefined });
  const ctx = await browser.newContext();
  await ctx.addInitScript((t) => { try { localStorage.setItem('CATEYE-token', t); } catch(e){} }, process.env.OWNEX_QA_TOKEN);
  const page = await ctx.newPage();
  const bad = [];
  page.on('response', (r) => { if (r.status() >= 400 && r.url().includes('/api/')) bad.push(r.status() + ' ' + r.url().replace('http://localhost:5173','').replace('http://localhost:8000','')); });
  for (const r of ['/', '/investments', '/capital', '/decisions', '/earning']) {
    bad.length = 0;
    await page.goto('http://localhost:5173' + r, { waitUntil: 'domcontentloaded', timeout: 20000 });
    await page.waitForTimeout(5000);
    console.log('=== ' + r); bad.slice(0,12).forEach(b => console.log('  ' + b));
  }
  await browser.close();
})();
