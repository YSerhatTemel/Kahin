// Headless check of the Lab page: node web/test-ui.js [part of a check's name]
// Every check has a page of its own, four of them run side by side, and none reaches the web.
// Ends with exit code 1 when something is wrong. Needs Playwright (npm install --no-save playwright)
// and an installed Chrome; KAHIN_BROWSER=msedge takes Edge instead. Screenshots go to web/shots/.
const { chromium } = require('playwright');
const { pathToFileURL } = require('url');
const fs = require('fs');
const path = require('path');

const PAGE = pathToFileURL(path.join(__dirname, 'dist', 'index.html')).href;
const DESK = { viewport: { width: 1280, height: 900 } }, PHONE = { viewport: { width: 390, height: 844 }, reducedMotion: 'reduce' };
const SMALL = { id: 'small', name: 'Small', width: 5, height: 5, colors: 4, moves: 6, grid: ['.....', '.....', '.....', '.....', 'BB.BB'], goals: [{ type: 'box' }] };

// The games that the Python runner played: results/py-runs.csv
const published = (level, agent) => fs.readFileSync(path.join(__dirname, '..', 'results', 'py-runs.csv'), 'utf8').split(/\r?\n/)
  .map(l => l.split(',')).filter(c => c[0] === level && c[1] === agent).map(c => [c[4] === '1', +c[7]]);

const cell = i => `.c[data-i="${i}"]`;
const mine = page => page.evaluate(() => self.__kahinLab.mine);
const text = (page, sel) => page.textContent(sel);
const still = page => page.waitForFunction(() => !self.__kahinLab.busy, null, { timeout: 20000 });
const fits = page => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth);
const pick = async (page, id) => page.click(`#levels button[data-k="${await page.evaluate(id => self.__kahinLab.LEVELS.findIndex(l => l.id === id), id)}"]`);
const middle = async (page, sel) => { const b = await page.locator(sel).boundingBox(); return [b.x + b.width / 2, b.y + b.height / 2]; };
async function paste(page, level) {
  await page.click('#tab-edit');
  await page.fill('#json', typeof level === 'string' ? level : JSON.stringify(level));
  await page.click('#load');
}
async function playtest(page, runs = '50') {
  await page.selectOption('#runs', runs);
  await page.click('#run');
  await page.waitForFunction(() => document.querySelector('#results').children.length > 0, null, { timeout: 120000 });
}
// Starts the move that the hint shows, and does not wait for the gems to fall
async function startMove(page) {
  await page.click('#hint');
  for (const i of await page.$$eval('.c.hint', els => els.map(e => +e.dataset.i))) await page.click(cell(i));
}

async function tour(page, ok, name) {
  const shot = (n, fullPage) => page.screenshot({ path: path.join(__dirname, 'shots', `${name}-${n}.png`), fullPage: !!fullPage });
  await shot('1-start');
  let moves = 0;
  while (moves < 6 && !await page.$eval('#banner', b => b.classList.contains('show'))) {
    await startMove(page);
    await still(page);
    await page.waitForTimeout(100);
    moves++;
  }
  ok(+await text(page, '#moves') === 15 - moves, `${moves} moves played, but the counter shows ${await text(page, '#moves')}`);
  await shot('2-played');

  await page.click('#tab-edit');
  await page.click('#tools button[data-tool="S"]');
  await page.click(cell(0));
  await page.click(cell(1));
  ok(JSON.parse(await page.inputValue('#json')).grid[0].startsWith('SS'), 'painting did not change the level');
  ok((await text(page, '#edit-msg')) === 'This level works.' || (await page.getAttribute('#edit-msg', 'class')).includes('ok'), 'the painted level is not valid');
  ok(await fits(page), 'the editor is wider than the window');
  await shot('3-edit', true);

  await page.click('#testmine');
  await playtest(page);
  ok((await text(page, '.verdict b')).length > 0, 'no verdict');
  ok(await page.$$eval('.bar', els => els.length) === 2, 'expected two agents');
  ok(await page.$$eval('#strip circle', els => els.length - Object.keys(self.__kahinLab.SAMPLE).length) === 1, 'the comparison should show every sample and this level');
  ok(await page.$$eval('#hist path', els => els.length) > 0, 'no histogram');
  ok(await fits(page), 'the results are wider than the window');
  await page.click('#lang-tr');
  ok(await text(page, '#tab-play') === 'Oyna', 'the language switch does not work');
  ok(/^%\d+$/.test(await text(page, '.bar output')), 'Turkish writes the percent sign first');
  ok(await fits(page), 'the Turkish results are wider than the window');
  await shot('4-test', true);
}

