(() => {
    const form = document.querySelector("[data-public-verification-form]");
    if (!form) return;

    const status = document.querySelector("[data-verify-status]");
    const result = document.querySelector("[data-verify-result]");
    const button = form.querySelector("button[type='submit']");
    const input = form.querySelector("[name='identifier']");

    const clearResult = () => {
        result.replaceChildren();
        result.hidden = true;
    };

    const addField = (label, value) => {
        if (!value) return;
        const row = document.createElement("div");
        const term = document.createElement("dt");
        const detail = document.createElement("dd");
        term.textContent = label;
        detail.textContent = value;
        row.append(term, detail);
        result.append(row);
    };

    form.addEventListener("submit", async (event) => {
        event.preventDefault();
        clearResult();
        status.textContent = "Checking the membership record…";
        button.disabled = true;
        const endpoint = new URL(form.dataset.endpoint, window.location.origin);
        endpoint.searchParams.set("identifier", input.value.trim());

        try {
            const response = await fetch(endpoint, {
                headers: {Accept: "application/json"},
                credentials: "same-origin",
            });
            const data = await response.json();
            if (!response.ok) {
                status.textContent = data.detail || "No matching membership identity was found. Check the ID and try again.";
                return;
            }

            result.append(Object.assign(document.createElement("h2"), {
                textContent: data.active ? "Active membership" : "Identity found · status requires attention",
            }));
            addField("Name", data.name);
            addField("Membership status", data.status_label);
            addField("Official Membership ID", data.effective_official_membership_id || data.official_membership_id);
            addField("Office", data.office_title);
            addField("Parish", data.parish);
            addField("Deanery", data.deanery);
            addField("Diocese", data.diocese);
            if (data.card_status) addField("Card status", data.card_active ? "Valid and active" : data.card_status.replaceAll("_", " "));
            result.hidden = false;
            status.textContent = data.active
                ? "The existing public verification service confirms this identity is currently active."
                : "An identity was found, but the current record or card is not confirmed as active.";
        } catch (_error) {
            status.textContent = "Verification is temporarily unavailable. Please try again later.";
        } finally {
            button.disabled = false;
        }
    });
})();
