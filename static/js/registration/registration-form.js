document.addEventListener("DOMContentLoaded", function () {
    const form = document.querySelector(".registration-card form");
    if (!form) return;

    const sections = Array.from(
        form.querySelectorAll(".registration-section")
    );
    const submitButton = form.querySelector('button[type="submit"]');

    if (!sections.length || !submitButton) return;

    form.noValidate = true;

    form.querySelectorAll("[data-relationship-select]").forEach(function (select) {
        const otherField = document.getElementById(select.dataset.otherField);
        const container = otherField && otherField.closest("[data-relationship-other-container]");
        if (!container || !otherField) return;
        function updateOtherRelationship() {
            const isOther = select.value === "Other";
            container.hidden = !isOther;
            otherField.required = isOther;
            if (!isOther) otherField.value = "";
        }
        select.addEventListener("change", updateOtherRelationship);
        updateOtherRelationship();
    });

    /*
     * Preserve the existing Deanery -> Parish -> Station filtering.
     */
    const deanery = document.getElementById("id_deanery");
    const parish = document.getElementById("id_parish");
    const station = document.getElementById("id_station");

    function filterOptions(select, attribute, selectedValue) {
        if (!select) return;

        Array.from(select.options).forEach(function (option) {
            const parentValue = option.dataset[attribute];
            const allowed = !option.value || !selectedValue ||
                parentValue === selectedValue;

            option.hidden = !allowed;
            option.disabled = !allowed;
        });

        const current = select.selectedOptions[0];
        if (current && current.disabled) select.value = "";
    }

    function updateStations() {
        filterOptions(station, "parishId", parish ? parish.value : "");
    }

    function updateParishes() {
        filterOptions(parish, "deaneryId", deanery ? deanery.value : "");
        updateStations();
    }

    if (deanery) deanery.addEventListener("change", updateParishes);
    if (parish) parish.addEventListener("change", updateStations);
    updateParishes();


    // State of Origin -> Local Government Area.
    const stateOfOrigin = document.getElementById("id_state_of_origin");
    const localGovernmentArea = document.getElementById("id_local_government_area");
    let lgaStatus = null;
    let lgaDataFailed = false;

    if (stateOfOrigin && localGovernmentArea) {
        const dataUrl = form.dataset.lgaDataUrl;
        let lgaData = null;
        let lgaDataLoaded = false;
        lgaStatus = document.createElement("p");
        lgaStatus.className = "registration-field-error";
        lgaStatus.setAttribute("role", "alert");
        lgaStatus.hidden = true;
        localGovernmentArea.insertAdjacentElement("afterend", lgaStatus);

        function populateLgas(preserveSelection) {
            const previous = preserveSelection ? localGovernmentArea.value : "";
            const state = stateOfOrigin.value;
            const lgas = lgaData && Array.isArray(lgaData[state])
                ? lgaData[state]
                : [];

            localGovernmentArea.replaceChildren();
            const placeholder = document.createElement("option");
            placeholder.value = "";
            placeholder.textContent = state
                ? "Select a local government area"
                : "Select a state first";
            localGovernmentArea.appendChild(placeholder);

            lgas.forEach(function (lga) {
                const option = document.createElement("option");
                option.value = lga;
                option.textContent = lga;
                localGovernmentArea.appendChild(option);
            });

            localGovernmentArea.disabled = !state || !lgaDataLoaded;
            localGovernmentArea.value = lgas.includes(previous) ? previous : "";
            lgaStatus.hidden = true;
            lgaStatus.textContent = "";
        }

        stateOfOrigin.addEventListener("change", function () {
            if (lgaDataLoaded) {
                populateLgas(false);
            } else {
                localGovernmentArea.disabled = true;
                localGovernmentArea.value = "";
            }
        });

        if (dataUrl) {
            fetch(dataUrl, { credentials: "same-origin" })
                .then(function (response) {
                    if (!response.ok) throw new Error("LGA data request failed");
                    return response.json();
                })
                .then(function (data) {
                    if (
                        !data ||
                        typeof data !== "object" ||
                        Array.isArray(data)
                    ) {
                        throw new Error("LGA data response was invalid");
                    }
                    lgaData = data;
                    lgaDataLoaded = true;
                    populateLgas(true);
                })
                .catch(function (error) {
                    lgaDataFailed = true;
                    localGovernmentArea.disabled = true;
                    const unavailable = document.createElement("option");
                    unavailable.value = "";
                    unavailable.textContent =
                        "Local government areas could not be loaded";
                    localGovernmentArea.replaceChildren(unavailable);
                    lgaStatus.textContent = "Local government areas could not be loaded. Reload the page to continue registration.";
                    lgaStatus.hidden = false;
                    console.error("Could not load state/LGA data.", error);
                });
        }
    }

    /*
     * Build the step controls dynamically so the approved field markup
     * and form content remain unchanged.
     */
    const progress = document.createElement("div");
    progress.className = "registration-progress";
    progress.setAttribute("aria-label", "Registration progress");

    const progressText = document.createElement("p");
    progressText.className = "registration-progress-text";
    progressText.setAttribute("aria-live", "polite");
    progressText.setAttribute("aria-atomic", "true");

    const progressTrack = document.createElement("div");
    progressTrack.className = "registration-progress-track";
    progressTrack.setAttribute("role", "progressbar");
    progressTrack.setAttribute("aria-valuemin", "1");
    progressTrack.setAttribute("aria-valuemax", String(sections.length));
    progressTrack.setAttribute("aria-valuenow", "1");
    progressTrack.setAttribute("aria-label", "Current registration section");

    const progressFill = document.createElement("div");
    progressFill.className = "registration-progress-fill";
    progressTrack.appendChild(progressFill);
    progress.append(progressText, progressTrack);

    sections[0].before(progress);

    const stepNames = [
        "Personal Information",
        "Membership Classification",
        "Church & Organisation",
        "Medical Information",
        "Profile Photograph",
        "Applicant Signature",
        "Review & Confirmation",
        "Declaration & Submission"
    ];
    const stepList = document.querySelector("[data-registration-steps]");
    const stepButtons = [];
    if (stepList) {
        stepNames.slice(0, sections.length).forEach(function (name, index) {
            const item = document.createElement("li");
            const button = document.createElement("button");
            button.type = "button";
            button.className = "registration-step-indicator";
            button.textContent = name;
            button.addEventListener("click", function () {
                // Step navigation is only a shortcut back to already reached steps.
                if (index < currentIndex) showSection(index, true);
            });
            item.appendChild(button);
            stepList.appendChild(item);
            stepButtons.push(button);
        });
    }

    function updateReview() {
        const list = form.querySelector("[data-registration-review]");
        if (!list) return;
        list.replaceChildren();

        const seen = new Set();
        Array.from(form.querySelectorAll("input, select, textarea")).forEach(function (field) {
            if (field.type === "hidden" || field.type === "button" ||
                field.type === "submit" || field.type === "reset" ||
                field.name === "csrfmiddlewaretoken" ||
                field.name === "registration_id_confirmation") return;
            if (field.type === "radio") {
                if (!field.checked || seen.has(field.name)) return;
                seen.add(field.name);
            }
            if (field.type === "checkbox" && !field.checked) return;

            const label = field.id
                ? Array.from(form.querySelectorAll("label[for]")).find(function (item) {
                    return item.htmlFor === field.id;
                })
                : null;
            let value = "";
            if (field.type === "file") {
                value = field.files && field.files.length ? "Captured" : "Not captured";
            } else if (field.type === "checkbox") {
                value = "Yes";
            } else if (field.tagName === "SELECT") {
                value = field.selectedOptions.length
                    ? field.selectedOptions[0].textContent.trim()
                    : "";
            } else {
                value = field.value.trim();
            }
            if (!value) return;

            const term = document.createElement("dt");
            const description = document.createElement("dd");
            term.textContent = label ? label.textContent.replace(/\*/g, "").trim() : field.name;
            description.textContent = value;
            list.append(term, description);
        });

        const photo = document.querySelector("[data-registration-review-photo]");
        const preview = document.getElementById("passport-camera-image");
        if (photo && preview && preview.src && !preview.hidden) {
            photo.querySelector("img").src = preview.src;
            photo.hidden = false;
        } else if (photo) {
            photo.hidden = true;
        }
    }

    // Validate custom rules before allowing an applicant to advance.
    const phoneFieldIds = [
        "id_phone_number",
        "id_next_of_kin_phone",
        "id_emergency_contact_phone",
        "id_emergency_contact_2_phone",
        "id_sponsor_additional_phone"
    ];

    const nameFieldIds = [
        "id_first_name",
        "id_middle_name",
        "id_last_name",
        "id_next_of_kin_name",
        "id_emergency_contact_name",
        "id_emergency_contact_2_name"
    ];
    const requiredTrimmedFieldMessages = {
        id_sex: "Select your sex.",
        id_email: "Enter your email address.",
        id_state_of_origin: "Select your state of origin.",
        id_local_government_area: "Select your local government area.",
        id_village_town: "Enter your village.",
        id_residential_address: "Enter your residential address.",
        id_occupation: "Enter your occupation."
    };

    const categoryField = document.getElementById("id_category");
    const sexField = document.getElementById("id_sex");
    const sisterAdvisorRequirement = document.getElementById(
        "sister-advisor-sex-requirement"
    );
    const optionalOrganizationHelp = document.getElementById(
        "optional-organization-fields-help"
    );
    const sisterAdvisorCategory = "sister_advisors_animators";
    const optionalOrganizationCategories = new Set([
        "chaplain",
        sisterAdvisorCategory,
        "religious"
    ]);
    const sisterAdvisorSexMessage =
        "Sister Advisors/Animators must be female. Select Female in the Sex field in Section 1 to continue.";

    function validateCustomField(field) {
        if (!field) return true;

        const value = field.value.trim();
        field.setCustomValidity("");
        let message = "";

        if (requiredTrimmedFieldMessages[field.id] && !value) {
            message = requiredTrimmedFieldMessages[field.id];
        }
        if (field.id === "id_email" && value && !field.validity.valid) {
            message = "Enter a valid email address.";
        }

        if (phoneFieldIds.includes(field.id) && value) {
            const normalized = value.replace(/[\s()-]/g, "");
            const localValid = /^0[0-9]{10}$/.test(normalized);
            const internationalValid = /^\+234[0-9]{10}$/.test(normalized);

            if (!localValid && !internationalValid) {
                message =
                    "Use a Nigerian number such as 08012345678 or +2348012345678.";
            }
        }

        if (nameFieldIds.includes(field.id) && value) {
            const allowed = /^[\p{L}\p{M} '\u2019-]+$/u.test(value);
            const letterCount = (value.match(/\p{L}/gu) || []).length;

            if (!allowed || letterCount < 2) {
                message =
                    "Enter a valid name using at least two letters. Numbers and symbols are not allowed.";
            }
        }

        if (
            categoryField &&
            sexField &&
            categoryField.value === sisterAdvisorCategory &&
            sexField.value !== "Female" &&
            (field === categoryField || field === sexField)
        ) {
            message = sisterAdvisorSexMessage;
        }

        field.setCustomValidity(message);
        return !message;
    }

    function updateSisterAdvisorSexRequirement() {
        const applies = Boolean(
            categoryField &&
            categoryField.value === sisterAdvisorCategory
        );
        if (sexField) sexField.required = applies;
        if (sisterAdvisorRequirement) {
            sisterAdvisorRequirement.hidden = !applies;
        }
        if (categoryField) validateCustomField(categoryField);
        if (sexField) validateCustomField(sexField);
    }

    if (categoryField && sexField) {
        categoryField.addEventListener("change", updateSisterAdvisorSexRequirement);
        sexField.addEventListener("change", updateSisterAdvisorSexRequirement);
        updateSisterAdvisorSexRequirement();
    }

    [
        "id_sex",
        "id_email",
        "id_state_of_origin",
        "id_local_government_area",
        "id_village_town",
        "id_residential_address",
        "id_occupation"
    ]
        .forEach(function (id) {
            const field = document.getElementById(id);
            if (!field) return;
            ["input", "change", "blur"].forEach(function (eventName) {
                field.addEventListener(eventName, function () {
                    validateCustomField(field);
                });
            });
        });

    function updateOrganizationFieldRequirements() {
        const optional = Boolean(
            categoryField &&
            optionalOrganizationCategories.has(categoryField.value)
        );
        if (deanery) deanery.required = !optional;
        if (parish) parish.required = !optional;
        if (optionalOrganizationHelp) {
            optionalOrganizationHelp.hidden = !optional;
        }
        if (deanery) validateCustomField(deanery);
    }

    if (categoryField) {
        categoryField.addEventListener(
            "change",
            updateOrganizationFieldRequirements
        );
        if (deanery) {
            deanery.addEventListener(
                "change",
                updateOrganizationFieldRequirements
            );
        }
        if (parish) {
            parish.addEventListener(
                "change",
                updateOrganizationFieldRequirements
            );
        }
        updateOrganizationFieldRequirements();
    }

    function validateSection(section, focusInvalid = true) {
        const fields = Array.from(
            section.querySelectorAll("input, select, textarea")
        ).filter(function (field) {
            return !field.disabled &&
                field.type !== "button" &&
                field.type !== "submit" &&
                field.type !== "hidden";
        });

        fields.forEach(validateCustomField);

        const contactFields = [
            {
                label: "Next of Kin",
                name: document.getElementById("id_next_of_kin_name"),
                phone: document.getElementById("id_next_of_kin_phone"),
                relationship: document.getElementById("id_next_of_kin_relationship")
            },
            {
                label: "Emergency Contact 1",
                name: document.getElementById("id_emergency_contact_name"),
                phone: document.getElementById("id_emergency_contact_phone"),
                relationship: document.getElementById("id_emergency_contact_relationship")
            },
            {
                label: "Emergency Contact 2",
                name: document.getElementById("id_emergency_contact_2_name"),
                phone: document.getElementById("id_emergency_contact_2_phone"),
                relationship: document.getElementById("id_emergency_contact_2_relationship")
            }
        ];

        const contactsInSection = contactFields.some(function (contact) {
            return contact.name && section.contains(contact.name);
        });
        if (contactsInSection) {
            function normalizeContactName(value) {
                return (value || "").trim().replace(/\s+/g, " ").toLocaleLowerCase();
            }

            function normalizePhone(value) {
                let digits = (value || "").replace(/\D/g, "");
                if (digits.length === 13 && digits.startsWith("234")) {
                    digits = "0" + digits.slice(3);
                }
                return digits;
            }

            for (let firstIndex = 0; firstIndex < contactFields.length; firstIndex += 1) {
                for (let secondIndex = firstIndex + 1; secondIndex < contactFields.length; secondIndex += 1) {
                    const first = contactFields[firstIndex];
                    const second = contactFields[secondIndex];
                    const firstName = normalizeContactName(first.name && first.name.value);
                    const secondName = normalizeContactName(second.name && second.name.value);
                    if (firstName && firstName === secondName && second.name) {
                        second.name.setCustomValidity(
                            second.label + " must have a different full name from " + first.label + "."
                        );
                    }

                    const firstRelationship = (first.relationship && first.relationship.value || "").trim().toLocaleLowerCase();
                    const secondRelationship = (second.relationship && second.relationship.value || "").trim().toLocaleLowerCase();
                    if (firstRelationship && firstRelationship === secondRelationship && second.relationship) {
                        second.relationship.setCustomValidity(
                            second.label + " must have a different relationship from " + first.label + "."
                        );
                    }
                }
            }

            const emergency2 = contactFields[2];
            const emergency2Started = [emergency2.name, emergency2.phone, emergency2.relationship]
                .some(function (field) { return field && field.value.trim(); });
            if (emergency2Started) {
                if (emergency2.name && !emergency2.name.value.trim()) {
                    emergency2.name.setCustomValidity("Emergency Contact 2 full name is required when any of its details are supplied.");
                }
                if (emergency2.phone && !emergency2.phone.value.trim()) {
                    emergency2.phone.setCustomValidity("Emergency Contact 2 phone number is required when any of its details are supplied.");
                }
            }

            // Preserve the existing Emergency Contact 1/2 phone distinction.
            const phone1 = normalizePhone(contactFields[1].phone && contactFields[1].phone.value);
            const phone2 = normalizePhone(contactFields[2].phone && contactFields[2].phone.value);
            if (phone1 && phone1 === phone2 && contactFields[2].phone) {
                contactFields[2].phone.setCustomValidity(
                    "Emergency Contact 1 and Emergency Contact 2 must have different phone numbers."
                );
            }
        }

        const invalidField = fields.find(function (field) {
            return !field.checkValidity();
        });

        if (invalidField) {
            if (focusInvalid) {
                invalidField.reportValidity();
                invalidField.focus();
                invalidField.scrollIntoView({
                    behavior: "smooth",
                    block: "center"
                });
            }
            return false;
        }

        if (
            localGovernmentArea &&
            section.contains(localGovernmentArea) &&
            localGovernmentArea.disabled
        ) {
            if (lgaStatus) {
                lgaStatus.textContent = lgaDataFailed
                    ? "Local government areas could not be loaded. Reload the page to continue registration."
                    : "Wait for the local government areas to load, then select your LGA.";
                lgaStatus.hidden = false;
            }
            if (focusInvalid && stateOfOrigin) stateOfOrigin.focus();
            return false;
        }

        // Camera photo is a required step-one item.
        const photoInput = document.getElementById("passport-photo-data");
        if (photoInput && section.contains(photoInput) && !photoInput.value) {
            const cameraError = document.getElementById("passport-camera-error");
            const startButton = document.getElementById("passport-camera-start");

            if (cameraError) {
                cameraError.textContent =
                    "Capture and accept your passport photograph before continuing.";
                cameraError.hidden = false;
            }

            if (startButton) {
                startButton.focus();
                startButton.scrollIntoView({
                    behavior: "smooth",
                    block: "center"
                });
            }
            return false;
        }

        // Require signature capture before leaving the signature section.
        const signatureInput = document.getElementById("id_signature_image");
        const signatureSection = signatureInput && signatureInput.closest(".registration-signature-section");
        if (
            signatureInput &&
            section.contains(signatureInput) &&
            (!signatureInput.files || signatureInput.files.length === 0 ||
                !signatureSection || signatureSection.dataset.signatureConfirmed !== "true")
        ) {
            const signatureError = document.getElementById("signature-camera-error");
            if (signatureError) {
                signatureError.textContent = "Capture, crop and confirm your handwritten paper signature before continuing.";
                signatureError.hidden = false;
            }
            const signatureStart = document.getElementById("signature-camera-start");
            if (signatureStart) signatureStart.focus();
            return false;
        }

        return true;
    }

    const passportAcceptButton = document.getElementById("passport-camera-accept");
    const passportPhotoData = document.getElementById("passport-photo-data");
    if (passportAcceptButton && passportPhotoData) {
        passportAcceptButton.addEventListener("click", function () {
            window.setTimeout(function () {
                if (!passportPhotoData.value) return;
                const photoNext = Array.from(form.querySelectorAll(".registration-step-navigation button"))
                    .find(function (button) { return button.textContent.trim() === "Next" && !button.closest("nav").hidden; });
                if (photoNext) photoNext.click();
            }, 0);
        });
    }

    const sponsorIdField = document.getElementById("id_sponsor_membership_id");
    const sponsorVerifyButton = document.getElementById("sponsor-verify-button");
    const sponsorVerifyResult = document.getElementById("sponsor-verify-result");
    const confirmationField = document.getElementById("id_registration_id_confirmation");
    let verifiedRegistrationId = "";
    let sponsorLookupRequest = 0;

    async function refreshRegistrationCsrfToken(csrfInput) {
        let response;
        try {
            response = await fetch(sponsorVerifyButton.dataset.csrfRefreshUrl, {
                method: "GET",
                credentials: "same-origin",
                cache: "no-store",
                headers: { "Accept": "application/json" }
            });
        } catch (_error) {
            throw new Error(
                "We couldn't refresh the registration security check. Check your connection and try again."
            );
        }

        let payload;
        try {
            payload = await response.json();
        } catch (_error) {
            throw new Error(
                "We couldn't refresh the registration security check. Reload the page and try again."
            );
        }
        if (!response.ok || typeof payload.csrfToken !== "string" || !payload.csrfToken) {
            throw new Error(
                "We couldn't refresh the registration security check. Reload the page and try again."
            );
        }
        if (csrfInput) csrfInput.value = payload.csrfToken;
        return payload.csrfToken;
    }

    function clearSponsorVerification() {
        verifiedRegistrationId = "";
        if (confirmationField) confirmationField.value = "";
        if (sponsorVerifyResult) {
            sponsorVerifyResult.textContent = "";
            sponsorVerifyResult.classList.remove("is-error", "is-success");
        }
    }

    if (sponsorIdField && sponsorVerifyButton && sponsorVerifyResult) {
        sponsorVerifyButton.disabled = !sponsorIdField.value.trim();

        function sponsorIdChanged() {
            sponsorLookupRequest += 1;
            clearSponsorVerification();
            sponsorVerifyButton.disabled = !sponsorIdField.value.trim();
        }

        sponsorIdField.addEventListener("input", sponsorIdChanged);
        sponsorIdField.addEventListener("change", sponsorIdChanged);

        sponsorVerifyButton.addEventListener("click", async function () {
            const sponsorId = sponsorIdField.value.trim();
            if (!sponsorId) {
                sponsorIdField.reportValidity();
                sponsorIdField.focus();
                return;
            }

            const requestNumber = ++sponsorLookupRequest;
            sponsorVerifyButton.disabled = true;
            sponsorVerifyResult.textContent = "Checking ID…";
            sponsorVerifyResult.classList.remove("is-error", "is-success");

            try {
                const csrfInput = form.querySelector(
                    'input[name="csrfmiddlewaretoken"]'
                );
                const sendVerification = (csrfToken) => fetch(
                    sponsorVerifyButton.dataset.lookupUrl,
                    {
                        method: "POST",
                        credentials: "same-origin",
                        headers: {
                            "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8",
                            "X-CSRFToken": csrfToken
                        },
                        body: new URLSearchParams({
                            sponsor_membership_id: sponsorId
                        })
                    }
                );
                let csrfToken = await refreshRegistrationCsrfToken(csrfInput);
                let response = await sendVerification(csrfToken);
                if (response.status === 403) {
                    // A login in another tab can rotate Django's CSRF secret
                    // after this form was rendered. Refresh once and retry.
                    csrfToken = await refreshRegistrationCsrfToken(csrfInput);
                    response = await sendVerification(csrfToken);
                }
                let result;
                try {
                    result = await response.json();
                } catch (_error) {
                    if (response.status === 403) {
                        throw new Error(
                            "The registration security check was rejected. Reload the page and try again."
                        );
                    }
                    throw new Error(
                        "We couldn't read the sponsor verification response. Try again."
                    );
                }

                if (requestNumber !== sponsorLookupRequest ||
                    sponsorId !== sponsorIdField.value.trim()) {
                    return;
                }

                if (!response.ok) {
                    throw new Error(
                            result.error || "We couldn't verify this ID."
                    );
                }
                if (typeof result.confirmation !== "string" || !result.confirmation) {
                    throw new Error(
                        "The ID verification response was incomplete. Try again."
                    );
                }

                if (result.kind === "ordinary_sponsor" &&
                    typeof result.name === "string" && result.name &&
                    typeof result.registered_phone === "string" && result.registered_phone) {
                    const sponsorName = result.office_title
                        ? result.office_title + " · " + result.name
                        : result.name;
                    sponsorVerifyResult.textContent =
                        "Verified sponsor: " + sponsorName +
                        " · Registered phone: " + result.registered_phone;
                } else if (result.kind === "first_member_bootstrap") {
                    sponsorVerifyResult.textContent =
                        result.message || "Valid Diocese-issued first-member registration ID.";
                } else {
                    throw new Error("The ID verification response was incomplete. Try again.");
                }

                verifiedRegistrationId = sponsorId;
                if (confirmationField) confirmationField.value = result.confirmation;
                sponsorVerifyResult.classList.add("is-success");
            } catch (error) {
                if (requestNumber !== sponsorLookupRequest) return;
                sponsorVerifyResult.textContent =
                    error.message || "We couldn't verify this ID. Try again.";
                sponsorVerifyResult.classList.add("is-error");
            } finally {
                if (requestNumber === sponsorLookupRequest) {
                    sponsorVerifyButton.disabled =
                        !sponsorIdField.value.trim();
                }
            }
        });
    }

    phoneFieldIds.concat(nameFieldIds).forEach(function (id) {
        const field = document.getElementById(id);
        if (!field) return;

        field.addEventListener("input", function () {
            validateCustomField(field);
        });
        field.addEventListener("blur", function () {
            validateCustomField(field);
        });
        field.addEventListener("change", function () {
            validateCustomField(field);
        });
    });

    const navigations = sections.map(function (section, index) {
        const navigation = document.createElement("nav");
        navigation.className = "registration-step-navigation";
        navigation.setAttribute(
            "aria-label",
            "Navigation for section " + (index + 1)
        );

        const previous = document.createElement("button");
        previous.type = "button";
        previous.className =
            "registration-step-button registration-step-button-secondary";
        previous.textContent = "Previous";
        previous.hidden = index === 0;
        previous.addEventListener("click", function () {
            showSection(index - 1, true);
        });

        const next = document.createElement("button");
        next.type = "button";
        next.className =
            "registration-step-button registration-step-button-primary";
        next.textContent = "Next";
        next.hidden = index === sections.length - 1;
        next.addEventListener("click", function () {
            if (!validateSection(sections[index])) return;
            if (
                sponsorIdField &&
                sections[index].contains(sponsorIdField) &&
                verifiedRegistrationId !== sponsorIdField.value.trim()
            ) {
                if (sponsorVerifyResult) {
                    sponsorVerifyResult.textContent =
                        "Verify this official M.O.D. ID before continuing.";
                    sponsorVerifyResult.classList.add("is-error");
                }
                if (sponsorVerifyButton) {
                    sponsorVerifyButton.focus();
                    sponsorVerifyButton.scrollIntoView({
                        behavior: "smooth",
                        block: "center"
                    });
                }
                return;
            }
            if (index + 1 === 6) updateReview();
            showSection(index + 1, true);
        });

        if (index === sections.length - 1) {
            navigation.append(previous, submitButton);
        } else {
            navigation.append(previous, next);
        }
        section.after(navigation);

        return navigation;
    });

    // Final safety check: no invalid section may be submitted.
    form.addEventListener("submit", function (event) {
        for (let index = 0; index < sections.length; index += 1) {
            if (!validateSection(sections[index], false)) {
                event.preventDefault();

                // Reveal the invalid section before reporting/focusing its field.
                showSection(index, true);
                validateSection(sections[index], true);
                return;
            }
        }
        if (
            sponsorIdField &&
            (verifiedRegistrationId !== sponsorIdField.value.trim() ||
                !confirmationField || !confirmationField.value)
        ) {
            event.preventDefault();
            if (sponsorVerifyResult) {
                sponsorVerifyResult.textContent = "Verify this official M.O.D. ID before submitting.";
                sponsorVerifyResult.classList.add("is-error");
            }
            if (sponsorVerifyButton) sponsorVerifyButton.focus();
        }
    });

    let currentIndex = 0;

    function showSection(index, moveFocus) {
        if (index < 0 || index >= sections.length) return;

        currentIndex = index;

        sections.forEach(function (section, sectionIndex) {
            const active = sectionIndex === currentIndex;
            section.hidden = !active;
            section.setAttribute("aria-hidden", String(!active));

            const navigation = navigations[sectionIndex];
            navigation.hidden = !active;
            navigation.setAttribute("aria-hidden", String(!active));
        });

        const currentNumber = currentIndex + 1;
        progressText.textContent =
            "Step " + currentNumber + " of " + sections.length +
            " · " + (stepNames[currentIndex] || "Registration");
        progressTrack.setAttribute("aria-valuenow", String(currentNumber));
        progressFill.style.width =
            (currentNumber / sections.length * 100) + "%";

        submitButton.hidden = currentIndex !== sections.length - 1;
        stepButtons.forEach(function (button, index) {
            button.disabled = index >= currentIndex;
            button.classList.toggle("is-current", index === currentIndex);
            button.classList.toggle("is-complete", index < currentIndex);
            if (index === currentIndex) button.setAttribute("aria-current", "step");
            else button.removeAttribute("aria-current");
        });

        if (moveFocus) {
            const heading = sections[currentIndex].querySelector(
                ".registration-section-title"
            );

            if (heading) {
                if (!heading.hasAttribute("tabindex")) {
                    heading.setAttribute("tabindex", "-1");
                }
                heading.focus();
            }

            sections[currentIndex].scrollIntoView({
                behavior: "auto",
                block: "start"
            });
        }
    }

    /*
     * If the server returned form errors, open the section containing
     * the first field error instead of leaving that field hidden.
     */
    let initialIndex = 0;
    const firstErrorLink = form.querySelector(
        ".registration-error-summary a[href^='#']"
    );

    if (firstErrorLink) {
        const targetId = firstErrorLink.getAttribute("href").slice(1);
        let targetField = null;

        try {
            targetField = document.getElementById(
                decodeURIComponent(targetId)
            );
        } catch (error) {
            targetField = document.getElementById(targetId);
        }

        const errorSection = targetField
            ? targetField.closest(".registration-section")
            : null;

        if (errorSection) {
            const errorIndex = sections.indexOf(errorSection);
            if (errorIndex >= 0) initialIndex = errorIndex;
        }
    }

    showSection(initialIndex, false);

    if (firstErrorLink && initialIndex > 0) {
        const errorSection = sections[initialIndex];
        const targetId = firstErrorLink.getAttribute("href").slice(1);
        const targetField = document.getElementById(targetId);

        if (targetField && errorSection.contains(targetField)) {
            targetField.focus();
        }
    }
});
