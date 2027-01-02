// The cloud on the graphics card: a ball of smoke in one shader.
import QtQuick

ShaderEffect {
    required property var colors
    required property Motion motion

    // The names of the uniforms in cloud.frag.
    property real body: 72
    property size size: Qt.size(width, height)
    property real presence: motion.presence
    property real thinks: motion.thinks
    property real level: motion.level
    property real glow: motion.glow
    property real turn: motion.turn
    property real drift: motion.drift
    property color primary: colors.primary
    property color secondary: colors.secondary
    property color surface: colors.surface

    // configuration.nix compiles it.
    fragmentShader: "cloud.frag.qsb"
}
