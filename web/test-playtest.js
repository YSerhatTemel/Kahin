// Headless check of the playtest page: node web/test-playtest.js [out.jsonl]
// Plays through the whole study with the mouse (swipes and taps), as a player would:
// consent, practice, levels won, lost, skipped, a reload in the middle of an attempt,
// then reads the exported records. Replay them with python/tools/aggregate_telemetry.py.
// Shorter checks run next to it, each in its own page. Ends with exit code 1 when something is
// wrong. Needs Playwright (npm install --no-save playwright) and an installed Chrome;
// KAHIN_BROWSER=msedge takes Edge instead.
const { chromium } = require('playwright');
const { pathToFileURL } = require('url');
const fs = require('fs');
const path = require('path');

const OUT = process.argv[2] || path.join(__dirname, 'shots', 'playtest-test.jsonl');
const PAGE = pathToFileURL(path.join(__dirname, 'dist', 'playtest.html')).href + '?test=1';
const DESK = { viewport: { width: 1280, height: 900 } };
const errors = [];
const check = (ok, what) => { if (!ok) errors.push(what); };

// A player that has never been here. The page promises that nothing leaves the device.
async function open(browser, name, query, options) {
  const page = await (await browser.newContext({ locale: 'tr-TR', ...options })).newPage();
  page.on('pageerror', e => errors.push(name + ' pageerror: ' + e.message));
  page.on('console', m => { if (m.type() === 'error') errors.push(name + ' console: ' + m.text()); });
  page.on('request', r => { if (/^https?:/.test(r.url())) errors.push(name + ' asks the web for ' + r.url()); });
  await page.goto(PAGE + query);
  return page;
}
const choose = (page, kind, seed) => page.evaluate(([kind, seed]) => {
  const K = window.__pt.K, s = window.__pt.state;
  const ag = kind === 'greedy' ? new K.GreedyAgent(seed) : new K.RandomAgent(seed);
  return ag.choose(s);
}, [kind, seed]);
const still = page => page.waitForFunction(() => !window.__pt.busy);
// Plays a move by tapping one gem and then its neighbour, or by swiping; does not wait for the gems to fall
async function swap(page, [a, b], tap) {
  const center = async i => {
    const box = await page.locator(`.c[data-i="${i}"]`).boundingBox();
    return [box.x + box.width / 2, box.y + box.height / 2];
  };
  const [ax, ay] = await center(a), [bx, by] = await center(b);
  if (tap) {
    await page.mouse.click(ax, ay);
    await page.mouse.click(bx, by);
  } else {
    await page.mouse.move(ax, ay);
    await page.mouse.down();
    await page.mouse.move(bx, by, { steps: 4 });
    await page.mouse.up();
  }
}

async function study(browser) {
  const page = await open(browser, 'study', '&levels=4&attempts=2', { ...DESK, reducedMotion: 'reduce', acceptDownloads: true });

  // intro: start stays disabled until consent
  check(await page.isDisabled('#start'), 'start enabled before consent');
  check((await page.textContent('#info')).includes('kişisel bir proje'), 'info text missing');
  await page.screenshot({ path: path.join(__dirname, 'shots', 'pt-desk-1-intro.png') });
  await page.check('#consent');
  await page.click('#start');

  const st = () => page.evaluate(() => {
    const s = window.__pt.state;
    return { status: s.status, movesLeft: s.movesLeft, open: window.__pt.db.player && window.__pt.db.player.open };
  });
  let moveNo = 0;
  async function playOut(kind, maxMoves = 999) {
    for (let n = 0; n < maxMoves && (await st()).status === 0; n++) {
      moveNo++;
      await swap(page, await choose(page, kind, moveNo), moveNo % 3 === 0);
      await still(page);
    }
  }

  // practice: a few moves, then go to the test without finishing it
  await playOut('greedy', 3);
  check((await page.textContent('#tag')).length > 0, 'practice tag empty');
  check(await page.evaluate(() => window.__pt.db.records.length) === 0, 'practice was recorded');
  await page.screenshot({ path: path.join(__dirname, 'shots', 'pt-desk-2-practice.png') });
  await page.click('#skip-practice');

  // level 1: greedy, usually a win
  await playOut('greedy');
  await page.screenshot({ path: path.join(__dirname, 'shots', 'pt-desk-3-banner.png') });
  await page.click('#b-main');                         // next level, or retry after a loss
  if ((await page.textContent('#tag2')).includes('2 /')) { await playOut('greedy'); await page.click('#b-main'); }

  // level 2: random moves until the attempts run out (or a lucky win)
  for (let k = 0; k < 2; k++) {
    await playOut('random');
    const status = (await st()).status;
    await page.click('#b-main');                       // retry, or next level after the last try / a win
    if (status === 1) break;
  }

  // level 3: three moves, then reload (open attempt becomes quit), resume, then skip the level
  if ((await page.textContent('#tag')).includes('3')) {
    await playOut('greedy', 3);
    check((await st()).open.moves.length === 3, 'open attempt not saved after each move');
    await page.reload();
    check(await page.isVisible('#resume'), 'resume button missing after reload');
    await page.click('#resume');
    await playOut('greedy', 2);
    await page.click('#skip-level');
  }

  // level 4: greedy; then the results screen
  while (await page.isVisible('#s-play')) {
    await playOut('greedy');
    await page.click('#b-main');
  }
  check(await page.isVisible('#s-done'), 'results screen not shown');
  const data = await page.inputValue('#data');
  fs.writeFileSync(OUT, data);
  const recs = data.trim().split('\n').map(l => JSON.parse(l));
  const quits = recs.filter(r => r.result === 'quit');
  check(quits.length === 2, 'expected 2 quit records (reload + skip), got ' + quits.length);
  check(recs.every(r => r.v === 1 && r.player && r.session && /^\d+$/.test(r.seed) && Array.isArray(r.moves)), 'record fields');
  check(new Set(recs.map(r => r.session)).size === 2, 'a reload should start a new session');
  const [dl] = await Promise.all([page.waitForEvent('download'), page.click('#download')]);
  check(/^kahin-p-[0-9a-f]{8}-\d{4}-\d\d-\d\d\.txt$/.test(dl.suggestedFilename()), 'download name ' + dl.suggestedFilename());
  check(fs.readFileSync(await dl.path(), 'utf8') === data, 'downloaded file differs from the shown records');
  await page.click('#lang-en');
  check((await page.textContent('#s-done h2')) === 'Thank you!', 'language switch on results');
  await page.screenshot({ path: path.join(__dirname, 'shots', 'pt-desk-4-done.png'), fullPage: true });

  return recs;
}

