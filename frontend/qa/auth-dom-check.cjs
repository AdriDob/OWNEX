const { chromium } = require('playwright');
const path = require('path');
const fs = require('fs');
const HOME = process.env.HOME;
const exe = path.join(HOME, '.cache/ms-playwright/chromium-1234/chrome-linux64/chrome');
const TOKEN = process.env.OWNEX_QA_TOKEN;

(async () => {
  const browser = await chromium.launch({ headless: true, executablePath: fs.existsSync(exe) ? exe : undefined });
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  if (TOKEN) {
    await ctx.addInitScript((t) => {
      try { localStorage.setItem('CATEYE-token', t); } catch (e) {}
    }, TOKEN);
  }
  const page = await ctx.newPage();
  const errors = [];
  page.on('pageerror', (e) => errors.push(String(e).slice(0, 200)));
  page.on('console', (m) => { if (m.type() === 'error') errors.push('console: ' + m.text().slice(0, 160)); });
  const routes = process.argv[2] ? process.argv[2].split(',') : ['/'];
  for (const r of routes) {
    try {
      await page.goto('http://localhost:5173' + r, { waitUntil: 'domcontentloaded', timeout: 20000 });
      await page.waitForTimeout(4500);
      const info = await page.evaluate(() => {
        const app = document.querySelector('#app');
        const text = app ? app.innerText : '';
        return {
          url: location.pathname,
          textLen: text.length,
          textHead: text.slice(0, 300).replace(/\n+/g, ' | '),
          navItems: document.querySelectorAll('nav a, aside a, [class*=sidebar] a').length,
          h1: document.querySelector('h1')?.innerText || null,
          buttons: document.querySelectorAll('button').length,
        };
      });
      console.log(`=== ${r} ===`);
      console.log(JSON.stringify(info));
    } catch (e) {
      console.log(`=== ${r} === NAV-FAIL ${String(e).slice(0, 120)}`);
    }
  }
  console.log('=== JS-ERRORS ===');
  console.log(JSON.stringify(errors.slice(0, 10)));
  await browser.close();
})();
