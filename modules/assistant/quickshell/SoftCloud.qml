// The cloud without a graphics card: soft images that the software renderer
// moves, turns, scales and fades.
import QtQuick
import Quickshell.Io
import "Masks.js" as Masks

Item {
    id: cloud

    required property var colors
    required property Motion motion

    readonly property real body: 72
    readonly property real size: body * 2.56 * (0.84 + 0.16 * motion.presence + 0.17 * motion.level - 0.05 * motion.thinks)
    // The part of the images in the second color.
    readonly property real second: 0.22 * motion.thinks
    readonly property real light: 0.66 + 0.34 * motion.glow - 0.22 * motion.thinks
    readonly property real shade: 0.85 - 0.45 * motion.glow
    readonly property real pale: 0.58 + 0.42 * motion.glow - 0.14 * motion.thinks
    readonly property real turn: motion.turn
    readonly property real drift: motion.drift
    property var pictures: ({})

    function paint() {
        const masks = JSON.parse(file.text());
        const mix = (from, to, part) => ({
                    r: from.r + (to.r - from.r) * part,
                    g: from.g + (to.g - from.g) * part,
                    b: from.b + (to.b - from.b) * part
                });
        const [primary, secondary, surface] = ["primary", "secondary", "surface"].map(name => Qt.color(colors[name]));
        const next = {};
        for (const [end, tone, other] of [["A", primary, secondary], ["B", secondary, primary]]) {
            const dark = mix(surface, {
                r: tone.r * tone.r,
                g: tone.g * tone.g,
                b: tone.b * tone.b
            }, 0.82);
            const tints = {
                halo: mix(tone, other, 0.2),
                body: tone,
                shade: dark,
                deep: dark,
                pale: mix(tone, Qt.color("white"), 0.74),
                other
            };
            for (const name in tints)
                next[name + end] = Masks.tinted(masks[name], tints[name]);
        }

        pictures = next;
    }

    opacity: motion.presence * motion.presence * (3 - 2 * motion.presence)
    clip: true
    onColorsChanged: Qt.callLater(paint)
    Component.onCompleted: paint()

    FileView {
        id: file

        path: Qt.resolvedUrl("masks.json")
        blockLoading: true
    }

    component Soft: Image {
        required property string name
        property real dx: 0
        property real dy: 0

        x: (cloud.width - width) / 2 + dx
        y: (cloud.height - height) / 2 + dy
        width: cloud.size
        height: cloud.size
        visible: opacity > 0.004
        source: cloud.pictures[name] ?? ""
    }

    // One image in both colors, which fade into each other.
    component Pair: Item {
        id: pair

        required property string name
        property real first: 1 - cloud.second
        property real other: cloud.second
        property real strength: 1
        property real angle: 0
        property real dx: 0
        property real dy: 0
        property bool mirror: false
        property real across: cloud.size
        property real high: cloud.size

        anchors.fill: parent

        Soft {
            name: `${pair.name}A`
            opacity: pair.first * pair.strength
            rotation: pair.angle
            dx: pair.dx
            dy: pair.dy
            mirror: pair.mirror
            width: pair.across
            height: pair.high
        }

        Soft {
            name: `${pair.name}B`
            opacity: pair.other * pair.strength
            rotation: pair.angle
            dx: pair.dx
            dy: pair.dy
            mirror: pair.mirror
            width: pair.across
            height: pair.high
        }
    }

    Pair {
        name: "halo"
        strength: cloud.light
        across: cloud.body * 5.2
        high: cloud.height * 1.02
    }

    Pair {
        name: "body"
        // Two half transparent bodies would let the ground through.
        first: 1
        angle: cloud.drift * 12
    }

    Pair {
        name: "shade"
        strength: cloud.shade
        angle: 20 * Math.sin(cloud.drift * 1.1)
    }

    Pair {
        name: "deep"
        angle: -cloud.turn * 30
        dx: 6 * Math.sin(cloud.drift * 2.1)
        dy: 6 * Math.cos(cloud.drift * 1.7)
    }

    Pair {
        name: "other"
        first: 0.3 + 0.7 * cloud.motion.thinks
        other: 0.38 * cloud.second
        angle: 130 - cloud.turn * 52
        dx: 5 * Math.cos(cloud.drift * 1.9)
        dy: 5 * Math.sin(cloud.drift * 2.3)
    }

    Pair {
        name: "pale"
        strength: 0.22
        mirror: true
        angle: 70 - cloud.turn * 24
        dx: -9 * Math.sin(cloud.drift * 1.5)
        dy: 8 * Math.cos(cloud.drift * 1.3)
    }

    Pair {
        name: "pale"
        strength: cloud.pale
        angle: cloud.turn * 42
        dx: 8 * Math.cos(cloud.drift * 2.6)
        dy: 7 * Math.sin(cloud.drift * 2.2)
    }
}
