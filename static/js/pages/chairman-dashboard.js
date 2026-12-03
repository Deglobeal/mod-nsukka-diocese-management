(() => {
    const app = document.querySelector("[data-chairman-app]");
    if (!app) return;

    const workspace = app.querySelector(".chairman-workspace");
    const nav = app.querySelector("#chairman-nav");
    const menuToggles = [...app.querySelectorAll("[data-chairman-menu-toggle]")];
    const closeControls = [...app.querySelectorAll("[data-chairman-nav-close]")];
    const collapseButton = app.querySelector("[data-chairman-collapse]");
    const dropdowns = [...app.querySelectorAll("[data-nav-dropdown]")];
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
    const mobileLayout = window.matchMedia("(max-width: 760px)");
    const storageKey = "modChairmanNavigationCollapsed";

    const setDrawerOpen = (open) => {
        workspace.classList.toggle("is-nav-open", open);
        menuToggles.forEach((button) => {
            button.setAttribute("aria-expanded", String(open));
            button.setAttribute("aria-label", open ? "Close navigation menu" : "Open navigation menu");
        });
        const backdrop = app.querySelector(".chairman-nav-backdrop");
        if (backdrop) backdrop.hidden = !open;
        if (open) {
            const firstLink = nav.querySelector("a[href]");
            firstLink?.focus();
        } else {
            menuToggles[0]?.focus();
        }
    };

    const setCollapsed = (collapsed, persist = true) => {
        workspace.classList.toggle("is-nav-collapsed", collapsed);
        if (collapseButton) {
            collapseButton.setAttribute("aria-expanded", String(!collapsed));
            collapseButton.setAttribute("aria-label", collapsed ? "Expand navigation" : "Collapse navigation");
            collapseButton.title = collapsed ? "Expand navigation" : "Collapse navigation";
        }
        if (persist) {
            try {
                window.localStorage.setItem(storageKey, String(collapsed));
            } catch (_) {
                // The menu remains usable when browser storage is unavailable.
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

    menuToggles.forEach((button) => {
        button.addEventListener("click", () => {
            setDrawerOpen(!workspace.classList.contains("is-nav-open"));
        });
    });

    closeControls.forEach((button) => button.addEventListener("click", () => setDrawerOpen(false)));

    collapseButton?.addEventListener("click", () => {
        setCollapsed(!workspace.classList.contains("is-nav-collapsed"));
    });

    nav.addEventListener("click", (event) => {
        if (mobileLayout.matches && event.target.closest("a[href]")) setDrawerOpen(false);
    });

    document.addEventListener("click", (event) => {
        dropdowns.forEach((dropdown) => {
            if (!dropdown.contains(event.target)) dropdown.removeAttribute("open");
        });
    });

    document.addEventListener("keydown", (event) => {
        if (event.key !== "Escape") return;
        dropdowns.forEach((dropdown) => dropdown.removeAttribute("open"));
        if (workspace.classList.contains("is-nav-open")) setDrawerOpen(false);
    });

    mobileLayout.addEventListener("change", (event) => {
        setDrawerOpen(false);
        if (!event.matches) {
            let collapsed = false;
            try {
                collapsed = window.localStorage.getItem(storageKey) === "true";
            } catch (_) {
                // Default to the expanded desktop sidebar.
            }
            setCollapsed(collapsed, false);
        } else {
            workspace.classList.remove("is-nav-collapsed");
        }
    });
})();
