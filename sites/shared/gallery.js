/**
 * Shared Gallery Application
 * Used by both adrian.hensler.photography and liam.hensler.photography
 *
 * Visitor-first design: a full-bleed hero slideshow, one category row,
 * and the photos. All curation (featured flags, publishing) happens in
 * the management console. Once enough photos are featured, visitors land
 * on that selection, shown large and one at a time (ADR 0007); everything
 * else is a justified grid that preserves aspect ratios. The category row
 * is the only public control, synced to ?category= and ?view=all in the
 * URL. The photo open in the lightbox is mirrored to ?photo=<id>, so
 * every photo has a link a visitor can share (see sharePhoto()).
 *
 * DEPENDENCIES:
 * - GLightbox (self-hosted at /shared/vendor/glightbox/)
 * - window.GALLERY_CONFIG = { userId: 1, siteName: 'Adrian Hensler' },
 *   plus prints: true when the photographer takes print inquiries
 * - HTML elements: #slideshow, #gallery-grid; optional #category-nav
 */

(function(window) {
  'use strict';

  // ===== CONFIGURATION =====
  let config = window.GALLERY_CONFIG || { userId: 1, siteName: 'Site' };

  // A category earns a public pill only with enough images to feel like
  // a collection; everything below the threshold lives under "all"
  const MIN_CATEGORY_COUNT = 3;

  // Featured photos needed before they become the opening view. Below this
  // the page would look sparse, so visitors get every photo instead.
  const MIN_SELECTION_COUNT = 12;

  // Same wording as the photo page's note (api/routes/photo_page.py)
  const TITLE_AI_NOTE = 'Title drafted by AI, not yet reviewed.';

  // ===== STATE =====
  let galleryData = [];        // full published dataset, API order
  let renderedData = [];       // subset currently rendered in the grid
  let activeCategory = null;   // null = no category filter
  let showSelection = false;   // the featured selection, instead of the grid
  let galleryLightbox = null;
  let lightboxInitPromise = null;
  let lightboxOpenTime = null;
  let activePhotoId = null;    // photo open in the lightbox, mirrored to ?photo=

  // Slideshow state
  let slideshowData = [];
  let currentSlide = 0;
  let slideshowInterval;
  let slideshowPaused = false;
  const heroImpressions = new Set();

  // ===== SECURITY HELPERS =====

  /**
   * Escape HTML to prevent XSS attacks
   * @param {string} unsafe - Untrusted string that may contain HTML/script tags
   * @returns {string} - Safely escaped string for use in HTML context
   */
  function escapeHtml(unsafe) {
    if (typeof unsafe !== 'string') return '';
    return unsafe
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#039;");
  }

  // ===== LIGHTBOX DESCRIPTION =====

  /**
   * Build lightbox description HTML with caption, AI disclosure, EXIF, and tags
   * @param {Object} imageData - Image data with caption, exif, ai_disclosure
   * @returns {string} - HTML string for GLightbox data-description attribute
   */
  function buildLightboxDescription(imageData) {
    let description = '';

    if (imageData.caption) {
      description += `<p class="photo-caption" style="margin: 0 0 0.75rem 0; font-size: 0.95rem; line-height: 1.5;">${escapeHtml(imageData.caption)}</p>`;
      // Honest, quiet provenance (ADR 0004): shown until a person edits or
      // approves the caption in the management console.
      if (imageData.ai_disclosure && imageData.ai_disclosure.caption) {
        description += `<p style="margin: 0 0 0.75rem 0; font-size: 0.75rem; color: #767676; font-style: italic;">Description drafted by AI, not yet reviewed.</p>`;
      }
    }

    if (imageData.share_exif && imageData.exif) {
      const exif = imageData.exif;
      const exifParts = [];

      if (exif.camera_make || exif.camera_model) {
        const camera = [exif.camera_make, exif.camera_model].filter(Boolean).join(' ');
        if (camera) exifParts.push(escapeHtml(camera));
      }
      if (exif.lens) exifParts.push(escapeHtml(exif.lens));
      if (exif.focal_length) exifParts.push(escapeHtml(exif.focal_length));
      if (exif.aperture) exifParts.push(escapeHtml(exif.aperture));
      if (exif.shutter_speed) exifParts.push(escapeHtml(exif.shutter_speed));
      if (exif.iso) exifParts.push(`ISO ${escapeHtml(exif.iso)}`);

      if (exifParts.length > 0) {
        description += `<p class="photo-detail" style="margin: 0.5rem 0 0 0; font-size: 0.85rem; font-family: 'SF Mono', 'Monaco', 'Consolas', monospace; letter-spacing: 0.02em;">${exifParts.join(' · ')}</p>`;
      }

      if (exif.location) {
        description += `<p class="photo-detail" style="margin: 0.5rem 0 0 0; font-size: 0.85rem;">📍 ${escapeHtml(exif.location)}</p>`;
      }
    }

    // Category and tags as quiet metadata (display only, not controls)
    const metaParts = [];
    if (imageData.category) metaParts.push(escapeHtml(imageData.category));
    if (imageData.tags) {
      imageData.tags.split(',').slice(0, 5).forEach(tag => {
        tag = tag.trim();
        if (tag) metaParts.push(escapeHtml(tag));
      });
    }
    if (metaParts.length > 0) {
      description += `<p style="margin: 0.6rem 0 0 0; font-size: 0.78rem; color: #999; letter-spacing: 0.03em;">${metaParts.join(' · ')}</p>`;
    }

    const pageLabel = config.prints ? 'Photo page and prints' : 'Photo page';
    description += `<p style="margin: 0.9rem 0 0 0; font-size: 0.85rem;"><a href="${escapeHtml(photoPagePath(imageData))}" class="photo-page-link">${pageLabel}</a></p>`;

    return description;
  }

  // ===== GALLERY GRID =====

  function imageRatio(imageData) {
    return Number(imageData.aspect_ratio) ||
      (imageData.width && imageData.height ? imageData.width / imageData.height : 1.5);
  }

  /**
   * Create a gallery item <a> element sized for the justified grid
   * @param {Object} imageData - Image data object
   * @param {number} index - Index within the rendered dataset
   * @returns {HTMLElement} - <a> element ready to append to grid
   */
  function createGalleryItem(imageData, index) {
    const ratio = imageRatio(imageData);

    const link = document.createElement('a');
    link.href = imageData.large_url || `/assets/gallery/${imageData.filename}`;
    link.className = 'gallery-item glightbox';
    link.setAttribute('data-gallery', 'portfolio');
    link.dataset.index = index;
    // Full quality, only swapped in on full-screen toggle -- the slide
    // itself renders the lighter 1200px `large_url` (link.href above).
    link.dataset.originalSrc = imageData.image_url || imageData.large_url || link.href;

    // Justified rows: width share proportional to aspect ratio
    link.style.flexGrow = String(ratio * 100);
    link.style.flexBasis = `${Math.round(ratio * 240)}px`;
    link.style.aspectRatio = String(ratio);

    if (imageData.title) {
      link.setAttribute('data-title', imageData.title);
    }

    const description = buildLightboxDescription(imageData);
    if (description) {
      link.setAttribute('data-description', description);
    }

    const img = document.createElement('img');
    img.src = imageData.thumbnail_url || `/assets/gallery/${imageData.filename}`;
    if (imageData.thumbnail_url && imageData.medium_url) {
      img.srcset = `${imageData.thumbnail_url} 400w, ${imageData.medium_url} 800w`;
      img.sizes = '(max-width: 768px) 100vw, (max-width: 1200px) 50vw, 33vw';
    }
    img.alt = imageData.alt_text || imageData.title || `Photography by ${config.siteName}`;
    img.loading = 'lazy';
    img.setAttribute('decoding', 'async');

    img.onload = () => link.classList.add('has-image');

    link.appendChild(img);
    return link;
  }

  // The featured photos in the photographer's order. Photos without a place
  // follow the placed ones, newest upload first (the order they arrive in).
  function getFeatured() {
    const place = img => img.featured_position || Number.MAX_SAFE_INTEGER;
    return galleryData.filter(img => img.featured).sort((a, b) => place(a) - place(b));
  }

  // The featured photos, or none when there are too few to open with
  function getSelection() {
    const featured = getFeatured();
    return featured.length >= MIN_SELECTION_COUNT ? featured : [];
  }

  // One large photo with its title, for the selection. The size limits keep
  // it inside the window and never larger than the image file.
  function createSelectionItem(imageData, index) {
    const figure = document.createElement('figure');
    figure.className = 'selection-item';

    const link = createGalleryItem(imageData, index);
    const ratio = imageRatio(imageData);
    const maxWidth = Math.min(1200, imageData.width || 1200);
    link.style.width = `min(100%, ${maxWidth}px, calc(78vh * ${ratio}))`;

    const img = link.querySelector('img');
    if (imageData.medium_url && imageData.large_url) {
      img.srcset = `${imageData.medium_url} 800w, ${imageData.large_url} 1200w`;
      img.sizes = `min(100vw, ${maxWidth}px, calc(78vh * ${ratio}))`;
    }
    img.src = imageData.large_url || imageData.medium_url || img.src;
    figure.appendChild(link);

    if (imageData.title) {
      const caption = document.createElement('figcaption');
      const title = document.createElement('a');
      title.href = photoPagePath(imageData);
      title.textContent = imageData.title;
      caption.appendChild(title);
      // Honest, quiet provenance (ADR 0004)
      if (imageData.ai_disclosure && imageData.ai_disclosure.title) {
        const note = document.createElement('p');
        note.className = 'ai-note';
        note.textContent = TITLE_AI_NOTE;
        caption.appendChild(note);
      }
      figure.appendChild(caption);
    }
    return figure;
  }

  // Closes the selection: the way on to everything else
  function createAllPhotosLink() {
    const paragraph = document.createElement('p');
    paragraph.className = 'all-photos';
    const link = document.createElement('a');
    link.href = '?view=all';
    link.textContent = `see all ${galleryData.length} photos`;
    link.addEventListener('click', (e) => {
      if (e.metaKey || e.ctrlKey || e.shiftKey) return;  // let new tabs open
      e.preventDefault();
      trackCategoryChoice('all');
      filterByCategory(null);
      const gallery = document.querySelector('.gallery');
      if (gallery) gallery.scrollIntoView();
      const active = document.querySelector('.category-link.active');
      if (active) active.focus({ preventScroll: true });
    });
    paragraph.appendChild(link);
    return paragraph;
  }

  function renderGallery() {
    const grid = document.getElementById('gallery-grid');
    if (!grid) {
      console.warn('Gallery grid not found');
      return;
    }

    if (showSelection) {
      renderedData = getSelection();
    } else {
      renderedData = activeCategory
        ? galleryData.filter(img => img.category === activeCategory)
        : galleryData;
    }

    grid.innerHTML = '';
    grid.classList.toggle('is-selection', showSelection);
    const createItem = showSelection ? createSelectionItem : createGalleryItem;
    const fragment = document.createDocumentFragment();
    renderedData.forEach((imageData, index) => {
      fragment.appendChild(createItem(imageData, index));
    });
    if (showSelection) fragment.appendChild(createAllPhotosLink());
    grid.appendChild(fragment);

    revealItems();
    reinitLightbox();
    addImpressionTracking();
  }

  function revealItems() {
    const prefersReducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    const items = document.querySelectorAll('.gallery-item');

    if (prefersReducedMotion) {
      items.forEach(el => el.classList.add('is-visible'));
      return;
    }

    const io = new IntersectionObserver((entries) => {
      entries.forEach(e => {
        if (e.isIntersecting) {
          e.target.classList.add('is-visible');
          io.unobserve(e.target);
        }
      });
    }, { rootMargin: '120px' });

    items.forEach(el => io.observe(el));
  }

  // ===== LIGHTBOX =====

  function reinitLightbox() {
    if (galleryLightbox) {
      galleryLightbox.destroy();
      galleryLightbox = null;
    }
    fullscreenUpgradedIndices.clear();
    lightboxInitPromise = null;
    ensureLightboxReady().catch((error) => {
      console.error('Failed to initialize lightbox:', error);
    });
  }

  // Injects a fullscreen-toggle button into the GLightbox chrome. Called via
  // GLightbox's onOpen callback, which fires once per lightbox open (not per
  // slide), so we guard against duplicate injection on top of that.
  function addFullscreenToggle() {
    const container = document.querySelector('.glightbox-container');
    if (!container || container.querySelector('.gfullscreen-toggle')) return;

    const closeBtn = container.querySelector('.gclose');
    const btn = document.createElement('button');
    btn.className = 'gbtn gfullscreen-toggle';
    btn.type = 'button';
    btn.setAttribute('aria-label', 'Toggle fullscreen view');
    btn.innerHTML =
      '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">' +
      '<path d="M8 3H5a2 2 0 0 0-2 2v3M16 3h3a2 2 0 0 1 2 2v3M21 16v3a2 2 0 0 1-2 2h-3M3 16v3a2 2 0 0 0 2 2h3"/>' +
      '</svg>';

    btn.addEventListener('click', (e) => {
      e.stopPropagation();
      toggleLightboxFullscreen();
    });

    if (closeBtn && closeBtn.parentNode) {
      closeBtn.parentNode.insertBefore(btn, closeBtn);
    } else {
      container.appendChild(btn);
    }
  }

  // Slide indices currently showing the full-quality image, so leaving
  // fullscreen can revert every upgraded slide, not just whichever one
  // happens to be current at that moment (a visitor can enter fullscreen on
  // slide A, arrow to slide B, then exit -- both must revert).
  let fullscreenUpgradedIndices = new Set();

  function toggleLightboxFullscreen() {
    const container = document.querySelector('.glightbox-container');
    if (!container) return;
    if (container.classList.contains('is-fullscreen')) {
      container.classList.remove('is-fullscreen');
      revertAllUpgradedImages();
    } else {
      enterFullscreen(container);
    }
  }

  function exitLightboxFullscreen() {
    const container = document.querySelector('.glightbox-container');
    if (container) container.classList.remove('is-fullscreen');
    revertAllUpgradedImages();
  }

  // `img.src` always reads back as an absolute URL; API-supplied paths are
  // root-relative. Resolve both sides before comparing, otherwise every
  // check looks like a mismatch and reassigning `src` on an already-correct
  // image triggers a fresh load -> re-triggers the next check -> infinite
  // reload loop (this shipped broken and had to be hotfixed).
  function resolveUrl(url) {
    return new URL(url, document.baseURI).href;
  }

  // Entering fullscreen resizes the slide to fill the viewport instantly
  // (CSS, no transition) -- if the full-quality image isn't loaded yet,
  // that resize renders the still-loaded `large_url` stretched to full
  // size (soft/blurry) for however long the download takes, then pops to
  // the sharp image once it arrives: two visible steps that read as
  // "loading twice". Preloading off-screen first means the resize and the
  // sharp image appear in the same frame.
  function enterFullscreen(container) {
    if (!galleryLightbox) {
      container.classList.add('is-fullscreen');
      return;
    }
    const index = galleryLightbox.index;
    const activeEl = galleryLightbox.elements[index];
    const node = activeEl && activeEl.node;
    const originalSrc = node && node.dataset.originalSrc;
    const img = document.querySelector('.gslide.current .gslide-image img');
    const toggleBtn = container.querySelector('.gfullscreen-toggle');

    if (!img || !originalSrc || img.src === resolveUrl(originalSrc)) {
      container.classList.add('is-fullscreen');
      return;
    }

    if (toggleBtn) toggleBtn.classList.add('is-loading');
    const preload = new Image();
    preload.onload = () => {
      img.src = originalSrc;
      fullscreenUpgradedIndices.add(index);
      container.classList.add('is-fullscreen');
      if (toggleBtn) toggleBtn.classList.remove('is-loading');
    };
    preload.onerror = () => {
      // Full-quality fetch failed -- still enter fullscreen at whatever
      // quality is already loaded rather than leaving the toggle inert.
      container.classList.add('is-fullscreen');
      if (toggleBtn) toggleBtn.classList.remove('is-loading');
    };
    preload.src = originalSrc;
  }

  // Swaps the active slide's <img> to the full-quality original when
  // navigating next/prev while already fullscreen -- the viewport-filling
  // layout is already in place, so there's no resize to desync from, just
  // the image content updating once it's ready.
  function applyFullQualityImage() {
    if (!galleryLightbox) return;
    const index = galleryLightbox.index;
    const activeEl = galleryLightbox.elements[index];
    const node = activeEl && activeEl.node;
    const originalSrc = node && node.dataset.originalSrc;
    const img = document.querySelector('.gslide.current .gslide-image img');
    if (img && originalSrc && img.src !== resolveUrl(originalSrc)) {
      img.src = originalSrc;
      fullscreenUpgradedIndices.add(index);
    }
  }

  function revertAllUpgradedImages() {
    if (!galleryLightbox) return;
    const slides = document.querySelectorAll('.gslide');
    fullscreenUpgradedIndices.forEach((index) => {
      const activeEl = galleryLightbox.elements[index];
      const node = activeEl && activeEl.node;
      const largeSrc = node && node.getAttribute('href');
      const img = slides[index] && slides[index].querySelector('.gslide-image img');
      if (img && largeSrc && img.src !== resolveUrl(largeSrc)) {
        img.src = largeSrc;
      }
    });
    fullscreenUpgradedIndices.clear();
  }

  function ensureLightboxReady() {
    if (galleryLightbox) {
      return Promise.resolve(galleryLightbox);
    }

    if (!lightboxInitPromise) {
      lightboxInitPromise = new Promise((resolve, reject) => {
        setTimeout(() => {
          if (!window.GLightbox) {
            reject(new Error('GLightbox not available'));
            return;
          }

          const instance = window.GLightbox({
            selector: '.glightbox',
            touchNavigation: true,
            loop: true,
            autoplayVideos: false,
            zoomable: false,
            draggable: true,
            closeButton: true,
            closeOnOutsideClick: true,
            onOpen: () => {
              addFullscreenToggle();
              addShareButton();
              syncPhotoURL();
            },
            onClose: () => {
              exitLightboxFullscreen();
              // Close is animated, so a lightbox destroyed by a re-render
              // reports closing after its replacement exists; only the
              // current one may touch the URL
              if (galleryLightbox !== instance) return;
              activePhotoId = null;
              updateURL({ mode: 'replace' });
            },
            afterSlideChange: () => {
              if (document.querySelector('.glightbox-container.is-fullscreen')) {
                applyFullQualityImage();
              }
              syncPhotoURL();
            }
          });
          galleryLightbox = instance;
          resolve(galleryLightbox);
        }, 100);
      }).finally(() => {
        lightboxInitPromise = null;
      });
    }

    return lightboxInitPromise;
  }

  function openLightboxForImage(imageData, trackMetadata = null) {
    // The lightbox holds the currently rendered items; if the image is
    // filtered out, clear the filter first so it can be shown
    let position = renderedData.indexOf(imageData);
    if (position === -1) {
      filterByCategory(null, { historyMode: 'replace' });
      position = renderedData.indexOf(imageData);
    }
    if (position === -1) return;

    const imageId = imageData.id;
    ensureLightboxReady()
      .then(() => {
        lightboxOpenTime = Date.now();
        trackEvent('lightbox_open', imageId, trackMetadata);
        galleryLightbox.openAt(position);
      })
      .catch((error) => {
        console.error('Lightbox init failed:', error);
      });
  }

  // ===== SHARING =====

  // While the lightbox is open the address bar names the photo, so it can
  // be copied straight from there. replaceState, not pushState: opening a
  // photo doesn't add a history entry, so Back still leaves the page.
  function syncPhotoURL() {
    const imageData = galleryLightbox ? renderedData[galleryLightbox.index] : null;
    activePhotoId = imageData ? imageData.id : null;
    updateURL({ mode: 'replace' });
  }

  // The photo's own page: its approved address, else its id. Both keep
  // working if the address changes later.
  function photoPagePath(imageData) {
    return imageData.page_path || `/photo/${imageData.id}`;
  }

  // Shared links go to the photo's own page, which link previews can read
  // (the gallery page can't show a per-photo preview)
  function photoShareURL(imageData) {
    return `${window.location.origin}${photoPagePath(imageData)}`;
  }

  // Same chrome as the fullscreen toggle; injected once per lightbox open
  function addShareButton() {
    const container = document.querySelector('.glightbox-container');
    if (!container || container.querySelector('.gshare')) return;

    const btn = document.createElement('button');
    btn.className = 'gbtn gshare';
    btn.type = 'button';
    btn.innerHTML =
      '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
      '<path d="M4 12v7a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-7"/><path d="M16 6l-4-4-4 4"/><path d="M12 2v13"/>' +
      '</svg><span class="gshare-label" aria-live="polite">Share</span>';

    btn.addEventListener('click', (e) => {
      e.stopPropagation();
      sharePhoto(btn);
    });
    container.appendChild(btn);
  }

  // Phones get their own share sheet; everywhere else the link is copied.
  // If copying is refused, the link is shown for the visitor to copy.
  async function sharePhoto(btn) {
    const imageData = galleryLightbox ? renderedData[galleryLightbox.index] : null;
    if (!imageData) return;
    const url = photoShareURL(imageData);

    if (navigator.share && window.matchMedia('(pointer: coarse)').matches) {
      try {
        await navigator.share({ title: imageData.title || config.siteName, url });
        trackEvent('share_click', imageData.id, { method: 'native' });
        return;
      } catch (error) {
        if (error.name === 'AbortError') return;  // visitor closed the sheet
      }
    }

    try {
      await navigator.clipboard.writeText(url);
      trackEvent('share_click', imageData.id, { method: 'copy' });
      showShareFeedback(btn, 'Link copied');
    } catch (error) {
      showManualShareLink(btn, url);
    }
  }

  // Selected, read-only copy of the photo page link under the Share button.
  // The address bar can't stand in: it holds the gallery link, whose
  // previews don't show the photo.
  function showManualShareLink(btn, url) {
    const container = btn.parentNode;
    let field = container.querySelector('.gshare-link');
    if (!field) {
      field = document.createElement('input');
      field.className = 'gshare-link';
      field.type = 'text';
      field.readOnly = true;
      field.setAttribute('aria-label', 'Link to this photo');
      field.addEventListener('click', (e) => e.stopPropagation());
      container.appendChild(field);
    }
    field.value = url;
    field.focus();
    field.select();
    showShareFeedback(btn, 'Copy this link');
  }

  function showShareFeedback(btn, message) {
    const label = btn.querySelector('.gshare-label');
    if (!label) return;
    label.textContent = message;
    clearTimeout(btn.feedbackTimer);
    btn.feedbackTimer = setTimeout(() => { label.textContent = 'Share'; }, 2500);
  }

  // A shared link opens straight to its photo. Unknown or unpublished ids
  // are dropped from the URL and the visitor just sees the gallery.
  function openPhotoFromURL(requested = new URLSearchParams(window.location.search).get('photo')) {
    if (requested === null) return;
    const id = Number(requested);
    const imageData = Number.isInteger(id) ? galleryData.find(img => img.id === id) : null;
    if (!imageData) {
      updateURL({ mode: 'replace' });
      return;
    }
    openLightboxForImage(imageData, { surface: 'shared_link' });
  }

  // ===== SLIDESHOW =====

  function initSlideshow() {
    const container = document.getElementById('slideshow');
    if (!container) {
      console.warn('Slideshow container not found');
      return;
    }

    // The hero is curated: featured images when there are enough of them
    // to carry it, otherwise the full published set
    const featured = getFeatured();
    slideshowData = featured.length >= MIN_CATEGORY_COUNT ? featured : galleryData;

    // The selection opens with the first photo right below, so the slideshow
    // starts on the second and shows the first one last
    if (getSelection().length > 0) {
      slideshowData = [...featured.slice(1), featured[0]];
    }

    if (slideshowData.length === 0) {
      console.warn('No images available for slideshow');
      return;
    }

    // Deterministic first slide for a predictable, preloadable LCP
    currentSlide = 0;

    slideshowData.forEach((imageData, index) => {
      const slide = document.createElement('div');
      slide.className = 'slideshow-slide';
      if (index === 0) slide.classList.add('active');

      const img = document.createElement('img');
      img.src = imageData.large_url || imageData.medium_url || `/assets/gallery/${imageData.filename}`;
      if (imageData.medium_url && imageData.large_url) {
        img.srcset = `${imageData.medium_url} 800w, ${imageData.large_url} 1200w`;
        img.sizes = '100vw';
      }
      img.alt = imageData.alt_text || imageData.title || `Photography by ${config.siteName}`;
      img.loading = index === 0 ? 'eager' : 'lazy';
      if (index === 0) img.setAttribute('fetchpriority', 'high');

      slide.appendChild(img);
      slide.style.cursor = 'pointer';
      slide.addEventListener('click', () => {
        trackEvent('gallery_click', imageData.id, { surface: 'hero_slideshow' });
        openLightboxForImage(imageData);
      });
      container.appendChild(slide);
    });

    recordHeroImpression(0);
    startSlideshow();

    container.addEventListener('mouseenter', () => {
      slideshowPaused = true;
      clearInterval(slideshowInterval);
    });

    container.addEventListener('mouseleave', () => {
      slideshowPaused = false;
      startSlideshow();
    });

    const prevButton = document.querySelector('.slideshow-prev');
    const nextButton = document.querySelector('.slideshow-next');
    if (prevButton) prevButton.addEventListener('click', () => changeSlide(-1));
    if (nextButton) nextButton.addEventListener('click', () => changeSlide(1));
  }

  function startSlideshow() {
    if (slideshowPaused) return;
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    // Guard against stacking multiple intervals
    clearInterval(slideshowInterval);
    slideshowInterval = setInterval(() => changeSlide(1), 5000);
  }

  function changeSlide(direction) {
    const slides = document.querySelectorAll('.slideshow-slide');
    if (slides.length === 0) return;

    slides[currentSlide].classList.remove('active');
    currentSlide = (currentSlide + direction + slides.length) % slides.length;
    slides[currentSlide].classList.add('active');

    recordHeroImpression(currentSlide);

    if (slideshowInterval) {
      clearInterval(slideshowInterval);
      startSlideshow();
    }
  }

  function recordHeroImpression(index) {
    const imageId = slideshowData[index]?.id;
    if (imageId && !heroImpressions.has(imageId)) {
      heroImpressions.add(imageId);
      trackEvent('image_impression', imageId, { surface: 'hero_slideshow' });
    }
  }

  // ===== CATEGORY FILTERING =====

  function getPublicCategories() {
    const counts = {};
    galleryData.forEach(img => {
      if (img.category) {
        counts[img.category] = (counts[img.category] || 0) + 1;
      }
    });
    return Object.entries(counts)
      .filter(([, count]) => count >= MIN_CATEGORY_COUNT)
      .sort((a, b) => b[1] - a[1])
      .map(([category]) => category);
  }

  // site is the current page's own hostname, not document.referrer (which
  // is the page the visitor arrived FROM and would be wrong for anyone
  // reaching the gallery from an external site)
  function trackCategoryChoice(category) {
    trackEvent('category_filter', null, { category, site: window.location.hostname });
  }

  function renderCategoryNav() {
    const nav = document.getElementById('category-nav');
    if (!nav) return;

    const hasSelection = getSelection().length > 0;
    const publicCategories = getPublicCategories();
    // A single category (or none) doesn't warrant navigation
    const categories = publicCategories.length < 2 ? [] : publicCategories;

    if (!hasSelection && categories.length === 0) {
      nav.hidden = true;
      return;
    }

    nav.innerHTML = '';
    const makeButton = (label, isActive, onSelect) => {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'category-link';
      button.textContent = label;
      button.classList.toggle('active', isActive);
      button.setAttribute('aria-pressed', String(isActive));
      button.addEventListener('click', () => {
        trackCategoryChoice(label);
        onSelect();
      });
      return button;
    };

    if (hasSelection) {
      nav.appendChild(makeButton('selected', showSelection, openSelection));
    }
    nav.appendChild(makeButton('all', !showSelection && !activeCategory, () => filterByCategory(null)));
    categories.forEach(category => {
      nav.appendChild(makeButton(category, activeCategory === category, () => filterByCategory(category)));
    });
    nav.hidden = false;
  }

  // Shows the grid: one category, or every photo when category is null
  function filterByCategory(category, options = {}) {
    const { historyMode = 'push' } = options;
    activeCategory = category || null;
    showSelection = false;

    renderGallery();
    renderCategoryNav();
    updateURL({ mode: historyMode });
  }

  function openSelection() {
    activeCategory = null;
    showSelection = true;

    renderGallery();
    renderCategoryNav();
    updateURL();
  }

  function buildFilterURL() {
    const params = new URLSearchParams();
    if (activeCategory) {
      params.set('category', activeCategory);
    } else if (!showSelection && getSelection().length > 0) {
      params.set('view', 'all');  // the bare address opens the selection
    }
    if (activePhotoId) {
      params.set('photo', activePhotoId);
    }
    const queryString = params.toString();
    const basePath = window.location.pathname;
    const hash = window.location.hash || '';
    return queryString ? `${basePath}?${queryString}${hash}` : `${basePath}${hash}`;
  }

  function updateURL({ mode = 'push' } = {}) {
    const newURL = buildFilterURL();
    const currentURL = `${window.location.pathname}${window.location.search}${window.location.hash}`;
    if (newURL === currentURL) return;

    if (mode === 'replace') {
      window.history.replaceState({}, '', newURL);
    } else {
      window.history.pushState({}, '', newURL);
    }
  }

  function loadFiltersFromURL() {
    const params = new URLSearchParams(window.location.search);
    activeCategory = null;

    // Validate against the public category list (XSS protection, and
    // sub-threshold categories fold into "all" rather than landing the
    // visitor on an orphan view with no matching nav item)
    if (params.has('category')) {
      const requested = params.get('category');
      if (getPublicCategories().includes(requested)) {
        activeCategory = requested;
      } else {
        console.warn('Invalid or non-public category from URL:', requested);
      }
    }

    // Any explicit request for the grid wins; the selection is the default
    const wantsGrid = params.has('category') || params.get('view') === 'all';
    showSelection = !wantsGrid && getSelection().length > 0;

    renderGallery();
    renderCategoryNav();
  }

  // ===== ANALYTICS TRACKING =====

  // Session ID management (ephemeral, no PII)
  function getSessionId() {
    let sessionId = sessionStorage.getItem('analytics_session');
    if (!sessionId) {
      sessionId = `session_${Date.now()}_${Math.random().toString(36).substr(2, 9)}`;
      sessionStorage.setItem('analytics_session', sessionId);
    }
    return sessionId;
  }

  // Track events to analytics endpoint
  async function trackEvent(eventType, imageId = null, metadata = null) {
    try {
      // Check if user is authenticated by calling /api/users/me
      // session_token is httpOnly, so it can't be read from document.cookie;
      // the browser sends it automatically with credentials: 'include'
      let isPhotographer = false;

      try {
        const userResponse = await fetch('/api/users/me', {
          credentials: 'include'
        });

        if (userResponse.ok) {
          const user = await userResponse.json();
          if (!user.track_own_activity) {
            // Photographer opted out — don't track at all
            return;
          }
          isPhotographer = true;
        }
        // 401 → not authenticated → track as visitor
      } catch (e) {
        // Network error — fail gracefully and track as visitor
      }

      const payload = {
        event_type: eventType,
        session_id: getSessionId(),
        is_photographer: isPhotographer
      };

      if (imageId !== null) {
        payload.image_id = imageId;
      }

      if (document.referrer) {
        payload.referrer = document.referrer;
      }

      if (metadata) {
        payload.metadata = JSON.stringify(metadata);
      }

      await fetch('/api/track', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });
    } catch (error) {
      // Silently fail — never disrupt the visitor experience
    }
  }

  function trackPageView() {
    trackEvent('page_view');
  }

  // Delegated click + lightbox-open tracking for grid items (survives rerenders)
  function addGalleryTracking() {
    document.addEventListener('click', (e) => {
      const item = e.target.closest('.gallery-item');
      if (item) {
        const imageData = renderedData[Number(item.dataset.index)];
        if (imageData) {
          trackEvent('gallery_click', imageData.id);
          setTimeout(() => {
            trackEvent('lightbox_open', imageData.id);
            lightboxOpenTime = Date.now();
          }, 100);
        }
        return;
      }

      // Lightbox close → duration
      if (e.target.classList.contains('gclose') || e.target.classList.contains('goverlay')) {
        if (lightboxOpenTime) {
          const duration = Math.round((Date.now() - lightboxOpenTime) / 1000);
          trackEvent('lightbox_close', null, { duration });
          lightboxOpenTime = null;
        }
      }
    });
  }

  // Track image impressions (50% visible in viewport)
  const impressedImages = new Set();
  function addImpressionTracking() {
    const observer = new IntersectionObserver((entries) => {
      entries.forEach(entry => {
        if (entry.isIntersecting && entry.intersectionRatio >= 0.5) {
          const imageData = renderedData[Number(entry.target.dataset.index)];
          if (imageData && !impressedImages.has(imageData.id)) {
            impressedImages.add(imageData.id);
            trackEvent('image_impression', imageData.id);
          }
        }
      });
    }, { threshold: 0.5 });

    document.querySelectorAll('.gallery-item').forEach(item => observer.observe(item));
  }

  // Track scroll depth milestones
  function addScrollDepthTracking() {
    const milestones = [25, 50, 75, 100];
    const reached = new Set();

    function checkScrollDepth() {
      const scrollTop = window.pageYOffset || document.documentElement.scrollTop;
      const docHeight = document.documentElement.scrollHeight - document.documentElement.clientHeight;
      if (docHeight <= 0) return;
      const scrollPercent = (scrollTop / docHeight) * 100;

      milestones.forEach(milestone => {
        if (scrollPercent >= milestone && !reached.has(milestone)) {
          reached.add(milestone);
          trackEvent('scroll_depth', null, { depth: milestone });
        }
      });
    }

    let scrollTimeout;
    window.addEventListener('scroll', () => {
      if (scrollTimeout) clearTimeout(scrollTimeout);
      scrollTimeout = setTimeout(checkScrollDepth, 200);
    });
  }

  // ===== LOAD GALLERY DATA FROM API =====

  async function loadGalleryData() {
    try {
      const response = await fetch(`/api/gallery/published?user_id=${config.userId}`);
      if (!response.ok) {
        throw new Error(`Failed to load gallery: ${response.status}`);
      }

      const data = await response.json();
      galleryData = data.images || [];
      window.galleryData = galleryData;
      return true;
    } catch (error) {
      console.error('Error loading gallery data:', error);
      galleryData = [];
      window.galleryData = [];
      return false;
    }
  }

  // Hides the (otherwise permanently-shimmering) slideshow skeleton and its
  // nav, without touching .hero-title -- the page's only <h1> lives there,
  // so the portfolio keeps its identity and heading hierarchy even with no
  // images to show. Shows a brand-consistent message in the grid instead of
  // leaving the page looking broken/loading forever.
  //
  // `failed` distinguishes a genuinely empty gallery (friendly, expected)
  // from an API/network failure (retryable, don't claim "no photos yet"
  // when the truth is "couldn't reach the server").
  function renderEmptyState({ failed } = {}) {
    console.warn(failed ? 'Failed to load gallery data' : 'No published images found');

    const slideshow = document.getElementById('slideshow');
    if (slideshow) slideshow.hidden = true;
    document.querySelectorAll('.slideshow-nav').forEach(btn => { btn.hidden = true; });

    const grid = document.getElementById('gallery-grid');
    if (grid) {
      grid.innerHTML = failed
        ? `
          <div class="empty-gallery">
            <p>Having trouble loading the gallery right now.</p>
            <p class="empty-gallery-secondary">Please refresh, or check back shortly.</p>
          </div>
        `
        : `
          <div class="empty-gallery">
            <p>New work is on its way. Check back soon.</p>
          </div>
        `;
    }
  }

  // ===== MAIN INITIALIZATION =====

  async function init() {
    const loaded = await loadGalleryData();

    if (!loaded || galleryData.length === 0) {
      renderEmptyState({ failed: !loaded });
      return;
    }

    initSlideshow();
    loadFiltersFromURL();   // renders grid + category nav from URL state
    openPhotoFromURL();

    // Back/Forward restores both the filter and any open photo. The photo
    // is read first: re-rendering closes the lightbox, which rewrites the URL.
    window.addEventListener('popstate', () => {
      const requestedPhoto = new URLSearchParams(window.location.search).get('photo');
      activePhotoId = null;
      loadFiltersFromURL();
      openPhotoFromURL(requestedPhoto);
    });

    trackPageView();
    addGalleryTracking();
    addScrollDepthTracking();
    addFullscreenEscapeHandling();
  }

  // Captured ahead of GLightbox's own Escape handler so the first Esc
  // press exits fullscreen view instead of closing the lightbox; a second
  // press then falls through to GLightbox's normal close behavior.
  function addFullscreenEscapeHandling() {
    document.addEventListener('keydown', (e) => {
      if (e.key !== 'Escape') return;
      const container = document.querySelector('.glightbox-container.is-fullscreen');
      if (!container) return;
      exitLightboxFullscreen();
      e.stopPropagation();
      e.stopImmediatePropagation();
    }, true);
  }

  // ===== PUBLIC API =====

  window.GalleryApp = {
    init: init,
    Slideshow: {
      next: () => changeSlide(1),
      prev: () => changeSlide(-1),
      changeSlide: changeSlide
    },
    GalleryFilter: {
      filterByCategory: filterByCategory,
      clearFilters: () => filterByCategory(null),
      loadFiltersFromURL: loadFiltersFromURL
    }
  };

  // Backward compatibility
  window.GalleryFilter = window.GalleryApp.GalleryFilter;
})(window);
