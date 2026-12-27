// Headless check of the Lab page: node web/test-ui.js
const { chromium } = require('playwright');
const path = require('path');
(async () => {
  const browser = await chromium.launch({ executablePath: '/usr/bin/google-chrome', args: ['--no-sandbox'] });
  const errors = [];
  for (const [w, h, name] of [[1280, 900, 'desk'], [390, 844, 'phone']]) {
    const page = await browser.newPage({ viewport: { width: w, height: h } });
    page.on('pageerror', e => errors.push(name + ' pageerror: ' + e.message));
    page.on('console', m => { if (m.type() === 'error' && !/accounts\.google|fonts\.g/.test(m.text())) errors.push(name + ' console: ' + m.text()); });
    await page.goto('file://' + path.join(__dirname, 'dist', 'index.html'));
    await page.waitForTimeout(600);
    await page.screenshot({ path: path.join(__dirname, 'shots', name + '-1-start.png'), fullPage: false });
    // play 6 moves via the hint button + tap-tap on the hinted cells
    for (let k = 0; k < 6; k++) {
      await page.click('#hint');
      const cells = await page.$$eval('.c.hint', els => els.map(e => +e.dataset.i));
      if (cells.length !== 2) { errors.push(name + ' hint gave ' + cells.length + ' cells'); break; }
      await page.click(`.c[data-i="${cells[0]}"]`);
      await page.click(`.c[data-i="${cells[1]}"]`);
      await page.waitForFunction(() => !self.__kahinLab.busy, null, { timeout: 20000 }); await page.waitForTimeout(100);
      if (await page.$eval('#banner', b => b.classList.contains('show'))) break;
    }
    const movesLeft = await page.$eval('#moves', e => e.textContent);
    await page.screenshot({ path: path.join(__dirname, 'shots', name + '-2-played.png') });
    // editor
    await page.click('#tab-edit');
    await page.waitForTimeout(200);
    await page.click('#tools button[data-tool="S"]');
    await page.click('.c[data-i="0"]');
    await page.click('.c[data-i="1"]');
    const json = await page.$eval('#json', e => e.value);
    const parsed = JSON.parse(json);
    if (parsed.grid[0].slice(0, 2) !== 'SS') errors.push(name + ' paint failed: ' + parsed.grid[0]);
    const msg = await page.$eval('#edit-msg', e => e.textContent);
    await page.screenshot({ path: path.join(__dirname, 'shots', name + '-3-edit.png'), fullPage: true });
    // playtest my level
    await page.click('#testmine');
    await page.selectOption('#runs', '50');
    await page.click('#run');
    await page.waitForFunction(() => document.querySelector('#results').children.length > 0, null, { timeout: 120000 });
    await page.waitForTimeout(300);
    const verdict = await page.$eval('.verdict b', e => e.textContent);
    const bars = await page.$$eval('.bar output', els => els.map(e => e.textContent));
    await page.screenshot({ path: path.join(__dirname, 'shots', name + '-4-test.png'), fullPage: true });
    // language
    await page.click('#lang-tr');
    const tabText = await page.$eval('#tab-play', e => e.textContent);
    console.log(JSON.stringify({ name, movesLeft, editMsg: msg, verdict, bars, tabText }));
    await page.close();
  }
  console.log('errors:', JSON.stringify(errors));
  await browser.close();
})();