const CHECKS = {
  'desktop tour': [DESK, (page, ok) => tour(page, ok, 'desk')],
  'phone tour': [PHONE, (page, ok) => tour(page, ok, 'phone')],

  async 'same games as the runners'(page, ok) {
    await page.click('#tab-test');
    await page.check('#a-mcts50');
    await playtest(page);
    const rows = await page.evaluate(() => Object.entries(self.__kahinLab.tested.rows).map(([agent, games]) => [agent, games.map(g => [g.won && g.used <= 15, Math.min(15, g.used)])]));
    ok(rows.length === 3, 'expected three agents');
    for (const [agent, games] of rows) ok(JSON.stringify(games) === JSON.stringify(published('L01', agent).slice(0, 50)), `L01 ${agent}: other games than in results/py-runs.csv`);
  },

  'watching an agent': [{ ...DESK, reducedMotion: 'reduce' }, async (page, ok) => {
    const over = () => page.waitForFunction(() => !self.__kahinLab.watched, null, { timeout: 60000 });
    const game = () => page.evaluate(() => [self.__kahinLab.state.status === 1, self.__kahinLab.state.movesUsed]);
    await page.click('#watch');
    ok(await page.isDisabled('#hint'), 'the hint button should rest while an agent plays');
    await over();
    ok(JSON.stringify(await game()) === JSON.stringify(published('L01', 'greedy')[0]), `the watched game (${await game()}) is not game 0 of the batch test`);
    await page.click('#restart');
    await page.click('#watch');
    await page.waitForFunction(() => self.__kahinLab.state.movesUsed > 0, null, { timeout: 20000 });
    await page.click(cell(0));                          // the player takes over
    ok(await page.evaluate(() => !self.__kahinLab.watched), 'touching the board should stop the agent');
    const used = (await game())[1];
    await page.waitForTimeout(900);
    ok((await game())[1] === used, 'the agent played on after it was stopped');
    ok(!await page.isDisabled('#hint'), 'the hint button should work again');
  }],

  async 'undo and redo'(page, ok) {
    const sample = await page.evaluate(() => self.__kahinLab.LEVELS.find(l => l.id === 'L13'));
    await pick(page, 'L13');
    await page.click('#editcopy');
    let lv = await mine(page);
    ok(lv.id === 'L13-copy' && JSON.stringify(lv.grid) === JSON.stringify(sample.grid), 'the copy differs from L13');
    await page.click('#undo');
    ok((await mine(page)).id === 'MINE', 'undo should bring the previous level back');
    await page.click('#redo');
    ok((await mine(page)).id === 'L13-copy', 'redo should bring the copy back');

    // one stroke, released outside the board, is one step
    const before = JSON.stringify((await mine(page)).grid);
    await page.click('#tools button[data-tool="B"]');
    const [x0, y] = await middle(page, cell(36)), [x1] = await middle(page, cell(44));
    await page.mouse.move(x0, y);
    await page.mouse.down();
    await page.mouse.move(x1, y, { steps: 20 });
    await page.mouse.move(x1, 2, { steps: 2 });
    await page.mouse.up();
    const painted = JSON.stringify((await mine(page)).grid);
    ok((await mine(page)).grid[4] === 'BBBBBBBBB', 'the stroke painted ' + (await mine(page)).grid[4]);
    await page.mouse.move(x0, y, { steps: 5 });
    ok(JSON.stringify((await mine(page)).grid) === painted, 'the pen still paints after it was lifted outside the board');
    await page.keyboard.press('Control+z');
    ok(JSON.stringify((await mine(page)).grid) === before, 'one undo should take the whole stroke back');
    await page.keyboard.press('Control+y');
    ok(JSON.stringify((await mine(page)).grid) === painted, 'Ctrl+Y should paint the stroke again');

    await page.click('#clearmine');
    ok((await mine(page)).id === 'MINE', 'start over should load the first level');
    await page.reload();                                 // the level and its steps outlive the page
    await page.click('#tab-edit');
    await page.click('#undo');
    ok(JSON.stringify((await mine(page)).grid) === painted, 'undo after a reload should bring the level back');
  },

  async 'level files'(page, ok) {
    await paste(page, SMALL);
    await page.fill('#m-name', 'Ağaç evi');
    await page.press('#m-name', 'Tab');
    await page.fill('#m-id', 'ev/1 b');
    await page.press('#m-id', 'Tab');
    const level = { ...SMALL, id: 'ev1b', name: 'Ağaç evi' };
    const [file] = await Promise.all([page.waitForEvent('download'), page.click('#savefile')]);
    ok(file.suggestedFilename() === 'ev1b.json', 'file name ' + file.suggestedFilename());
    const saved = fs.readFileSync(await file.path());
    ok(saved.toString() === JSON.stringify(level, null, 2), 'the saved file is not the level');
    await page.click('#clearmine');
    await page.setInputFiles('#file', { name: 'ev1b.json', mimeType: 'application/json', buffer: saved });
    await page.waitForFunction(() => self.__kahinLab.mine.id === 'ev1b');
    ok(JSON.stringify(await mine(page)) === JSON.stringify(level), 'the opened level differs from the saved one');
    for (const bad of ['no json', '[]', '{"grid":5}', JSON.stringify({ ...SMALL, width: 6 }), JSON.stringify({ ...SMALL, goals: [] }), JSON.stringify({ ...SMALL, grid: ['.....', '.....', '..x..', '.....', '.....'] })]) {
      await page.fill('#json', bad);
      await page.click('#load');
      ok((await page.getAttribute('#edit-msg', 'class')).includes('err') && (await mine(page)).id === 'ev1b', 'accepted a broken level: ' + bad);
    }
  },

  async 'interrupted moves'(page, ok) {
    await startMove(page);
    await page.click('#tab-edit');
    await page.waitForTimeout(1500);
    ok(await page.$eval('#board', b => b.classList.contains('edit') && !b.querySelector('use[href^="#g"]')), 'the game board came back into the editor');
    await pick(page, 'L01');
    await startMove(page);
    await pick(page, 'L05');                              // from 64 cells to 81
    for (let k = 0; k < 20; k++) {
      const [drawn, cells] = await page.evaluate(() => [document.querySelectorAll('.c').length, self.__kahinLab.state.n]);
      if (drawn !== cells) { ok(false, `${drawn} cells drawn for a board of ${cells}`); break; }
      await page.waitForTimeout(50);
    }
    ok(await page.evaluate(() => self.__kahinLab.state.movesUsed) === 0, 'the new level should start fresh');
  },

  async 'unfinished level'(page, ok) {
    await paste(page, SMALL);
    await page.click('#g-box');                           // no goal left
    await page.click('#tab-play');
    ok((await text(page, '#play-msg')).length > 0, 'the page should say why the level cannot start');
    for (const b of ['#hint', '#restart', '#newboard', '#watch']) await page.click(b);
    await page.press('#board', 'ArrowRight');
    await page.click('#tab-test');
    await page.click('#run');
    ok((await text(page, '#prog-text')).length > 0, 'the playtest should say what is missing');
    await pick(page, 'L01');
    ok(await page.evaluate(() => self.__kahinLab.state.status) === 0, 'a sample level should start again');
  },

  async 'results and charts'(page, ok) {
    await paste(page, SMALL);
    await page.click('#testmine');
    await page.check('#a-mcts50');
    await playtest(page);
    const agents = () => page.$$eval('.bar > span', els => els.map(e => e.textContent).join());
    ok(await agents() === 'Random,Greedy,MCTS-50', 'agents ' + await agents());
    // charts that were laid out while the tab was hidden
    await page.click('#tab-play');
    await page.click('#lang-tr');
    await page.click('#tab-test');
    await page.waitForFunction(() => document.querySelector('#strip svg') && document.querySelector('#hist svg'), null, { timeout: 3000 }).catch(() => ok(false, 'the charts are empty after the tab was hidden'));
    await page.press('#strip svg', 'ArrowRight');
    ok(/^%\d+L\d\d /.test(await text(page, '#strip .tip')), 'tooltip by keyboard: ' + await text(page, '#strip .tip'));
    await page.hover('#strip .ours');
    ok((await text(page, '#strip .tip')).includes('Bu bölüm'), 'tooltip by mouse: ' + await text(page, '#strip .tip'));
    // a suggested move limit; planned games do not count for another limit
    const limit = +await page.getAttribute('#results button[data-limit]', 'data-limit');
    await page.click('#results button[data-limit]');
    ok((await mine(page)).moves === limit && limit !== SMALL.moves, 'the move limit was not taken over');
    ok(await agents() === 'Random,Greedy', 'MCTS results of another move limit are still shown');
    ok(+(await text(page, '.bar.ref output')).slice(1) >= 30, 'the limit does not reach its target');
    await page.click('#tab-edit');
    await page.click('#undo');
    await page.click('#tab-test');
    ok(await agents() === 'Random,Greedy,MCTS-50', 'the results should fit again after undo');
    await page.click('#tab-edit');
    await page.click('#tools button[data-tool="S"]');
    await page.click(cell(0));
    await page.click('#tab-test');
    ok(await page.$$eval('#results > *', els => els.length) === 0, 'results of another board are still shown');
  },

  async 'keyboard'(page, ok) {
    await page.press('#tab-play', 'ArrowRight');
    ok(await page.getAttribute('#tab-edit', 'aria-selected') === 'true', 'the arrow keys should change the tab');
    await page.press('#tools button[data-tool="B"]', 'Enter');
    ok(await page.evaluate(() => document.activeElement.dataset.tool) === 'B', 'choosing a tool loses the focus');
    for (const k of ['ArrowDown', 'ArrowRight', 'Enter']) await page.press('#board', k);
    ok((await mine(page)).grid[1] === '.B......', 'painting with the keyboard: ' + (await mine(page)).grid[1]);
    await page.press('#levels button[data-k="1"]', 'Enter');
    ok(await page.evaluate(() => document.activeElement.dataset.k) === '1', 'choosing a level loses the focus');
    await page.click('#hint');
    const [a, b] = await page.$$eval('.c.hint', els => els.map(e => +e.dataset.i)), w = await page.evaluate(() => self.__kahinLab.state.w);
    const keys = [...Array(Math.floor(a / w)).fill('ArrowDown'), ...Array(a % w).fill('ArrowRight'), 'Enter', b === a + 1 ? 'ArrowRight' : 'ArrowDown'];
    await page.evaluate(() => document.activeElement.blur());
    for (const k of ['ArrowUp', 'ArrowLeft', ...keys]) await page.press('#board', k);
    ok(await page.evaluate(() => self.__kahinLab.state.movesUsed) === 1, 'a move with the keyboard was not played');
  },

  // the README links to single tabs of the live page
  async 'links into the page'(page, ok) {
    const opens = async (query, level, tab, lang) => {
      await page.goto(PAGE + query);
      const at = await page.evaluate(() => [document.querySelector('#levels [aria-pressed=true] b').textContent, document.querySelector('#tabs [aria-selected=true]').id, document.documentElement.lang].join());
      ok(at === `${level},tab-${tab},${lang}`, `${query} opens ${at}`);
    };
    await opens('?level=L25&tab=test&lang=tr', 'L25', 'test', 'tr');
    ok(await page.evaluate(() => {
      const on = document.querySelector('#levels [aria-pressed=true]').getBoundingClientRect(), box = document.querySelector('#levels').getBoundingClientRect();
      return on.left >= box.left && on.right <= box.right;
    }), 'the level of the link is out of sight');
    await opens('?tab=edit', '★', 'edit', 'en');         // and the Turkish of the last link was for that visit only
    await opens('?level=L99&tab=x&lang=de', 'L01', 'play', 'en');
  }
};

