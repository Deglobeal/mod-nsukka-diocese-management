(() => {
    const rotationDelay = 8000;

    document.querySelectorAll("[data-photo-slideshow]").forEach((slideshow) => {
        const slides = Array.from(slideshow.querySelectorAll("[data-photo-slide]"));
        const controls = slideshow.querySelector("[data-photo-controls]");
        const counter = slideshow.querySelector("[data-photo-counter]");
        const previous = slideshow.querySelector("[data-photo-previous]");
        const next = slideshow.querySelector("[data-photo-next]");
        const toggle = slideshow.querySelector("[data-photo-toggle]");

        if (slides.length < 2 || !controls || !counter || !previous || !next || !toggle) {
            return;
        }

        const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
        let activeIndex = Math.max(0, slides.findIndex((slide) => slide.classList.contains("is-active")));
        let timer = null;
        let manuallyPaused = false;
        let hovered = false;
        let focused = false;
        let changePending = false;

        function preload(index) {
            const image = slides[index]?.querySelector("img");
            if (!image || image.complete || !image.currentSrc && !image.src) return;
            const loader = new Image();
            loader.decoding = "async";
            loader.src = image.currentSrc || image.src;
        }

        function preloadNext() {
            preload((activeIndex + 1) % slides.length);
        }

        function show(index) {
            activeIndex = (index + slides.length) % slides.length;
            slides.forEach((slide, slideIndex) => {
                const isActive = slideIndex === activeIndex;
                slide.classList.toggle("is-active", isActive);
                slide.setAttribute("aria-hidden", String(!isActive));
            });
            counter.textContent = `${activeIndex + 1} / ${slides.length}`;
            preloadNext();
        }

        function waitForImage(index) {
            const image = slides[index]?.querySelector("img");
            if (!image || image.complete) return Promise.resolve();
            image.loading = "eager";
            return new Promise((resolve) => {
                image.addEventListener("load", resolve, {once: true});
                image.addEventListener("error", resolve, {once: true});
            });
        }

        async function changeTo(index) {
            if (changePending) return;
            changePending = true;
            const nextIndex = (index + slides.length) % slides.length;
            await waitForImage(nextIndex);
            show(nextIndex);
            changePending = false;
            scheduleRotation();
        }

        function scheduleRotation() {
            window.clearTimeout(timer);
            timer = null;
            if (
                !reducedMotion.matches &&
                !manuallyPaused &&
                !hovered &&
                !focused &&
                !document.hidden
            ) {
                timer = window.setTimeout(() => changeTo(activeIndex + 1), rotationDelay);
            }
        }

        function updateToggle() {
            const motionDisabled = reducedMotion.matches;
            toggle.disabled = motionDisabled;
            toggle.setAttribute("aria-pressed", String(manuallyPaused));
            toggle.setAttribute(
                "aria-label",
                motionDisabled
                    ? "Automatic photograph rotation is disabled by your reduced motion setting"
                    : manuallyPaused
                        ? "Resume automatic photograph rotation"
                        : "Pause automatic photograph rotation",
            );
            toggle.textContent = motionDisabled ? "Still" : manuallyPaused ? "Play" : "Pause";
            scheduleRotation();
        }

        previous.addEventListener("click", () => {
            manuallyPaused = true;
            changeTo(activeIndex - 1);
            updateToggle();
        });
        next.addEventListener("click", () => {
            manuallyPaused = true;
            changeTo(activeIndex + 1);
            updateToggle();
        });
        toggle.addEventListener("click", () => {
            manuallyPaused = !manuallyPaused;
            updateToggle();
        });

        slideshow.addEventListener("pointerenter", () => {
            hovered = true;
            scheduleRotation();
        });
        slideshow.addEventListener("pointerleave", () => {
            hovered = false;
            scheduleRotation();
        });
        slideshow.addEventListener("focusin", () => {
            focused = true;
            scheduleRotation();
        });
        slideshow.addEventListener("focusout", () => {
            window.setTimeout(() => {
                focused = slideshow.contains(document.activeElement);
                scheduleRotation();
            }, 0);
        });
        document.addEventListener("visibilitychange", scheduleRotation);
        reducedMotion.addEventListener("change", updateToggle);

        show(activeIndex);
        controls.hidden = false;
        updateToggle();
    });
})();
