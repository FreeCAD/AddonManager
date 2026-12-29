# SPDX-License-Identifier: LGPL-2.1-or-later
# SPDX-FileCopyrightText: 2025 FreeCAD Project Association
# SPDX-FileNotice: Part of the AddonManager.

################################################################################
#                                                                              #
#   This addon is free software: you can redistribute it and/or modify         #
#   it under the terms of the GNU Lesser General Public License as             #
#   published by the Free Software Foundation, either version 2.1              #
#   of the License, or (at your option) any later version.                     #
#                                                                              #
#   This addon is distributed in the hope that it will be useful,              #
#   but WITHOUT ANY WARRANTY; without even the implied warranty                #
#   of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.                    #
#   See the GNU Lesser General Public License for more details.                #
#                                                                              #
#   You should have received a copy of the GNU Lesser General Public           #
#   License along with this addon. If not, see https://www.gnu.org/licenses    #
#                                                                              #
################################################################################

import unittest
from unittest.mock import MagicMock

from PySideWrapper import QtCore, QtGui, QtWidgets
from Widgets.addonmanager_widget_addon_buttons import WidgetAddonButtons


class TestWidgetAddonButtons(unittest.TestCase):

    def test_instantiation(self):
        window = QtWidgets.QDialog()
        window.setObjectName("Test Widget Addon Buttons")
        _ = WidgetAddonButtons(window)

    def test_enter_on_back_button_does_not_install(self):
        window = QtWidgets.QDialog()
        window.setObjectName("Test Widget Addon Buttons")
        buttons = WidgetAddonButtons(window)
        back_clicked = MagicMock()
        install_clicked = MagicMock()
        buttons.back.clicked.connect(back_clicked)
        buttons.install.clicked.connect(install_clicked)
        window.show()
        self.addCleanup(window.close)
        buttons.back.setFocus()

        for event_type in (QtCore.QEvent.KeyPress, QtCore.QEvent.KeyRelease):
            event = QtGui.QKeyEvent(event_type, QtCore.Qt.Key_Return, QtCore.Qt.NoModifier)
            QtWidgets.QApplication.sendEvent(buttons.back, event)

        install_clicked.assert_not_called()
        back_clicked.assert_called_once()
