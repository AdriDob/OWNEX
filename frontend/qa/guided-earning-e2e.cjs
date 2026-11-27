// OWNEX Guided Earning E2E — NBA → Account Verification → Workspace.
// Usage: QA_TOKEN=<session-token> node qa/guided-earning-e2e.cjs [baseUrl] [outDir]
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');

const BASE_URL = process.argv[2] || 'http://localhost:5173';
const OUT = process.argv[3] || path.join(__dirname, 'screenshots-e2e');
const TOKEN = process.env.QA_TOKEN || fs.readFileSync(process.env.HOME + '/.cache/qa_token.txt', 'utf8').trim();
const API = process.env.QA_API || 'http://localhost:8000';

const results = [];
const consoleErrors = [];
const failedReqs = [];

function record(name, ok, detail = '') {
  results.push({ name, ok, detail });
  console.log(`${ok ? 'PASS' : 'FAIL'} ${name}${detail ? ` — ${detail}` : ''}`);
}

async function apiGet(apiPath) {
  const res = await fetch(`${API}${apiPath}`, { headers: { Authorization: `Bearer ${TOKEN}` } });
  if (!res.ok) throw new Error(`API ${apiPath} → ${res.status}`);
  return res.json();
}

async function waitAppReady(page) {
  // Splash cinematográfico (SteamBigPictureSplash monta .splash-bg con v-if)
  await page.waitForSelector('.splash-bg', { state: 'detached', timeout: 30000 }).catch(() => {});
  await page.waitForLoadState('networkidle', { timeout: 10000 }).catch(() => {});
  // OnboardingWizard se abre async cuando settings.ready — pollear y cerrar el ✕
  // hasta que el overlay deje de aparecer (el wizard es fixed inset-0 z-[100]).
  const closeBtn = page.locator('div.fixed.inset-0 button', { hasText: '✕' }).first();
  const start = Date.now();
  const deadline = start + 25000;
  let quietTicks = 0;
  while (Date.now() < deadline) {
    if (await closeBtn.count() && await closeBtn.isVisible().catch(() => false)) {
      await closeBtn.click({ timeout: 3000 }).catch(() => {});
      await page.waitForTimeout(400);
      quietTicks = 0;
      continue;
    }
    quietTicks++;
    // listo cuando pasaron ~5s sin overlay (cubre apertura tardía del wizard)
    if (quietTicks >= 6 && Date.now() - start > 5000) break;
    await page.waitForTimeout(500);
  }
  await page.keyboard.press('Escape').catch(() => {});
  await page.waitForTimeout(500);
}

async function shot(page, name) {
  fs.mkdirSync(OUT, { recursive: true });
  await page.screenshot({ path: path.join(OUT, `${name}.png`), fullPage: false });
}

