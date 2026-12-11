(() => {
    const app = document.querySelector("[data-mod-app]");
    if (!app) return;

    const workspace = app.querySelector(".mod-app__workspace");
    const sidebar = app.querySelector("[data-mod-sidebar]");
    const toggles = [...app.querySelectorAll("[data-mod-drawer-toggle]")];
    const closeButtons = [...app.querySelectorAll("[data-mod-drawer-close]")];
    const backdrop = app.querySelector(".mod-app__backdrop");
    const collapseButton = app.querySelector("[data-mod-collapse]");
    const dropdowns = [...app.querySelectorAll("[data-nav-dropdown]")];
    const navigationGroups = [...app.querySelectorAll("[data-nav-group]")];
    const mobileLayout = window.matchMedia("(max-width: 760px)");
    const storageKey = "modChairmanNavigationCollapsed";

    app.querySelectorAll("[data-search-form]").forEach((form) => {
        form.addEventListener("submit", () => {
            const status = form.querySelector("[data-search-loading]");
            const button = form.querySelector('button[type="submit"]');
            if (status) status.hidden = false;
            if (button) {
                button.disabled = true;
                button.setAttribute("aria-label", "Searching Diocese records");
            }
        });
    });

    const setDrawerOpen = (open, restoreFocus = true) => {
        if (!workspace || !sidebar) return;
        workspace.classList.toggle("is-nav-open", open);
        toggles.forEach((button) => {
            button.setAttribute("aria-expanded", String(open));
            button.setAttribute("aria-label", open ? "Close navigation menu" : "Open navigation menu");
        });
        if (backdrop) backdrop.hidden = !open;
        if (open) {
            sidebar.querySelector("a[href], button:not([disabled])")?.focus();
        } else if (restoreFocus) {
            toggles[0]?.focus();
        }
    };

    const setCollapsed = (collapsed, persist = true) => {
        if (!workspace) return;
        workspace.classList.toggle("is-nav-collapsed", collapsed);
        if (collapseButton) {
            collapseButton.setAttribute("aria-expanded", String(!collapsed));
            collapseButton.setAttribute("aria-label", collapsed ? "Expand navigation" : "Collapse navigation");
            collapseButton.title = collapsed ? "Expand navigation" : "Collapse navigation";
        }
        if (!mobileLayout.matches) {
            toggles.forEach((button) => {
                button.setAttribute("aria-expanded", String(!collapsed));
                button.setAttribute("aria-label", collapsed ? "Expand navigation" : "Collapse navigation");
                button.title = collapsed ? "Expand navigation" : "Collapse navigation";
            });
        }
        if (persist) {
            try {
                window.localStorage.setItem(storageKey, String(collapsed));
            } catch (_) {
                // The navigation stays usable when browser storage is unavailable.
            }
        }
    };

    if (!mobileLayout.matches) {
        try {
            setCollapsed(window.localStorage.getItem(storageKey) === "true", false);
        } catch (_) {
            setCollapsed(false, false);
        }
    }

    toggles.forEach((button) => button.addEventListener("click", () => {
        if (!mobileLayout.matches) {
            setCollapsed(!workspace?.classList.contains("is-nav-collapsed"));
            return;
        }
        setDrawerOpen(!workspace?.classList.contains("is-nav-open"));
    }));
    closeButtons.forEach((button) => button.addEventListener("click", () => setDrawerOpen(false)));
    collapseButton?.addEventListener("click", () => {
        setCollapsed(!workspace.classList.contains("is-nav-collapsed"));
    });
    sidebar?.addEventListener("click", (event) => {
        if (mobileLayout.matches && event.target.closest("a[href]")) setDrawerOpen(false);
    });
    backdrop?.addEventListener("click", () => setDrawerOpen(false));

    navigationGroups.forEach((group) => group.addEventListener("toggle", () => {
        if (!group.open) return;
        navigationGroups.forEach((otherGroup) => {
            if (otherGroup !== group) otherGroup.removeAttribute("open");
        });
    }));

    const syncFragmentNavigation = () => {
        const hash = window.location.hash;
        if (!hash) return;
        const targetLink = [...app.querySelectorAll("[data-nav-fragment]")].find((link) => {
            return new URL(link.href, window.location.href).hash === hash;
        });
        if (!targetLink) return;
        app.querySelectorAll(".chairman-nav__category-items a[aria-current='page']")
            .forEach((link) => link.removeAttribute("aria-current"));
        targetLink.setAttribute("aria-current", "page");
        const parentGroup = targetLink.closest("[data-nav-group]");
        if (parentGroup) {
            navigationGroups.forEach((group) => {
                if (group !== parentGroup) group.removeAttribute("open");
            });
            parentGroup.open = true;
        }
    };
    syncFragmentNavigation();
    window.addEventListener("hashchange", syncFragmentNavigation);

    document.addEventListener("click", (event) => {
        dropdowns.forEach((dropdown) => {
            if (!dropdown.contains(event.target)) dropdown.removeAttribute("open");
        });
    });

    document.addEventListener("keydown", (event) => {
        if (event.key === "Escape") {
            dropdowns.forEach((dropdown) => dropdown.removeAttribute("open"));
            if (workspace?.classList.contains("is-nav-open")) setDrawerOpen(false);
            return;
        }
        if (event.key !== "Tab" || !mobileLayout.matches || !workspace?.classList.contains("is-nav-open")) return;
        const focusable = [...sidebar.querySelectorAll('a[href], button:not([disabled]), summary, input:not([disabled])')]
            .filter((element) => element.getClientRects().length);
        if (!focusable.length) return;
        const first = focusable[0];
        const last = focusable[focusable.length - 1];
        if (event.shiftKey && document.activeElement === first) {
            event.preventDefault();
            last.focus();
        } else if (!event.shiftKey && document.activeElement === last) {
            event.preventDefault();
            first.focus();
        }
    });

    mobileLayout.addEventListener("change", (event) => {
        setDrawerOpen(false, false);
        if (!event.matches) {
            let collapsed = false;
            try {
                collapsed = window.localStorage.getItem(storageKey) === "true";
            } catch (_) {
                // Default to the expanded desktop sidebar.
            }
            setCollapsed(collapsed, false);
        } else if (event.matches) {
            workspace?.classList.remove("is-nav-collapsed");
        }
    });
})();
