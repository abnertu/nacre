// What both clouds draw: the weights of the states, a smooth level and two
// phases that go on with the time.
import QtQuick

FrameAnimation {
    id: motion

    // "listens", "thinks" or "" for a cloud that fades away.
    property string voice: ""
    // The loudness of the last block: its RMS, 0 to 1.
    property real loudness: 0

    property real presence: 0
    property real thinks: 0
    property real level: 0
    // A slower copy of the level: the light keeps a moment what the size gives back.
    property real glow: 0
    property real turn: 0
    property real drift: 0

    // Speech lies between -46 and -14 dB.
    function part(rms) {
        return rms <= 0 ? 0 : Math.max(0, Math.min(1, (20 * Math.log10(rms) + 46) / 32));
    }

    function advance(seconds) {
        const step = Math.min(seconds, 0.05);
        const near = (value, goal, time) => value + (goal - value) * (1 - Math.exp(-step / time));
        presence = near(presence, voice === "" ? 0 : 1, 0.15);
        if (voice !== "")
            thinks = near(thinks, voice === "thinks" ? 1 : 0, 0.28);

        const goal = voice === "listens" ? part(loudness) : 0;
        level = near(level, goal, goal > level ? 0.07 : 0.24);
        glow = near(glow, level, level > glow ? 0.12 : 0.5);
        turn += step * (0.22 + 0.38 * thinks);
        drift += step * (0.16 - 0.06 * thinks + 0.30 * glow);
    }

    running: voice !== "" || presence > 0.01
    onTriggered: advance(frameTime)
}
