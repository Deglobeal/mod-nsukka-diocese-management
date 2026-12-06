(() => {
    const dialog = document.querySelector("[data-event-lightbox]");
    const image = dialog?.querySelector("[data-lightbox-image]");
    const closeButton = dialog?.querySelector("[data-lightbox-close]");

    if (!dialog || !image || !closeButton || typeof dialog.showModal !== "function") {
        return;
    }

    document.querySelectorAll("[data-image-lightbox-src]").forEach((trigger) => {
        trigger.addEventListener("click", () => {
            image.src = trigger.dataset.imageLightboxSrc;
            image.alt = trigger.dataset.imageLightboxAlt || "Event image";
            dialog.showModal();
            closeButton.focus();
        });
    });

    closeButton.addEventListener("click", () => dialog.close());
    dialog.addEventListener("click", (event) => {
        if (event.target === dialog) {
            dialog.close();
        }
    });
    dialog.addEventListener("close", () => {
        image.removeAttribute("src");
    });
})();
