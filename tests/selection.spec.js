/**
 * The photographer's selection: with enough featured photos it is the
 * opening view, large and one at a time; the grid is a click away.
 *
 * The gallery API is stubbed, so these run without photos in the database
 * and don't depend on which ones are featured.
 */
const { test, expect, request: apiRequest } = require('@playwright/test');

const BASE_URL = 'https://adrian.hensler.photography:8080';
const RATIOS = [1.5, 1, 0.67, 2.6];
const SVG = '<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="800"><rect width="100%" height="100%" fill="#456"/></svg>';

let devStackReachable = true;

function photo(id, featured) {
  const ratio = RATIOS[id % RATIOS.length];
  return {
    id,
    filename: `p${id}.jpg`,
    title: id === 2 ? '<img src=x onerror=alert(1)>' : `Photo ${id}`,
    caption: 'A caption long enough that phones shorten it until the visitor asks to see more.',
    alt_text: `Alt ${id}`,
    tags: 'one,two',
    category: id % 2 ? 'wildlife' : 'nature',
    featured,
    width: id === 3 ? 500 : 4000,
    height: Math.round((id === 3 ? 500 : 4000) / ratio),
    aspect_ratio: ratio,
    share_exif: false,
    image_url: `/assets/gallery/p${id}_full.webp`,
    thumbnail_url: `/assets/gallery/p${id}_thumbnail.webp`,
    medium_url: `/assets/gallery/p${id}_medium.webp`,
    large_url: `/assets/gallery/p${id}_large.webp`,
    page_path: `/photo/${id}`,
    ai_disclosure: { title: id === 1, caption: false },
  };
}

async function openGallery(page, featuredCount, path = '/', places = {}) {
  const images = Array.from({ length: 20 }, (_, i) => ({
    ...photo(i + 1, i < featuredCount),
    featured_position: places[i + 1] || 0,
  }));
  await page.route('**/api/gallery/published*', (route) => route.fulfill({ json: { images } }));
  await page.route('**/assets/gallery/**', (route) => route.fulfill({ contentType: 'image/svg+xml', body: SVG }));
  await page.route('**/api/track', (route) => route.fulfill({ json: {} }));
  await page.goto(`${BASE_URL}${path}`);
  await page.waitForSelector('.gallery-item');
}

test.beforeAll(async () => {
  const ctx = await apiRequest.newContext({ ignoreHTTPSErrors: true });
  try {
    devStackReachable = (await ctx.get(`${BASE_URL}/healthz`, { timeout: 5000 })).ok();
  } catch {
    devStackReachable = false;
  } finally {
    await ctx.dispose();
  }
});

test.beforeEach(() => {
  test.skip(!devStackReachable, `dev stack not reachable at ${BASE_URL}`);
});

