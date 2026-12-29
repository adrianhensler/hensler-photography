// Notes and hidden files sit in the site folders but must never be served.
const { test, expect } = require('@playwright/test');

const SITE = 'https://adrian.hensler.photography:8080';

for (const path of [
  '/README.md', '/DESIGN_NOTES.md', '/FUTURE_ENHANCEMENTS.md',
  '/assets/README.txt', '/.env', '/.claude/settings.local.json',
]) {
  test(`${path} is not served`, async ({ request }) => {
    expect((await request.get(SITE + path)).status()).toBe(404);
  });
}

test('pages and assets are still served', async ({ request }) => {
  for (const path of ['/', '/about', '/shop-preview/', '/shared/gallery.js', '/assets/adrian-hero.jpg']) {
    expect((await request.get(SITE + path)).status(), path).toBe(200);
  }
});
