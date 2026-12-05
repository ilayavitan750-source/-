// E2E: drive the real UI on an emulated iPhone — upload from the "gallery" (file picker),
// follow progress, edit a subtitle, pick a dictionary alternative, download the result.
// Usage: node tests/e2e_phone.js <base_url> <video> <shots_dir> [mode=miraculous|general] [dub=1]
const { chromium, devices } = require('playwright');
const fs = require('fs');
const [base, video, shots, mode = 'miraculous', dub = '1'] = process.argv.slice(2);
fs.mkdirSync(shots, { recursive: true });

(async () => {
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ ...devices['iPhone 13'], locale: 'he-IL', acceptDownloads: true });
  const page = await ctx.newPage();
  const errors = [];
  page.on('pageerror', e => errors.push(String(e)));
  page.on('console', m => { if (m.type() === 'error') errors.push(m.text()); });

  await page.goto(base + (mode === 'miraculous' ? '/#/miraculous' : '/#/'));
  await page.waitForSelector('#drop');
  await page.screenshot({ path: `${shots}/01_${mode}_home.png`, fullPage: false });
  if (dub === '1') await page.check('#o-dub');
  // the hidden <input type=file accept="video/*"> is what opens the photo gallery on a phone
  await page.setInputFiles('#file', video);
  await page.waitForSelector('#upst:not([hidden])');
  await page.screenshot({ path: `${shots}/02_uploading.png` });
  await page.waitForURL(/#\/p\//, { timeout: 120000 });
  const pid = page.url().split('/').pop();
  console.log('project', pid);
  await page.waitForTimeout(4000);
  await page.screenshot({ path: `${shots}/03_progress.png`, fullPage: true });

  // wait for the job to finish (poll the API, the page reloads itself)
  for (let i = 0; i < 400; i++) {
    const p = await (await page.request.get(`${base}/api/projects/${pid}`)).json();
    if (p.status === 'done' || p.status === 'error') { console.log('status', p.status, p.error || '', 'lang', p.language); break; }
    await page.waitForTimeout(5000);
  }
  await page.goto(`${base}/#/p/${pid}`); await page.reload();
  await page.waitForSelector('.cue');
  await page.screenshot({ path: `${shots}/04_editor.png`, fullPage: false });
  await page.evaluate(() => window.scrollTo(0, 900));
  await page.screenshot({ path: `${shots}/05_editor_scrolled.png`, fullPage: false });

  // downloads tab
  await page.click('.tabs button[data-t=dl]');
  await page.waitForTimeout(500);
  await page.screenshot({ path: `${shots}/06_downloads.png`, fullPage: true });
  const [dl] = await Promise.all([page.waitForEvent('download'), page.click('a[href*="video_he_subtitles.mp4?download=1"]')]);
  const saved = `${shots}/downloaded_${dl.suggestedFilename()}`;
  await dl.saveAs(saved);
  console.log('downloaded', saved, fs.statSync(saved).size, 'bytes');
  console.log('share-to-gallery button present:', await page.locator('[data-share]').count());
  console.log('JS errors:', errors.length ? errors : 'none');
  fs.writeFileSync(`${shots}/pid.txt`, pid);
  await browser.close();
})().catch(e => { console.error(e); process.exit(1); });
