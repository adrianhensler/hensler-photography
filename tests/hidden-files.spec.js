// Notes and hidden files in the site folders must never be served. The
// folders are bind-mounted, so each test puts a real file there first.
const { test, expect } = require('@playwright/test');
const fs = require('fs');
const path = require('path');

const SITE = 'https://adrian.hensler.photography:8080';
const FOLDER = path.join(__dirname, '..', 'sites', 'adrian');

for (const [kind, name] of [['Markdown notes', (id) => `${id}.md`], ['hidden files', (id) => `.${id}`]]) {
  test(`${kind} are not served`, async ({ request }, testInfo) => {
    const file = name(`serve-check-${testInfo.project.name}-${process.pid}`);
    fs.writeFileSync(path.join(FOLDER, file), 'must not be served');
    try {
      expect((await request.get(`${SITE}/${file}`)).status()).toBe(404);
    } finally {
      fs.unlinkSync(path.join(FOLDER, file));
    }
  });
}

test('pages and assets are still served', async ({ request }) => {
  for (const url of ['/', '/about', '/shop-preview/', '/shared/gallery.js', '/assets/adrian-hero.jpg']) {
    expect((await request.get(SITE + url)).status(), url).toBe(200);
  }
});
