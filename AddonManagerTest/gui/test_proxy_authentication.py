# SPDX-License-Identifier: LGPL-2.1-or-later
# SPDX-FileCopyrightText: 2026 FreeCAD Project Association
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

"""Tests for the proxy login dialog shown by the NetworkManager class."""

import unittest
from unittest.mock import MagicMock, patch

from PySideWrapper import QtNetwork, QtWidgets

from AddonManagerTest.gui.gui_mocks import DialogInteractor
from NetworkManager import NetworkManager


class TestProxyAuthentication(unittest.TestCase):

    def setUp(self):
        freecad_patch = patch("NetworkManager.fci.FreeCAD", MagicMock())
        freecad_patch.start()
        self.addCleanup(freecad_patch.stop)
        self.proxy = QtNetwork.QNetworkProxy(
            QtNetwork.QNetworkProxy.HttpProxy, "proxy.example.com", 8080
        )
        self.authenticator = QtNetwork.QAuthenticator()

    def _log_in(self, button):
        """Run the login dialog, filling in credentials before clicking the button."""

        def fill_in_and_click(dialog):
            dialog.lineEditUsername.setText("some_user")
            dialog.lineEditPassword.setText("some_password")
            dialog.buttonBox.button(button).click()

        interactor = DialogInteractor("AddonManager_ProxyAuthenticationDialog", fill_in_and_click)
        NetworkManager._NetworkManager__authenticate_proxy(
            MagicMock(), self.proxy, self.authenticator
        )
        self.assertTrue(interactor.dialog_found)

    def test_ok_supplies_the_credentials(self):
        self._log_in(QtWidgets.QDialogButtonBox.Ok)

        self.assertEqual("some_user", self.authenticator.user())
        self.assertEqual("some_password", self.authenticator.password())

    def test_cancel_supplies_nothing(self):
        self._log_in(QtWidgets.QDialogButtonBox.Cancel)

        self.assertEqual("", self.authenticator.user())
        self.assertEqual("", self.authenticator.password())


if __name__ == "__main__":
    unittest.main()
