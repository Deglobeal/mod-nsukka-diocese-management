(() => {
    const rotationDelay = 7000;

    document.querySelectorAll("[data-public-hero]").forEach((hero) => {
        const slides = Array.from(
            hero.querySelectorAll("[data-public-hero-slide]"),
        );
        const mediaSlides = Array.from(
            hero.querySelectorAll("[data-public-hero-media-slide]"),
        );
        const controls = hero.querySelector("[data-public-hero-controls]");
        const stage = hero.querySelector("[data-public-hero-stage]");

        if (slides.length <= 1 || !controls) {
            return;
        }

        const previousButton = controls.querySelector(
            "[data-public-hero-previous]",
        );
        const nextButton = controls.querySelector("[data-public-hero-next]");
        const toggleButton = controls.querySelector("[data-public-hero-toggle]");
        const indicators = controls.querySelector(
            "[data-public-hero-indicators]",
        );
        const reducedMotion = window.matchMedia(
            "(prefers-reduced-motion: reduce)",
        );
        let activeIndex = 0;
        let timer = null;
        let manuallyPaused = false;
        let pointerInside = false;
        let focusInside = false;

        const indicatorButtons = slides.map((slide, index) => {
            const button = document.createElement("button");
            const title =
                slide.querySelector("h1, h2, h3")?.textContent.trim() ||
                `slide ${index + 1}`;

            button.className = "public-home-hero__indicator";
            button.type = "button";
            button.setAttribute(
                "aria-label",
                `Show slide ${index + 1}: ${title}`,
            );
            button.addEventListener("click", () => {
                manuallyPaused = true;
                showSlide(index);
                updatePlaybackControl();
                scheduleRotation();
            });
            indicators.append(button);
            return button;
        });

        function showSlide(index) {
            activeIndex = (index + slides.length) % slides.length;
            slides.forEach((slide, slideIndex) => {
                const isActive = slideIndex === activeIndex;
                slide.classList.toggle("is-active", isActive);
                slide.setAttribute("aria-hidden", String(!isActive));
                slide.setAttribute(
                    "aria-label",
                    `${slideIndex + 1} of ${slides.length}`,
                );
                slide.inert = !isActive;
                if (mediaSlides[slideIndex]) {
                    mediaSlides[slideIndex].classList.toggle(
                        "is-active",
                        isActive,
                    );
                    mediaSlides[slideIndex].setAttribute(
                        "aria-hidden",
                        String(!isActive),
                    );
                }
                indicatorButtons[slideIndex].setAttribute(
                    "aria-current",
                    String(isActive),
                );
            });
        }

        function updatePlaybackControl() {
            toggleButton.setAttribute(
                "aria-pressed",
                String(manuallyPaused),
            );
            toggleButton.setAttribute(
                "aria-label",
                manuallyPaused
                    ? "Resume automatic slide rotation"
                    : "Pause automatic slide rotation",
            );
            toggleButton.textContent = manuallyPaused ? "Play" : "Pause";
        }

        function scheduleRotation() {
            window.clearInterval(timer);
            timer = null;

            if (
                !reducedMotion.matches &&
                !manuallyPaused &&
                !pointerInside &&
                !focusInside &&
                !document.hidden
            ) {
                timer = window.setInterval(() => {
                    showSlide(activeIndex + 1);
                }, rotationDelay);
            }
        }

        function pauseForInteraction(button) {
            manuallyPaused = true;
            showSlide(button === previousButton ? activeIndex - 1 : activeIndex + 1);
            updatePlaybackControl();
            scheduleRotation();
        }

        previousButton.addEventListener("click", () => {
            pauseForInteraction(previousButton);
        });
        nextButton.addEventListener("click", () => {
            pauseForInteraction(nextButton);
        });
        toggleButton.addEventListener("click", () => {
            manuallyPaused = !manuallyPaused;
            updatePlaybackControl();
            scheduleRotation();
        });

        hero.addEventListener("pointerenter", () => {
            pointerInside = true;
            scheduleRotation();
        });
        hero.addEventListener("pointerleave", () => {
            pointerInside = false;
            scheduleRotation();
        });
        hero.addEventListener("focusin", () => {
            focusInside = true;
            scheduleRotation();
        });
        hero.addEventListener("focusout", () => {
            window.setTimeout(() => {
                focusInside = hero.contains(document.activeElement);
                scheduleRotation();
            }, 0);
        });
        document.addEventListener("visibilitychange", scheduleRotation);
        reducedMotion.addEventListener("change", scheduleRotation);

        controls.hidden = false;
        stage.classList.add("has-controls");
        showSlide(activeIndex);
        updatePlaybackControl();
        scheduleRotation();
    });
})();
