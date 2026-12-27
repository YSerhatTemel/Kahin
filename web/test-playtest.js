// Headless check of the playtest page: node web/test-playtest.js [out.jsonl]
// Plays through the whole study with the mouse (swipes and taps), as a player would:
// consent, practice, levels won, lost, skipped, a reload in the middle of an attempt,
// then reads the exported records. Replay them with python/tools/aggregate_telemetry.py.
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');

const OUT = process.argv[2] || path.join(__dirname, 'shots', 'playtest-test.jsonl');
const URL = 'file://' + path.join(__dirname, 'dist', 'playtest.html') + '?test=1&levels=4&attempts=2';

(async () => {
  const browser = await chromium.launch({ executablePath: '/usr/bin/google-chrome', args: ['--no-sandbox'] });
  const errors = [];
  const check = (ok, what) => { if (!ok) errors.push(what); };
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 }, reducedMotion: 'reduce', acceptDownloads: true });
  const page = await ctx.newPage();
  page.on('pageerror', e => errors.push('pageerror: ' + e.message));
  page.on('console', m => { if (m.type() === 'error' && !/fonts\.g/.test(m.text())) errors.push('console: ' + m.text()); });
  await page.goto(URL);
  await page.waitForTimeout(300);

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
  const choose = (kind, seed) => page.evaluate(([kind, seed]) => {
    const K = window.__pt.K, s = window.__pt.state;
    const ag = kind === 'greedy' ? new K.GreedyAgent(seed) : new K.RandomAgent(seed);
    return ag.choose(s);
  }, [kind, seed]);
  const center = async i => {
    const b = await page.locator(`.c[data-i="${i}"]`).boundingBox();
    return [b.x + b.width / 2, b.y + b.height / 2];
  };
  let moveNo = 0;
  async function move(kind) {
    const [a, b] = await choose(kind, ++moveNo);
    const [ax, ay] = await center(a), [bx, by] = await center(b);
    if (moveNo % 3 === 0) {          // tap one gem, then its neighbour
      await page.mouse.click(ax, ay);
      await page.mouse.click(bx, by);
    } else {                          // swipe
      await page.mouse.move(ax, ay);
      await page.mouse.down();
      await page.mouse.move(bx, by, { steps: 4 });
      await page.mouse.up();
    }
    await page.waitForFunction(() => !window.__pt.busy);
    return [a, b];
  }
  async function playOut(kind, maxMoves = 999) {
    let n = 0;
    while ((await st()).status === 0 && n < maxMoves) { await move(kind); n++; }
    return n;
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
    await page.waitForTimeout(200);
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

  // the end banner should redraw in the other language, and the board should fit a phone
  const phone = await browser.newContext({ viewport: { width: 390, height: 844 }, reducedMotion: 'reduce' });
  const pp = await phone.newPage();
  pp.on('pageerror', e => errors.push('phone pageerror: ' + e.message));
  await pp.goto(URL);
  await pp.screenshot({ path: path.join(__dirname, 'shots', 'pt-phone-1-intro.png'), fullPage: true });
  await pp.check('#consent');
  await pp.click('#start');
  await pp.click('#skip-practice');
  const overflow = await pp.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
  check(!overflow, 'horizontal overflow on phone');
  await pp.screenshot({ path: path.join(__dirname, 'shots', 'pt-phone-2-level.png') });

  // ?pool limits the levels that can be drawn (pilot on the first 12)
  const pc = await browser.newContext({ viewport: { width: 1280, height: 900 }, reducedMotion: 'reduce' });
  const pq = await pc.newPage();
  pq.on('pageerror', e => errors.push('pool pageerror: ' + e.message));
  await pq.goto(URL.replace('levels=4', 'levels=all') + '&pool=L01-L03,L07');
  await pq.check('#consent');
  await pq.click('#start');
  const plan = await pq.evaluate(() => window.__pt.db.player.plan.slice().sort().join(','));
  check(plan === 'L01,L02,L03,L07', 'pool plan ' + plan);
  check((await pq.textContent('#info')).includes('4 bölüm'), 'info should count the pool levels');

  await browser.close();
  console.log(recs.length + ' records, ' + quits.length + ' quit; written to ' + OUT);
  if (errors.length) { console.log('PROBLEMS:\n' + errors.join('\n')); process.exit(1); }
  console.log('playtest page OK');
})();
