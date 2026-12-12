import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const pageScript = readFileSync(
    new URL("../../static/js/pages/about-page.js", import.meta.url),
    "utf8"
);
const pageTemplate = readFileSync(
    new URL("../../templates/about.html", import.meta.url),
    "utf8"
);
const pageStyles = readFileSync(
    new URL("../../static/css/pages/about.css", import.meta.url),
    "utf8"
);
const aboutStyles = readFileSync(
    new URL("../../static/css/pages/about.css", import.meta.url),
    "utf8"
);

test("About topics use the responsive desktop detail panel and mobile sheet", () => {
    assert.match(pageTemplate, /data-about-detail-panel/);
    assert.match(pageTemplate, /data-about-sheet-backdrop/);
    assert.match(pageTemplate, /aria-modal="true"/);
    assert.match(pageScript, /isMobileLayout\(\)\) openSheet\(key, trigger\)/);
    assert.match(pageScript, /renderDesktopDetail\(key\)/);
    assert.match(pageScript, /event\.key === "Escape"/);
    assert.match(pageScript, /focusable\[0\]/);
    assert.match(pageScript, /focusable\[focusable\.length - 1\]/);
});

test("About layout includes compact breakpoints for small mobile screens", () => {
    for (const width of [360, 600, 900, 1120]) {
        assert.match(pageStyles, new RegExp(`max-width:\\s*${width}px`));
    }
    assert.match(pageStyles, /safe-area-inset-bottom/);
    assert.match(pageStyles, /prefers-reduced-motion:\s*reduce/);
    assert.match(pageStyles, /grid-template-columns:\s*minmax\(0,\s*1fr\)/);
});

test("event images are the only About images wired to the lightbox", () => {
    assert.match(pageTemplate, /data-about-lightbox/);
    assert.match(pageTemplate, /data-image-src=/);
    assert.match(pageScript, /closest\("\[data-about-gallery\]"\)/);
    assert.match(pageScript, /touchstart/);
    assert.match(pageScript, /ArrowRight/);
    assert.match(pageScript, /ArrowLeft/);
    assert.match(pageTemplate, /mainmodlogo\.jpg/);
    assert.doesNotMatch(pageTemplate, /st_theresa\.jpeg/);
});

test("About hero keeps the full emblem and uses the shared approved-photo slideshow", () => {
    const hero = pageTemplate.split('<section class="about-hero"', 2)[1].split("</section>", 1)[0];
    assert.match(hero, /about-hero__identity-mark/);
    assert.match(aboutStyles, /\.about-hero__identity-mark img\s*\{[\s\S]*?object-fit:\s*contain/);
    assert.match(hero, /components\/public\/photo_slideshow\.html/);
    assert.match(hero, /photographs=about_gallery_images/);
    assert.doesNotMatch(hero, /about-hero__emblem/);
});
