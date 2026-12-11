import test from "node:test";
import assert from "node:assert/strict";
import { getFaceMeasurements, LivenessSession } from "../../static/js/registration/passport-liveness.mjs";

const box = { x: 0.3, y: 0.2, width: 0.4, height: 0.5 };
const face = (overrides = {}) => ({
    faceCount: 1,
    positioned: true,
    eyeAspect: 0.3,
    yaw: 0,
    faceBox: box,
    ...overrides
});

test("liveness asks the applicant to blink once", () => {
    const session = new LivenessSession();
    assert.deepEqual(session.step(face(), 0), { state: "challenge", challenge: "blink" });
});

test("face measurements estimate head roll from the eye line", () => {
    const landmarks = Array.from({ length: 468 }, () => ({ x: 0.5, y: 0.5 }));
    landmarks[33] = { x: 0.4, y: 0.48 };
    landmarks[263] = { x: 0.6, y: 0.52 };
    landmarks[1] = { x: 0.5, y: 0.5 };
    for (const [outerA, innerA, upperA, upperB, lowerB, lowerA] of [
        [33, 160, 158, 133, 153, 144],
        [362, 385, 387, 263, 373, 380]
    ]) {
        landmarks[outerA] = { x: 0.4, y: 0.48 };
        landmarks[innerA] = { x: 0.43, y: 0.48 };
        landmarks[upperA] = { x: 0.45, y: 0.47 };
        landmarks[upperB] = { x: 0.47, y: 0.48 };
        landmarks[lowerB] = { x: 0.46, y: 0.49 };
        landmarks[lowerA] = { x: 0.42, y: 0.49 };
    }
    landmarks[263] = { x: 0.6, y: 0.52 };
    const measurements = getFaceMeasurements(landmarks);
    assert.ok(Math.abs(measurements.roll - Math.atan2(0.04, 0.2)) < 1e-12);
});

test("liveness waits for one visible face and doesn't consume timeout before then", () => {
    const session = new LivenessSession({ timeoutMs: 10 });
    assert.equal(session.step(face({ faceCount: 0 }), 0).state, "no-face");
    assert.equal(session.step(face({ faceCount: 2 }), 1).state, "multiple-faces");
    assert.equal(session.step(face(), 1000).state, "challenge");
    assert.equal(session.complete, false);
    assert.equal(session.step(face(), 1011).state, "timeout");
});

test("blink check does not wait for a positioning or centering check", () => {
    const session = new LivenessSession();
    const result = session.step({ faceCount: 1, eyeAspect: 0.3 }, 0);
    assert.equal(result.state, "challenge");
    assert.equal(session.startedAt, 0);
});

test("challenge timeout starts when the first face appears", () => {
    const session = new LivenessSession({ timeoutMs: 1000 });
    assert.equal(session.step(face({ faceCount: 0 }), 0).state, "no-face");
    assert.equal(session.step(face(), 100).state, "challenge");
    assert.equal(session.startedAt, 100);
    assert.equal(session.step(face(), session.startedAt + 1001).state, "timeout");
});

test("one clear open, closed and reopened blink passes liveness", () => {
    const session = new LivenessSession();
    session.step(face(), 0);
    session.step(face(), 100);
    session.step(face({ eyeAspect: 0.15 }), 200);
    session.step(face(), 279);
    assert.equal(session.complete, false);
    session.step(face(), 280);
    assert.equal(session.complete, true);
});

test("failed blink without reopening cannot pass", () => {
    const session = new LivenessSession();
    session.step(face(), 0);
    session.step(face(), 100);
    for (let i = 0; i < 8; i += 1) session.step(face({ eyeAspect: 0.15 }), 200 + i * 100);
    assert.equal(session.complete, false);
});

test("liveness passes after the required blink completes", () => {
    const session = new LivenessSession();
    session.step(face(), 0);
    session.step(face(), 100);
    session.step(face({ eyeAspect: 0.15 }), 200);
    session.step(face(), 300);
    assert.equal(session.complete, true);
});
