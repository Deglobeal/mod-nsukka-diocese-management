import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const navigationScript = readFileSync(
    new URL("../../static/js/pages/public-navigation.js", import.meta.url),
    "utf8"
);
const navigationTemplate = readFileSync(
    new URL("../../templates/components/public/site_header.html", import.meta.url),
    "utf8"
);
const navigationStyles = readFileSync(
    new URL("../../static/css/pages/public-pages.css", import.meta.url),
    "utf8"
);
const registrationHeader = readFileSync(
    new URL("../../templates/registration/partials/registration_header.html", import.meta.url),
    "utf8"
);
const homeTemplate = readFileSync(
    new URL("../../templates/home.html", import.meta.url),
    "utf8"
);
const registrationTemplate = readFileSync(
    new URL("../../templates/registration/registration.html", import.meta.url),
    "utf8"
);

test("public mobile navigation is keyboard operable and reports its state", () => {
    assert.match(navigationTemplate, /aria-expanded="false"/);
    assert.match(navigationTemplate, /aria-controls="public-site-navigation"/);
    assert.match(navigationScript, /navigation\.classList\.add\("is-open"\)/);
    assert.match(navigationScript, /navigation\.querySelector\("a"\)\?\.focus\(\)/);
    assert.match(navigationScript, /event\.key === "Escape"/);
    assert.match(navigationScript, /window\.addEventListener\("resize"/);
});

test("mobile menu closes the older Events header cascade conflict", () => {
    assert.match(navigationStyles, /max-width:\s*760px/);
    assert.match(navigationStyles, /\.public-events-header \.public-events-nav\s*\{\s*display:\s*none/);
    assert.match(navigationStyles, /\.public-events-header \.public-events-nav\.is-open\s*\{\s*display:\s*flex/);
    assert.match(navigationStyles, /max-width:\s*360px/);
});

test("registration reuses the homepage header, menu links, and responsive styles", () => {
    assert.match(homeTemplate, /components\/public\/site_header\.html.*header_class="home-header public-site-header" nav_class="home-nav public-site-nav"/);
    assert.match(registrationHeader, /components\/public\/site_header\.html.*active_page="registration" header_class="home-header public-site-header" nav_class="home-nav public-site-nav"/);
    for (const link of ["public_about", "public_membership_verification", "public_events:event-list", "public_updates:list", "public_contact", "accounts:login", "members:register"]) {
        assert.ok(navigationTemplate.includes(link), `homepage navigation link missing: ${link}`);
    }
    assert.match(navigationTemplate, /active_page == 'registration'/);
    for (const stylesheet of ["css/pages/home.css", "css/pages/public-pages.css", "css/pages/home-themes.css"]) {
        assert.ok(registrationTemplate.includes(stylesheet), `registration header stylesheet missing: ${stylesheet}`);
        assert.ok(homeTemplate.includes(stylesheet), `homepage header stylesheet missing: ${stylesheet}`);
    }
});
