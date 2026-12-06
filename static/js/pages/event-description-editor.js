(() => {
    const textarea = document.querySelector("#id_description");
    const toolbar = document.querySelector("[data-description-format-toolbar]");

    if (!textarea || !toolbar) {
        return;
    }

    toolbar.addEventListener("mousedown", (event) => {
        if (event.target.closest("button")) {
            event.preventDefault();
        }
    });

    toolbar.addEventListener("click", (event) => {
        const button = event.target.closest("button[data-format]");
        if (!button) {
            return;
        }

        const action = button.dataset.format;
        const value = textarea.value;
        const start = textarea.selectionStart;
        const end = textarea.selectionEnd;
        const selected = value.slice(start, end);

        if (action === "bold" || action === "italic") {
            const marker = action === "bold" ? "**" : "*";
            const content = selected || (action === "bold" ? "bold text" : "italic text");
            const replacement = `${marker}${content}${marker}`;
            textarea.setRangeText(replacement, start, end, "select");
            if (!selected) {
                textarea.setSelectionRange(start + marker.length, start + marker.length + content.length);
            }
        } else if (action === "heading") {
            if (!selected) {
                const lineStart = value.lastIndexOf("\n", start - 1) + 1;
                const replacement = "## Heading";
                textarea.setRangeText(replacement, lineStart, start, "end");
                textarea.setSelectionRange(lineStart + 3, lineStart + replacement.length);
            } else {
                const lines = selected.split("\n").map((line) => `## ${line.replace(/^#{1,3}\s+/, "")}`);
                const replacement = lines.join("\n");
                textarea.setRangeText(replacement, start, end, "select");
            }
        } else if (action === "bulleted-list" || action === "numbered-list") {
            const lines = (selected || "List item").split("\n");
            const numbered = action === "numbered-list";
            const replacement = lines.map((line, index) => {
                const content = line.replace(/^\s*(?:[-*+]\s+|\d+\.\s+)/, "");
                return `${numbered ? `${index + 1}.` : "-"} ${content}`;
            }).join("\n");
            textarea.setRangeText(replacement, start, end, "select");
            if (!selected) {
                textarea.setSelectionRange(start + (numbered ? 3 : 2), start + replacement.length);
            }
        }

        textarea.focus();
        textarea.dispatchEvent(new Event("input", { bubbles: true }));
    });
})();
