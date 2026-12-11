import test from "node:test";
import assert from "node:assert/strict";
import {
    AutoCaptureCountdown,
    CAPTURE_STABILITY_MS,
    canInitializeAutoCapture,
    initializeAutoCaptureCountdown,
    isGlassesDetected,
    isCaptureEligible
} from "../../static/js/registration/passport-capture.mjs";

const eligible = {
    faceCount: 1,
    positioned: true,
    livenessPassed: true,
    facingForward: true,
    glassesCheckPassed: true,
    glassesDetected: false,
    lightingAdequate: true,
    stableForMs: CAPTURE_STABILITY_MS,
    captureInProgress: false
};

test("capture is ineligible until every check passes", () => {
    assert.equal(isCaptureEligible({ ...eligible, livenessPassed: false }), false);
    assert.equal(isCaptureEligible({ ...eligible, faceCount: 0 }), false);
    assert.equal(isCaptureEligible({ ...eligible, faceCount: 2 }), false);
    assert.equal(isCaptureEligible({ ...eligible, positioned: false }), false);
    assert.equal(isCaptureEligible({ ...eligible, facingForward: false }), false);
    assert.equal(isCaptureEligible({ ...eligible, glassesCheckPassed: false }), false);
    assert.equal(isCaptureEligible({ ...eligible, lightingAdequate: false }), false);
    assert.equal(isCaptureEligible({ ...eligible, stableForMs: CAPTURE_STABILITY_MS - 1 }), false);
    assert.equal(isCaptureEligible({ ...eligible, captureInProgress: true }), false);
    assert.equal(isCaptureEligible(eligible), true);
});

test("eyeglasses detector recognizes glasses only when a face is visible", () => {
    assert.equal(isGlassesDetected({ faceDetected: true, glasses: true }), true);
    assert.equal(isGlassesDetected({ faceDetected: true, glasses: false }), false);
    assert.equal(isGlassesDetected({ faceDetected: false, glasses: true }), false);
});

test("detected glasses continue to fail the photo eligibility validation", () => {
    assert.equal(isCaptureEligible({ ...eligible, glassesDetected: true }), false);
    assert.equal(isCaptureEligible({ ...eligible, glassesCheckPassed: false }), false);
});

test("capture becomes eligible after glasses are removed", () => {
    assert.equal(isCaptureEligible({ ...eligible, glassesDetected: false }), true);
});

test("liveness failure prevents automatic countdown initialization", () => {
    const countdown = new AutoCaptureCountdown();
    assert.equal(initializeAutoCaptureCountdown(countdown, {
        livenessPassed: false,
        glassesCheckPassed: true,
        glassesDetected: false
    }, 0), false);
    assert.deepEqual(countdown.update(0), { state: "idle" });
});

test("eyeglasses failure prevents automatic countdown initialization", () => {
    const countdown = new AutoCaptureCountdown();
    assert.equal(canInitializeAutoCapture({
        livenessPassed: true,
        glassesCheckPassed: false,
        glassesDetected: false
    }), false);
    assert.equal(initializeAutoCaptureCountdown(countdown, {
        livenessPassed: true,
        glassesCheckPassed: true,
        glassesDetected: true
    }, 0), false);
    assert.deepEqual(countdown.update(0), { state: "idle" });
});

test("passing liveness and eyeglasses checks starts one five-second countdown", () => {
    const countdown = new AutoCaptureCountdown();
    const checks = {
        livenessPassed: true,
        glassesCheckPassed: true,
        glassesDetected: false
    };
    assert.equal(initializeAutoCaptureCountdown(countdown, checks, 0), true);
    assert.equal(initializeAutoCaptureCountdown(countdown, checks, 1000), false);
    assert.deepEqual(countdown.update(0), { state: "countdown", seconds: 5 });
    assert.deepEqual(countdown.update(1000), { state: "countdown", seconds: 4 });
    assert.deepEqual(countdown.update(2000), { state: "countdown", seconds: 3 });
    assert.deepEqual(countdown.update(3000), { state: "countdown", seconds: 2 });
    assert.deepEqual(countdown.update(4000), { state: "countdown", seconds: 1 });
    assert.deepEqual(countdown.update(5000), { state: "capture", seconds: 0 });
    assert.deepEqual(countdown.update(6000), { state: "fired" });
});

test("positioning validation does not interrupt an initialized auto-capture countdown", () => {
    const countdown = new AutoCaptureCountdown();
    initializeAutoCaptureCountdown(countdown, {
        livenessPassed: true,
        glassesCheckPassed: true,
        glassesDetected: false
    }, 0);
    assert.equal(isCaptureEligible({ ...eligible, positioned: false }), false);
    assert.deepEqual(countdown.update(4999), { state: "countdown", seconds: 1 });
    assert.deepEqual(countdown.update(5000), { state: "capture", seconds: 0 });
});

test("camera close or retake clears the countdown", () => {
    const countdown = new AutoCaptureCountdown();
    countdown.start(0);
    assert.deepEqual(countdown.update(1000), { state: "countdown", seconds: 4 });
    countdown.cancel();
    assert.deepEqual(countdown.update(2000), { state: "idle" });
    countdown.start(3000);
    assert.deepEqual(countdown.update(3000), { state: "countdown", seconds: 5 });
});

test("camera validation still requires stable framing and no capture in progress", () => {
    const checks = { ...eligible, stableForMs: CAPTURE_STABILITY_MS - 10 };
    assert.equal(isCaptureEligible(checks), false);
    checks.stableForMs = CAPTURE_STABILITY_MS;
    assert.equal(isCaptureEligible(checks), true);
    checks.captureInProgress = true;
    assert.equal(isCaptureEligible(checks), false);
});
