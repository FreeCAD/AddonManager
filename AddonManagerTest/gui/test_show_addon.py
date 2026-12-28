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

import unittest
from unittest.mock import MagicMock, patch

import AddonManager
import addonmanager_freecad_interface as fci
from Addon import Addon
from package_list import PackageList, PackageListItemModel


class TestShowAddon(unittest.TestCase):

    def test_show_addon_launches_with_selection(self):
        self.addCleanup(fci.Preferences().set, "SelectedAddon", "")
        with patch("AddonManager.INSTANCE") as instance:
            AddonManager.show_addon("TestAddon")
        instance.Activated.assert_called_once_with()
        self.assertEqual("TestAddon", fci.Preferences().get("SelectedAddon"))

    def test_select_addon_acts_as_click_even_when_filtered_out(self):
        model = PackageListItemModel()
        model.clear()
        addon = Addon("TestAddon")
        model.append_item(Addon("OtherAddon"))
        model.append_item(addon)
        package_list = PackageList()
        package_list.setModel(model)
        package_list.item_filter.setFilterRegularExpression("OtherAddon")
        item_selected = MagicMock()
        package_list.itemSelected.connect(item_selected)

        package_list.select_addon("TestAddon")

        item_selected.assert_called_once_with(addon)
