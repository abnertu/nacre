// The place of a view in its content. It shows that there is more to read.
import QtQuick

Rectangle {
    required property Flickable view
    required property var theme

    anchors.right: parent.right
    visible: view.visibleArea.heightRatio < 1
    y: view.visibleArea.yPosition * view.height
    width: 4
    height: Math.max(20, view.visibleArea.heightRatio * view.height)
    radius: 2
    color: theme.colors.outline
}
