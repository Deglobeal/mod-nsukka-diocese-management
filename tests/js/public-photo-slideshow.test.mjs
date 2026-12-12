import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const slideshowScript = readFileSync(
    new URL("../../static/js/pages/public-photo-slideshow.js", import.meta.url),
    "utf8"
);
const slideshowStyles = readFileSync(
    new URL("../../static/css/components/public-photo-slideshow.css", import.meta.url),
    "utf8"
);
const homeTemplate = readFileSync(
    new URL("../../templates/home.html", import.meta.url),
    "utf8"
);
const aboutTemplate = readFileSync(
    new URL("../../templates/about.html", import.meta.url),
    "utf8"
);

test("both public heroes use the same approved event-photo slideshow component", () => {
    assert.match(homeTemplate, /photographs=homepage_hero_photographs/);
    assert.match(aboutTemplate, /photographs=about_gallery_images/);
    assert.match(homeTemplate, /components\/public\/photo_slideshow\.html/);
    assert.match(aboutTemplate, /components\/public\/photo_slideshow\.html/);
    assert.doesNotMatch(homeTemplate, /st_theresa\.jpeg/);
});

test("slideshow fades between fixed, cover-cropped photos and preloads the next", () => {
    assert.match(slideshowStyles, /transition:\s*opacity\s+700ms/);
    assert.match(slideshowStyles, /object-fit:\s*cover/);
    assert.match(slideshowStyles, /height:\s*100%/);
    assert.match(slideshowScript, /const rotationDelay = 8000/);
    assert.match(slideshowScript, /function preloadNext\(\)/);
    assert.match(slideshowScript, /new Image\(\)/);
    assert.match(slideshowScript, /await waitForImage\(nextIndex\)/);
});

test("slideshow exposes touch and keyboard controls and stops autoplay for reduced motion", () => {
    assert.match(slideshowScript, /data-photo-previous/);
    assert.match(slideshowScript, /data-photo-next/);
    assert.match(slideshowScript, /data-photo-toggle/);
    assert.match(slideshowScript, /data-photo-counter/);
    assert.match(slideshowScript, /!reducedMotion\.matches/);
    assert.match(slideshowStyles, /prefers-reduced-motion:\s*reduce/);
    assert.match(slideshowStyles, /min-width:\s*44px/);
});

test("homepage hero uses viewport-aware desktop sizing and mobile stacking", () => {
    const heroCss = readFileSync(
        new URL("../../static/css/components/public-home-hero.css", import.meta.url),
        "utf8"
    );
    assert.match(heroCss, /calc\(100svh\s*-\s*84px\)/);
    assert.match(heroCss, /max-height:\s*700px/);
    assert.match(heroCss, /@media\s*\(max-width:\s*900px\)[\s\S]*?grid-template-columns:\s*minmax\(0,\s*1fr\)/);
});
