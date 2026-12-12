import test from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";

const template = await readFile(
    new URL("../../templates/registration/registration.html", import.meta.url),
    "utf8"
);
const formScript = await readFile(
    new URL("../../static/js/registration/registration-form.js", import.meta.url),
    "utf8"
);
const identityScript = await readFile(
    new URL("../../static/js/registration/signature-camera.js", import.meta.url),
    "utf8"
);

const stepStarts = Array.from(
    template.matchAll(/<section class="registration-section(?:\s[^\"]*)?"/g),
    (match) => match.index
);
const steps = stepStarts.map((start, index) =>
    template.slice(start, stepStarts[index + 1] ?? template.length)
);

test("registration is presented as eight steps with a dedicated medical slide", () => {
    assert.equal(steps.length, 8);
    for (const title of [
        "Personal Information",
        "Membership Classification",
        "Church &amp; Organisational Information",
        "Medical Information",
        "Profile Photograph",
        "Applicant Signature",
        "Review &amp; Confirmation",
        "Declaration &amp; Submission"
    ]) {
        assert.ok(template.includes(title), `missing step: ${title}`);
    }
    for (const field of [
        "form.last_name",
        "form.category",
        "form.deanery",
        "form.marital_status",
        "form.next_of_kin_name",
        "form.blood_group",
        "form.declaration_accepted"
    ]) {
        assert.ok(template.includes(field), `existing field disappeared: ${field}`);
    }
});

test("profile photograph and paper signature camera/crop are separate steps", () => {
    assert.match(steps[4], /id="passport-camera-video"/);
    assert.match(steps[4], /id="passport-capture-countdown"/);
    assert.match(steps[4], /id="passport-photo-data"/);
    assert.match(steps[5], /id="signature-camera-video"/);
    assert.match(steps[5], /id="signature-crop-editor"/);
    assert.match(steps[5], /id="signature-crop-confirm"/);
    assert.match(steps[5], /id="signature-crop-retake"/);
    assert.match(steps[5], /id="signature-review"/);
    assert.match(steps[5], /id="signature-confirm"/);
    assert.match(steps[5], /id="signature-image-upload"/);
    assert.match(steps[5], /id="id_signature_image"/);
    assert.doesNotMatch(steps[5], /registration-signature-pad/);
    assert.doesNotMatch(steps[0], /passport-camera-video|passport-photo-data/);
});

test("step navigation validates before advancing and refreshes review before showing it", () => {
    assert.match(formScript, /if \(!validateSection\(sections\[index\]\)\) return;/);
    assert.match(formScript, /if \(index \+ 1 === 6\) updateReview\(\);\s*showSection\(index \+ 1, true\);/);
    assert.match(formScript, /for \(let index = 0; index < sections\.length; index \+= 1\)/);
    assert.match(formScript, /field\.type === "hidden"[\s\S]*registration_id_confirmation/);
});

test("step indicators only navigate backward and photo validations remain in place", () => {
    assert.match(formScript, /if \(index < currentIndex\) showSection\(index, true\);/);
    assert.match(formScript, /button\.disabled = index >= currentIndex;/);
    assert.match(formScript, /photoInput && section\.contains\(photoInput\) && !photoInput\.value/);
    assert.match(formScript, /signatureInput &&[\s\S]*section\.contains\(signatureInput\)/);
});

test("signature confirmation uses a cropped camera or uploaded paper photograph", () => {
    assert.match(identityScript, /getUserMedia/);
    assert.match(identityScript, /exportSignatureCrop/);
    assert.match(identityScript, /loadUploadedPhotograph/);
    assert.match(identityScript, /No clear handwritten signature was found/);
    assert.match(identityScript, /input\.files = transfer\.files/);
    assert.match(identityScript, /signatureSection\.dataset\.signatureConfirmed = "true"/);
    assert.match(identityScript, /signature-confirm/);
});

test("medical information is an independent step and photo acceptance advances to signature", () => {
    assert.match(steps[3], /id="registration-medical-heading"/);
    for (const field of ["form.blood_group", "form.genotype", "form.height_cm", "form.weight_kg", "form.medical_conditions", "form.allergies_medications", "form.medical_evidence", "form.medical_confidentiality_acknowledged"]) {
        assert.match(steps[3], new RegExp(field.replaceAll(".", "\\.")));
    }
    assert.match(formScript, /passportAcceptButton\.addEventListener/);
    assert.match(formScript, /passportPhotoData\.value/);
});

test("Other relationship selections reveal a required detail field", () => {
    assert.match(template, /data-relationship-other-container/);
    assert.match(formScript, /select\.value === "Other"/);
    assert.match(formScript, /otherField\.required = isOther/);
});

test("required profile fields receive client-side trim and email validation", () => {
    for (const fieldId of [
        "id_sex",
        "id_email",
        "id_state_of_origin",
        "id_local_government_area",
        "id_village_town",
        "id_residential_address",
        "id_occupation"
    ]) {
        assert.ok(formScript.includes(fieldId), `missing frontend validation for ${fieldId}`);
    }
    assert.match(formScript, /field\.value\.trim\(\)/);
    assert.match(formScript, /Enter a valid email address/);
    assert.match(formScript, /localGovernmentArea\.disabled[\s\S]*return false/);
});
