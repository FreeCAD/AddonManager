# SPDX-License-Identifier: LGPL-2.1-or-later
# SPDX-FileCopyrightText: 2022 FreeCAD Project Association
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

from unittest import TestCase
from unittest.mock import patch

import addonmanager_freecad_interface as fci
from Addon import Addon
from addonmanager_update_all_gui import UpdateAllGUI, UpdateAllWorker
from AddonManagerTest.gui.gui_mocks import DialogInteractor, DialogWatcher
from PySideWrapper import QtCore, QtWidgets


class TestUpdateAllWorker(TestCase):

    def test_updates_start_when_every_addon_uses_git(self):
        addons = [Addon("Test 1"), Addon("Test 2")]
        for addon in addons:
            addon.prefer_git = True
        with patch("addonmanager_update_all_gui.NetworkManager.AM_NETWORK_MANAGER"):
            worker = UpdateAllWorker(addons)
            with patch.object(worker, "_process_next_update") as process_next_update:
                worker.run()

        process_next_update.assert_called_once_with()


class TestUpdateAllGUI(TestCase):

    def setUp(self):
        pass

    def tearDown(self):
        pass

    def test_run_shows_dialog(self):
        # Arrange
        addons = [Addon("Test 1"), Addon("Test 2"), Addon("Test 3")]
        update_all_gui = UpdateAllGUI(addons)
        dialog_watcher = DialogWatcher(
            "AddonManager_UpdateAllDialog",
            QtWidgets.QDialogButtonBox.Close,
        )

        # Act
        update_all_gui.run()
        while dialog_watcher.timer.isActive():
            QtCore.QCoreApplication.processEvents()

        # Assert
        self.assertTrue(dialog_watcher.dialog_found)

    def test_run_shows_dialog_with_no_addons(self):
        # Arrange
        update_all_gui = UpdateAllGUI([])
        dialog_watcher = DialogWatcher(
            "AddonManager_UpdateAllDialog",
            QtWidgets.QDialogButtonBox.Close,
        )

        # Act
        update_all_gui.run()
        while dialog_watcher.timer.isActive():
            QtCore.QCoreApplication.processEvents()

        # Assert
        self.assertTrue(dialog_watcher.dialog_found)

    @patch("addonmanager_update_all_gui.MissingDependencies")
    @patch("addonmanager_update_all_gui.UpdateAllGUI.proceed")
    def test_run_calls_proceed_with_no_missing_deps(self, mock_proceed, _mock_missing_deps):
        # Obviously this needs to be fixed for real, but with several real errors to deal with, just
        # getting the rest of the CI to work is higher priority. -chennes, 11/30/2025
        self.skipTest(
            "This test is segfaulting in the CI even though it runs locally without issue"
        )
        # Arrange
        addons = [Addon("Test 1"), Addon("Test 2"), Addon("Test 3")]
        update_all_gui = UpdateAllGUI(addons)

        def update_button_clicker(window):
            buttons = window.findChildren(QtWidgets.QPushButton)
            for button in buttons:
                if button.text() == fci.translate("AddonsInstaller", "Update Selected Addons"):
                    button.click()
                    return

        dialog_interactor = DialogInteractor("AddonManager_UpdateAllDialog", update_button_clicker)

        # Act
        update_all_gui.run()
        while dialog_interactor.timer.isActive():
            QtCore.QCoreApplication.processEvents()

        # Assert
        mock_proceed.assert_called_once()