test.describe('Selection', () => {
  test('below 12 featured photos every photo shows, as a grid', async ({ page }) => {
    await openGallery(page, 11);
    await expect(page.locator('.gallery-item')).toHaveCount(20);
    await expect(page.locator('.selection-item')).toHaveCount(0);
    await expect(page.getByRole('button', { name: 'selected' })).toHaveCount(0);
    await expect(page).toHaveURL(`${BASE_URL}/`);
    // No selection below the slideshow, so it starts on the first photo
    await expect(page.locator('#slideshow img').first()).toHaveAttribute('src', /p1_/);
  });

  test('at 12 featured photos visitors land on the selection', async ({ page }) => {
    await openGallery(page, 12);
    await expect(page.locator('.selection-item')).toHaveCount(12);
    await expect(page.locator('.gallery-item')).toHaveCount(12);
    await expect(page.locator('.category-link.active')).toHaveText('selected');
    await expect(page).toHaveURL(`${BASE_URL}/`);

    const title = page.locator('.selection-item figcaption a');
    await expect(title.first()).toHaveAttribute('href', '/photo/1');
    // Titles are text, never markup; AI-drafted ones say so
    await expect(title.nth(1)).toHaveText('<img src=x onerror=alert(1)>');
    await expect(page.locator('.selection-item .ai-note')).toHaveCount(1);
  });

  test('the photographer sets the order; photos without a place go last', async ({ page }) => {
    // 20 has a place but is not featured, so it must not appear
    await openGallery(page, 12, '/', { 5: 1, 9: 2, 1: 3, 20: 4 });
    const hrefs = await page.locator('.selection-item figcaption a')
      .evaluateAll((links) => links.map((a) => Number(a.getAttribute('href').split('/').pop())));
    expect(hrefs).toEqual([5, 9, 1, 2, 3, 4, 6, 7, 8, 10, 11, 12]);
    // The slideshow starts on the second photo: the first is right below it
    const slides = await page.locator('#slideshow img')
      .evaluateAll((imgs) => imgs.map((img) => Number(img.getAttribute('src').match(/p(\d+)_/)[1])));
    expect(slides).toEqual([9, 1, 2, 3, 4, 6, 7, 8, 10, 11, 12, 5]);

    // The grid keeps the upload order
    await page.getByRole('button', { name: 'all', exact: true }).click();
    await expect(page.locator('.gallery-item')).toHaveCount(20);
    await expect(page.locator('.gallery-item img').first()).toHaveAttribute('alt', 'Alt 1');
  });

  test('the way to all photos works, and Back returns to the selection', async ({ page }) => {
    await openGallery(page, 12);
    await page.getByRole('link', { name: 'see all 20 photos' }).click();
    await expect(page.locator('.gallery-item')).toHaveCount(20);
    await expect(page.locator('.category-link.active')).toHaveText('all');
    await expect(page).toHaveURL(`${BASE_URL}/?view=all`);

    await page.goBack();
    await expect(page.locator('.selection-item')).toHaveCount(12);
    await expect(page).toHaveURL(`${BASE_URL}/`);
  });

  test('links to the grid and to a category skip the selection', async ({ page }) => {
    await openGallery(page, 12, '/?view=all');
    await expect(page.locator('.gallery-item')).toHaveCount(20);
    await page.getByRole('button', { name: 'wildlife' }).click();
    await expect(page.locator('.gallery-item')).toHaveCount(10);
    await expect(page).toHaveURL(`${BASE_URL}/?category=wildlife`);
    await page.getByRole('button', { name: 'selected' }).click();
    await expect(page.locator('.selection-item')).toHaveCount(12);
    await expect(page).toHaveURL(`${BASE_URL}/`);
  });

  test('a shared link opens a photo outside the selection', async ({ page }) => {
    await openGallery(page, 12, '/?photo=20');
    await page.waitForSelector('.glightbox-container .gslide.current');
    const src = await page.locator('.gslide.current .gslide-image img').getAttribute('src');
    expect(src).toContain('p20_large.webp');
  });

  test('the lightbox leads to the photo page', async ({ page }) => {
    await openGallery(page, 12);
    await page.locator('.gallery-item').first().click();
    const link = page.locator('.gslide.current').getByRole('link', { name: 'Photo page and prints' });
    await expect(link).toBeVisible();
    await expect(link).toHaveAttribute('href', '/photo/1');
    await expect(page).toHaveURL(`${BASE_URL}/?photo=1`);
  });

  test('lightbox text is readable on phones, where the panel is black', async ({ browser, browserName }) => {
    test.skip(browserName === 'firefox', 'Firefox has no phone emulation in Playwright');
    const context = await browser.newContext({
      ignoreHTTPSErrors: true,
      viewport: { width: 390, height: 844 },
      isMobile: true,
      hasTouch: true,
      userAgent: 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148 Safari/604.1',
    });
    const page = await context.newPage();
    await openGallery(page, 12);
    await page.locator('.gallery-item').first().click();
    // Phones show the start of the caption until "See more"
    await page.locator('.gslide.current .desc-more').tap();
    const caption = page.locator('.gslide.current .photo-caption');
    await expect(caption).toBeVisible();
    const color = await caption.evaluate((el) => getComputedStyle(el).color);
    expect(Number(color.match(/\d+/)[0])).toBeGreaterThan(200);
    await expect(page.locator('.gslide.current').getByRole('link', { name: 'Photo page and prints' })).toBeVisible();
    await context.close();
  });

  for (const viewport of [{ width: 1280, height: 720 }, { width: 390, height: 844 }]) {
    test(`photos keep their shape and fit at ${viewport.width}px`, async ({ page }) => {
      await page.setViewportSize(viewport);
      await openGallery(page, 12);
      const boxes = await page.locator('.gallery-item').evaluateAll((items) =>
        items.map((el) => ({ width: el.offsetWidth, height: el.offsetHeight })));
      boxes.forEach((box, i) => {
        const ratio = RATIOS[(i + 1) % RATIOS.length];
        expect(Math.abs(box.height - box.width / ratio)).toBeLessThan(2);
        expect(box.height).toBeLessThanOrEqual(viewport.height * 0.78 + 2);
      });
      expect(boxes[2].width).toBeLessThanOrEqual(500);  // small files are never enlarged
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
      expect(overflow).toBeLessThanOrEqual(0);
    });
  }
});