(async () => {
  const browser = await chromium.launch({ channel: process.env.KAHIN_BROWSER || 'chrome' });
  const todo = Object.entries(CHECKS).filter(([name]) => name.includes(process.argv[2] || ''));
  let bad = todo.length ? 0 : 1;
  async function lane() {
    while (todo.length) {
      const [name, check] = todo.shift(), [options, run] = Array.isArray(check) ? check : [DESK, check];
      const problems = [], start = Date.now(), ok = (good, what) => { if (!good) problems.push(what); };
      const context = await browser.newContext({ locale: 'en-US', ...options });
      try {
        await context.route(/^https?:/, r => r.abort());  // the page has to work without its web fonts
        const page = await context.newPage();
        page.on('pageerror', e => problems.push('page error: ' + e.message));
        page.on('console', m => { if (m.type() === 'error' && !/^Failed to load resource/.test(m.text())) problems.push('console: ' + m.text()); });
        await page.goto(PAGE);
        await pick(page, 'L01');
        await run(page, ok);
      } catch (e) { problems.push(e.message); }
      await context.close();
      bad += problems.length;
      console.log(`${problems.length ? 'FAIL' : 'ok  '} ${name} (${((Date.now() - start) / 1000).toFixed(1)} s)${problems.map(p => '\n       ' + p).join('')}`);
    }
  }
  await Promise.all([lane(), lane(), lane(), lane()]);
  await browser.close();
  console.log(bad ? `Lab page: ${bad} problems` : 'Lab page OK');
  process.exitCode = bad ? 1 : 0;
})().catch(e => { console.error(e); process.exit(1); });
