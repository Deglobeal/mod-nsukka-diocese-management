(() => {
    const toggle = document.querySelector("[data-public-menu-toggle]");
    const navigation = document.querySelector("[data-public-navigation]");
    if (!toggle || !navigation) return;

    const isMobile = () => window.matchMedia("(max-width: 760px)").matches;
    const closeMenu = ({restoreFocus = false} = {}) => {
        navigation.classList.remove("is-open");
        toggle.setAttribute("aria-expanded", "false");
        toggle.setAttribute("aria-label", "Open navigation menu");
        if (restoreFocus) toggle.focus();
    };

    toggle.addEventListener("click", () => {
        const open = toggle.getAttribute("aria-expanded") === "true";
        if (open) closeMenu();
        else {
            navigation.classList.add("is-open");
            toggle.setAttribute("aria-expanded", "true");
            toggle.setAttribute("aria-label", "Close navigation menu");
            navigation.querySelector("a")?.focus();
        }
    });

    navigation.addEventListener("click", (event) => {
        if (event.target.closest("a") && isMobile()) closeMenu();
    });

    document.addEventListener("keydown", (event) => {
        if (event.key === "Escape" && toggle.getAttribute("aria-expanded") === "true") {
            event.preventDefault();
            closeMenu({restoreFocus: true});
        }
    });

    window.addEventListener("resize", () => {
        if (!isMobile()) closeMenu();
    });
})();
