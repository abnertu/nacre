// A button that Tab reaches, and that Enter and Space press.
import QtQuick

Rectangle {
    id: button

    required property string text
    required property var theme
    // The color name of the button.
    property string tone: "primary"
    // A button that is not ready keeps its place and its focus, and does nothing.
    property bool ready: true

    signal pressed

    implicitWidth: label.implicitWidth + 28
    implicitHeight: 34
    radius: 8 * theme.radius
    opacity: ready ? 1 : 0.4
    color: theme.tint(tone, activeFocus || area.containsMouse ? 0.4 : 0.18)
    border.width: activeFocus ? theme.strong(2) : theme.border
    border.color: activeFocus ? theme.colors.on_surface : theme.colors[tone]
    activeFocusOnTab: true
    Keys.onReturnPressed: event => press(event)
    Keys.onEnterPressed: event => press(event)
    Keys.onSpacePressed: event => press(event)

    // A key that stays down from the text field decides nothing.
    function press(event) {
        if (ready && !event.isAutoRepeat)
            pressed();
    }

    Text {
        id: label

        anchors.centerIn: parent
        textFormat: Text.PlainText
        font.pixelSize: 14
        color: button.theme.colors.on_surface
        text: button.text
    }

    MouseArea {
        id: area

        anchors.fill: parent
        enabled: button.ready
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: button.pressed()
    }
}