async function phone(browser) {
  const page = await open(browser, 'phone', '&levels=4', { viewport: { width: 390, height: 844 }, reducedMotion: 'reduce' });
  await page.screenshot({ path: path.join(__dirname, 'shots', 'pt-phone-1-intro.png'), fullPage: true });
  await page.check('#consent');
  await page.click('#start');
  await page.click('#skip-practice');
  check(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), 'horizontal overflow on phone');
  await page.screenshot({ path: path.join(__dirname, 'shots', 'pt-phone-2-level.png') });
}

// ?pool limits the levels that can be drawn (pilot on the first 12)
async function pool(browser) {
  const page = await open(browser, 'pool', '&levels=all&pool=L01-L03,L07', DESK);
  await page.check('#consent');
  await page.click('#start');
  const plan = await page.evaluate(() => window.__pt.db.player.plan.slice().sort().join(','));
  check(plan === 'L01,L02,L03,L07', 'pool plan ' + plan);
  check((await page.textContent('#info')).includes('4 bölüm'), 'info should count the pool levels');
}

// Closing the page while the last gems still fall must not turn a finished game into "quit"
async function lastMove(browser) {
  const page = await open(browser, 'last move', '&levels=1&pool=L01', DESK);
  await page.check('#consent');
  await page.click('#start');
  await page.click('#skip-practice');
  let status = 0;
  for (let n = 1; !status; n++) {
    await still(page);
    await swap(page, await choose(page, 'greedy', n));
    status = await page.evaluate(() => window.__pt.state.status);
  }
  await page.reload();
  const log = await page.evaluate(() => window.__pt.db.records.map(r => r.result).join(','));
  check(log === (status === 1 ? 'won' : 'lost'), `a game that ended with status ${status} was logged as "${log}"`);
}

// Leaving the practice board in the middle of a move, and the line that explains the obstacles
async function firstLevel(browser) {
  const page = await open(browser, 'first level', '&levels=1&pool=L05', DESK);
  await page.check('#consent');
  await page.click('#start');
  check(!await page.isVisible('#obstacles'), 'the practice board has no obstacles to explain');
  await swap(page, await choose(page, 'greedy', 1));
  await page.click('#skip-practice');
  for (let k = 0; k < 20; k++) {
    const [drawn, cells] = await page.evaluate(() => [document.querySelectorAll('.c').length, window.__pt.state.n]);
    if (drawn !== cells) { check(false, `${drawn} cells drawn for a board of ${cells}`); break; }
    await page.waitForTimeout(50);
  }
  const explained = {};
  for (const id of ['L01', 'L04', 'L06']) {
    const other = await open(browser, id, '&levels=1&pool=' + id, DESK);
    await other.check('#consent');
    await other.click('#start');
    await other.click('#skip-practice');
    explained[id] = await other.isVisible('#obstacles') ? await other.textContent('#obstacles') : '';
  }
  check(explained.L01 === '' && /[Kk]asa/.test(explained.L04) && /[Kk]aya/.test(explained.L06), 'obstacle line: ' + JSON.stringify(explained));
}

(async () => {
  const browser = await chromium.launch({ channel: process.env.KAHIN_BROWSER || 'chrome' });
  const [recs] = await Promise.all([study, phone, pool, lastMove, firstLevel].map(f => f(browser).catch(e => { errors.push(`${f.name}: ${e.message}`); return []; })));
  await browser.close();
  console.log(`${recs.length} records, ${recs.filter(r => r.result === 'quit').length} quit; written to ${OUT}`);
  if (errors.length) { console.log('PROBLEMS:\n' + errors.join('\n')); process.exit(1); }
  console.log('playtest page OK');
})();
