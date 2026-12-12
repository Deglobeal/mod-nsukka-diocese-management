(() => {
    const page = document.querySelector(".about-page");
    if (!page) return;

    const menuToggle = page.querySelector("[data-about-menu-toggle]");
    const mobileNav = page.querySelector("[data-about-mobile-nav]");
    const detailPanel = page.querySelector("[data-about-detail-panel]");
    const sheetBackdrop = page.querySelector("[data-about-sheet-backdrop]");
    const sheet = page.querySelector("[data-about-sheet]");
    const sheetTitle = page.querySelector("[data-about-sheet-title]");
    const sheetIcon = page.querySelector("[data-about-sheet-icon]");
    const sheetContent = page.querySelector("[data-about-sheet-content]");
    const lightbox = page.querySelector("[data-about-lightbox-dialog]");
    const lightboxImage = page.querySelector("[data-about-lightbox-image]");
    const lightboxCaption = page.querySelector("[data-about-lightbox-caption]");
    const lightboxCount = page.querySelector("[data-about-lightbox-count]");
    const lightboxStage = page.querySelector("[data-about-lightbox-stage]");
    const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
    let lastSheetTrigger = null;
    let sheetCloseTimer = null;
    let lightboxItems = [];
    let lightboxIndex = 0;
    let touchStart = null;
    let previousBodyOverflow = "";

    const isMobileLayout = () => window.matchMedia("(max-width: 900px)").matches;
    const sourceFor = (key) => page.querySelector(`[data-about-source="${key}"]`);
    const cardFor = (key) => page.querySelector(`[data-about-trigger="${key}"][data-about-title]`);

    const setCurrentCard = (key) => {
        page.querySelectorAll("[data-about-trigger][data-about-title]").forEach((card) => {
            const isCurrent = card.dataset.aboutTrigger === key;
            card.classList.toggle("is-current", isCurrent);
            card.setAttribute("aria-controls", isMobileLayout() ? "about-sheet" : "about-detail-panel");
            if (isCurrent) card.setAttribute("aria-current", "true");
            else card.removeAttribute("aria-current");
        });
    };

    const copySource = (key, target, headingId) => {
        const source = sourceFor(key);
        if (!source || !target) return false;
        target.replaceChildren(...Array.from(source.childNodes, (node) => node.cloneNode(true)));
        const heading = target.querySelector("h2");
        if (heading && headingId) heading.id = headingId;
        return true;
    };

    const renderDesktopDetail = (key) => {
        if (copySource(key, detailPanel, "about-detail-title")) {
            detailPanel.setAttribute("aria-labelledby", "about-detail-title");
            setCurrentCard(key);
        }
    };

    const openSheet = (key, trigger) => {
        const card = cardFor(key);
        const source = sourceFor(key);
        if (!source || !card) return;
        lastSheetTrigger = trigger || card;
        sheetTitle.textContent = card.dataset.aboutTitle;
        sheetIcon.textContent = card.dataset.aboutIcon || "•";
        copySource(key, sheetContent, "about-sheet-content-title");
        sheetContent.querySelector("h2")?.remove();
        if (sheetCloseTimer) window.clearTimeout(sheetCloseTimer);
        if (sheetBackdrop.hidden) previousBodyOverflow = document.body.style.overflow;
        sheetBackdrop.hidden = false;
        page.classList.add("about-scroll-locked");
        document.body.style.overflow = "hidden";
        requestAnimationFrame(() => {
            sheetBackdrop.classList.add("is-open");
            page.querySelector("[data-about-sheet-close]").focus();
        });
        setCurrentCard(key);
    };

    const closeSheet = ({restoreFocus = true} = {}) => {
        if (sheetBackdrop.hidden) return;
        sheetBackdrop.classList.remove("is-open");
        page.classList.remove("about-scroll-locked");
        document.body.style.overflow = previousBodyOverflow;
        sheetCloseTimer = window.setTimeout(() => {
            sheetBackdrop.hidden = true;
            sheetCloseTimer = null;
            if (restoreFocus && lastSheetTrigger?.isConnected) lastSheetTrigger.focus();
        }, reduceMotion.matches ? 0 : 230);
    };

    const setLightboxImage = (index) => {
        if (!lightboxItems.length) return;
        lightboxIndex = (index + lightboxItems.length) % lightboxItems.length;
        const item = lightboxItems[lightboxIndex];
        lightboxImage.src = item.dataset.imageSrc;
        lightboxImage.alt = item.dataset.imageAlt || "Diocesan event photograph";
        lightboxCaption.textContent = item.dataset.imageCaption || item.dataset.imageAlt || "";
        lightboxCount.textContent = `${lightboxIndex + 1} of ${lightboxItems.length}`;
        const multiple = lightboxItems.length > 1;
        page.querySelector("[data-about-lightbox-previous]").hidden = !multiple;
        page.querySelector("[data-about-lightbox-next]").hidden = !multiple;
    };

    const openLightbox = (button) => {
        const gallery = button.closest("[data-about-gallery]");
        if (!gallery || typeof lightbox.showModal !== "function") return;
        lightboxItems = Array.from(gallery.querySelectorAll("[data-about-lightbox]"));
        const clickedIndex = lightboxItems.indexOf(button);
        if (clickedIndex < 0) return;
        setLightboxImage(clickedIndex);
        lightbox.showModal();
        page.querySelector("[data-about-lightbox-close]").focus();
    };

    const closeMobileMenu = () => {
        if (!menuToggle || !mobileNav || mobileNav.hidden) return;
        mobileNav.hidden = true;
        menuToggle.setAttribute("aria-expanded", "false");
        menuToggle.setAttribute("aria-label", "Open navigation menu");
    };

    page.addEventListener("click", (event) => {
        const trigger = event.target.closest("[data-about-trigger]");
        if (trigger) {
            const key = trigger.dataset.aboutTrigger;
            const source = sourceFor(key);
            if (source) {
                event.preventDefault();
                if (isMobileLayout()) openSheet(key, trigger);
                else {
                    renderDesktopDetail(key);
                    if (trigger.closest(".about-hero")) {
                        detailPanel.scrollIntoView({
                            block: "center",
                            behavior: reduceMotion.matches ? "auto" : "smooth",
                        });
                    }
                }
            }
        }

        const lightboxButton = event.target.closest("[data-about-lightbox]");
        if (lightboxButton) openLightbox(lightboxButton);

        if (event.target.closest("[data-about-sheet-close]")) closeSheet();
        if (event.target === sheetBackdrop) closeSheet({restoreFocus: true});

        if (event.target.closest("[data-about-lightbox-close]") && lightbox.open) {
            lightbox.close();
        }
        if (event.target.closest("[data-about-lightbox-previous]") && lightbox.open) {
            setLightboxImage(lightboxIndex - 1);
        }
        if (event.target.closest("[data-about-lightbox-next]") && lightbox.open) {
            setLightboxImage(lightboxIndex + 1);
        }

        if (menuToggle && event.target.closest("[data-about-menu-toggle]")) {
            const isOpen = menuToggle.getAttribute("aria-expanded") === "true";
            mobileNav.hidden = isOpen;
            menuToggle.setAttribute("aria-expanded", String(!isOpen));
            menuToggle.setAttribute("aria-label", isOpen ? "Open navigation menu" : "Close navigation menu");
        } else if (event.target.closest(".about-mobile-nav a")) {
            closeMobileMenu();
        }
    });

    document.addEventListener("keydown", (event) => {
        if (event.key === "Escape") {
            if (!sheetBackdrop.hidden) {
                event.preventDefault();
                closeSheet();
            }
            closeMobileMenu();
        }

        if (sheetBackdrop.hidden || event.key !== "Tab") return;
        const focusable = Array.from(sheet.querySelectorAll(
            'a[href], button:not([disabled]), [tabindex]:not([tabindex="-1"])',
        )).filter((element) => !element.hidden);
        if (!focusable.length) {
            event.preventDefault();
            sheet.focus();
            return;
        }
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

    if (menuToggle) {
        window.addEventListener("resize", () => {
            if (!isMobileLayout()) closeMobileMenu();
        });
    }

    if (lightbox) {
        lightbox.addEventListener("click", (event) => {
            if (event.target === lightbox) lightbox.close();
        });
        lightbox.addEventListener("close", () => {
            lightboxImage.removeAttribute("src");
            lightboxImage.alt = "";
        });
        lightboxStage.addEventListener("touchstart", (event) => {
            const touch = event.changedTouches[0];
            touchStart = {x: touch.clientX, y: touch.clientY};
        }, {passive: true});
        lightboxStage.addEventListener("touchend", (event) => {
            if (!touchStart || lightboxItems.length < 2) return;
            const touch = event.changedTouches[0];
            const deltaX = touch.clientX - touchStart.x;
            const deltaY = touch.clientY - touchStart.y;
            if (Math.abs(deltaX) > 45 && Math.abs(deltaX) > Math.abs(deltaY) * 1.3) {
                setLightboxImage(lightboxIndex + (deltaX < 0 ? 1 : -1));
            }
            touchStart = null;
        }, {passive: true});
    }

    document.addEventListener("keydown", (event) => {
        if (!lightbox?.open) return;
        if (event.key === "ArrowRight") setLightboxImage(lightboxIndex + 1);
        if (event.key === "ArrowLeft") setLightboxImage(lightboxIndex - 1);
    });

    page.classList.add("is-enhanced");
    renderDesktopDetail("identity");
})();