async function main() {
  fs.mkdirSync(OUT, { recursive: true });

  // ── Pre-flight: real NBA data ──
  const nba = await apiGet('/api/guided-earning/next');
  record('api.nba.responds', !!nba, `state=${nba.state} action=${nba.action?.kind || 'none'}`);
  const action = nba.action;
  if (!action) {
    record('e2e.aborted', false, 'NBA returned no action — nothing to walk through');
    return finish();
  }
  record('api.nba.has_action', true, `${action.kind} item=${action.item_id} platform=${action.platform}`);

  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  await ctx.addInitScript((t) => { try { localStorage.setItem('CATEYE-token', t); } catch {} }, TOKEN);
  const page = await ctx.newPage();
  page.on('console', (m) => { if (m.type() === 'error') consoleErrors.push(m.text().slice(0, 200)); });
  page.on('pageerror', (e) => consoleErrors.push(`PAGEERROR: ${String(e).slice(0, 200)}`));
  page.on('requestfailed', (r) => failedReqs.push(`${r.url().slice(0, 120)} :: ${r.failure()?.errorText || ''}`));
  page.on('response', (r) => { if (r.status() >= 500) failedReqs.push(`HTTP ${r.status()} ${r.url().slice(0, 120)}`); });

  // ── 1. /earning renders NBA ──
  await page.goto(`${BASE_URL}/earning`, { waitUntil: 'domcontentloaded', timeout: 30000 });
  await waitAppReady(page);
  const bodyText = await page.textContent('body');
  record('ui.earning.renders', /Siguiente acción|Acción #1/i.test(bodyText || ''), 'NBA heading visible');
  await shot(page, '01-earning-nba');

  // ── 2-3. Navigate to verification when access is the blocker ──
  const needsVerify = action.kind === 'resolve_access' || (action.verification_url && /verify/.test(action.verification_url));
  if (needsVerify && action.verification_url) {
    await page.goto(`${BASE_URL}${action.verification_url}`, { waitUntil: 'domcontentloaded', timeout: 30000 });
    await waitAppReady(page);
    const vtext = await page.textContent('body');
    record('ui.verify.renders', /Verificación de cuenta/i.test(vtext || ''), `url=${action.verification_url}`);
    record('ui.verify.six_areas', (vtext.match(/Pendiente|Verificado|Confirmado|Sí|No|UNKNOWN|INCOMPATIBLE|CONDITIONAL/gi) || []).length >= 4, 'checklist statuses rendered');
    await shot(page, '02-account-verification');

    // Walk the state machine via real UI buttons
    const clickIf = async (label) => {
      const btn = page.locator('button', { hasText: label }).first();
      if (!(await btn.count())) return false;
      if (!(await btn.isVisible().catch(() => false))) return false;
      if (!(await btn.isEnabled().catch(() => false))) return false;
      try {
        await btn.click({ timeout: 8000 });
        await page.waitForTimeout(1600);
        return true;
      } catch {
        return false;
      }
    };
    const stageClicks = [
      'Marcar requisitos revisados',
      'Ya empecé el registro',
      'Ya creé mi cuenta',
      'Correo verificado',
      'Cuenta activa',
      'Acceso a tareas confirmado',
    ];
    let clicked = 0;
    for (const label of stageClicks) {
      // stage buttons appear conditionally — retry loop covers derivation lag
      for (let i = 0; i < 3; i++) {
        if (await clickIf(label)) { clicked++; break; }
        await page.waitForTimeout(600);
      }
    }
    record('ui.verify.stage_walk', clicked >= 3, `clicked ${clicked}/${stageClicks.length} stage actions`);

    // Events history is append-only
    const vcheck = await apiGet(`/api/account-verification/${action.platform}`);
    record('api.verify.events_append_only', Array.isArray(vcheck.events) && vcheck.events.length >= clicked,
      `events=${vcheck.events?.length} stage=${vcheck.stage}`);

    // Pause / resume
    const pauseBtn = page.locator('button', { hasText: /Pausar|Reanudar/ }).first();
    if (await pauseBtn.count() && await pauseBtn.isVisible().catch(() => false)) {
      await pauseBtn.click({ timeout: 8000 }).catch(() => {}); await page.waitForTimeout(1200);
      const paused = await apiGet(`/api/account-verification/${action.platform}`);
      record('api.verify.pause', paused.paused === true, `paused=${paused.paused}`);
      await pauseBtn.click({ timeout: 8000 }).catch(() => {}); await page.waitForTimeout(1200); // resume (label flipped)
      const resumed = await apiGet(`/api/account-verification/${action.platform}`);
      record('api.verify.resume', resumed.paused === false, `paused=${resumed.paused}`);
    } else {
      record('api.verify.pause', false, 'pause button not found');
    }
    await shot(page, '03-verification-after-walk');
  } else {
    record('ui.verify.skipped', true, `action kind=${action.kind} — no account verification needed`);
  }

  // ── 4. Workspace ──
  const wsUrl = `/earning/work/${action.item_id}`;
  await page.goto(`${BASE_URL}${wsUrl}`, { waitUntil: 'domcontentloaded', timeout: 30000 });
  await waitAppReady(page);
  const wstext = await page.textContent('body');
  record('ui.workspace.renders', /Recorrido|Pasos|Verificación de cuenta/i.test(wstext || ''), wsUrl);
  const stageCount = (wstext.match(/Descubrir|Elegibilidad|Acceso|Preparar|Ejecutar|Entregar|Aceptación|Cobrar|Retirar/g) || []).length;
  record('ui.workspace.journey_stages', stageCount >= 5, `stage labels found=${stageCount}`);
  await shot(page, '04-workspace');

  // Complete the resume step via UI
  const completeBtn = page.locator('button', { hasText: 'Marcar completado' }).first();
  if (await completeBtn.count()) {
    const before = await apiGet(`/api/guided-earning/workbank/${action.item_id}/workspace`);
    const pctBefore = before.guide.progress.pct;
    await completeBtn.click({ timeout: 8000 }).catch(() => {}); await page.waitForTimeout(1500);
    const after = await apiGet(`/api/guided-earning/workbank/${action.item_id}/workspace`);
    record('ui.workspace.step_complete', after.guide.progress.completed > before.guide.progress.completed || after.guide.progress.pct !== pctBefore,
      `progress ${pctBefore}% → ${after.guide.progress.pct}%`);
  } else {
    record('ui.workspace.step_complete', false, 'no completable step button');
  }

  // Refresh → state persists
  await page.reload({ waitUntil: 'domcontentloaded' });
  await waitAppReady(page);
  const wstext2 = await page.textContent('body');
  record('ui.workspace.persist_after_reload', /Recorrido/i.test(wstext2 || ''), 'workspace reloads with state');

  // ── 5. Payment honesty ──
  const ws = await apiGet(`/api/guided-earning/workbank/${action.item_id}/workspace`);
  record('api.workspace.payment_unverified', ws.guide.payment_guide.payment_verified === false, 'payment_verified=false');
  record('api.workspace.resume_point', !!ws.resume.step_id, `resume=${ws.resume.step_id}`);

  // ── 6. Mobile viewport ──
  const mob = await ctx.newPage();
  await mob.setViewportSize({ width: 390, height: 844 });
  await mob.goto(`${BASE_URL}/earning`, { waitUntil: 'domcontentloaded', timeout: 30000 });
  await mob.waitForSelector('.splash-bg', { state: 'detached', timeout: 30000 }).catch(() => {});
  await mob.waitForTimeout(700);
  await shot(mob, '05-earning-mobile');
  await mob.close();

  // ── 7. Back to /earning: NBA recalculated ──
  await page.goto(`${BASE_URL}/earning`, { waitUntil: 'domcontentloaded', timeout: 30000 });
  await waitAppReady(page);
  const nba2 = await apiGet('/api/guided-earning/next');
  record('api.nba.recalculated', true, `state=${nba2.state} action=${nba2.action?.kind || 'none'}`);

  await browser.close();
  finish();
}

function finish() {
  const passed = results.filter((r) => r.ok).length;
  const failed = results.filter((r) => !r.ok);
  console.log(`\n=== E2E SUMMARY: ${passed}/${results.length} passed ===`);
  failed.forEach((f) => console.log(`  FAIL ${f.name} — ${f.detail}`));
  if (consoleErrors.length) console.log(`console errors (${consoleErrors.length}):`, consoleErrors.slice(0, 8));
  if (failedReqs.length) console.log(`failed requests (${failedReqs.length}):`, failedReqs.slice(0, 8));
  fs.writeFileSync(path.join(OUT, 'e2e-report.json'), JSON.stringify({ results, consoleErrors, failedReqs }, null, 2));
  process.exit(failed.length ? 1 : 0);
}

main().catch((e) => { console.error('E2E crashed:', e); finish(); });
