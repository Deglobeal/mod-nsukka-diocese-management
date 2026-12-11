(() => {
  const app = document.querySelector("[data-member-app]");
  if (!app) return;

  const toggle = app.querySelector("[data-member-drawer-toggle]");
  const closeButtons = app.querySelectorAll("[data-member-drawer-close]");
  const drawer = app.querySelector("[data-member-drawer]");
  const mobile = window.matchMedia("(max-width: 820px)");
  let previousFocus = null;

  const openDrawer = () => {
    previousFocus = document.activeElement;
    app.classList.add("is-drawer-open");
    toggle?.setAttribute("aria-expanded", "true");
    drawer?.querySelector("a, button")?.focus();
  };

  const closeDrawer = () => {
    app.classList.remove("is-drawer-open");
    toggle?.setAttribute("aria-expanded", "false");
    if (previousFocus instanceof HTMLElement) previousFocus.focus();
  };

  toggle?.addEventListener("click", () => {
    if (mobile.matches) {
      app.classList.contains("is-drawer-open") ? closeDrawer() : openDrawer();
    } else {
      app.classList.toggle("is-sidebar-collapsed");
    }
  });

  closeButtons.forEach((button) => button.addEventListener("click", closeDrawer));
  drawer?.querySelectorAll("a").forEach((link) => {
    link.addEventListener("click", () => {
      if (mobile.matches) closeDrawer();
    });
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && app.classList.contains("is-drawer-open")) {
      closeDrawer();
    }
  });

  mobile.addEventListener?.("change", (event) => {
    if (!event.matches) closeDrawer();
  });
})();
