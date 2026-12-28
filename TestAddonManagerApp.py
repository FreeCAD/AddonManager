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

import addonmanager_freecad_interface as fci
from AddonManagerTest.app.test_addon import TestAddon as AddonManagerTestAddon
from AddonManagerTest.app.test_dependency_installer import (
    TestDependencyInstaller as AddonManagerTestDependencyInstaller,
)
from AddonManagerTest.app.test_freecad_interface import TestConsole as AddonManagerTestConsole
from AddonManagerTest.app.test_freecad_interface import TestDataPaths as AddonManagerTestDataPaths
from AddonManagerTest.app.test_freecad_interface import TestParameters as AddonManagerTestParameters
from AddonManagerTest.app.test_git import TestGit as AddonManagerTestGit
from AddonManagerTest.app.test_installer import TestAddonInstaller as AddonManagerTestAddonInstaller
from AddonManagerTest.app.test_installer import TestMacroInstaller as AddonManagerTestMacroInstaller
from AddonManagerTest.app.test_macro import TestMacro as AddonManagerTestMacro
from AddonManagerTest.app.test_metadata import TestDependencyType as AddonManagerTestDependencyType
from AddonManagerTest.app.test_metadata import (
    TestMetadataAuxiliaryFunctions as AddonManagerTestMetadataAuxiliaryFunctions,
)
from AddonManagerTest.app.test_metadata import TestMetadataReader as AddonManagerTestMetadataReader
from AddonManagerTest.app.test_metadata import (
    TestMetadataReaderIntegration as AddonManagerTestMetadataReaderIntegration,
)
from AddonManagerTest.app.test_metadata import TestUrlType as AddonManagerTestUrlType
from AddonManagerTest.app.test_metadata import TestVersion as AddonManagerTestVersion
from AddonManagerTest.app.test_uninstaller import (
    TestAddonUninstaller as AddonManagerTestAddonUninstaller,
)
from AddonManagerTest.app.test_uninstaller import (
    TestMacroUninstaller as AddonManagerTestMacroUninstaller,
)

# Unit tests for the Addon Manager module
from AddonManagerTest.app.test_utilities import TestUtilities as AddonManagerTestUtilities


class TestListTerminator:
    pass


# Basic usage mostly to get static analyzers to stop complaining about unused imports
loaded_gui_tests = [
    AddonManagerTestUtilities,
    AddonManagerTestAddon,
    AddonManagerTestMacro,
    AddonManagerTestGit,
    AddonManagerTestAddonInstaller,
    AddonManagerTestMacroInstaller,
    AddonManagerTestDependencyInstaller,
    AddonManagerTestAddonUninstaller,
    AddonManagerTestMacroUninstaller,
    AddonManagerTestConsole,
    AddonManagerTestParameters,
    AddonManagerTestDataPaths,
    AddonManagerTestDependencyType,
    AddonManagerTestMetadataReader,
    AddonManagerTestMetadataReaderIntegration,
    AddonManagerTestUrlType,
    AddonManagerTestVersion,
    AddonManagerTestMetadataAuxiliaryFunctions,
    TestListTerminator,  # Needed to prevent the last test from running twice
]
for test in loaded_gui_tests:
    fci.Console.PrintLog(f"Loaded tests from {test.__name__}\n")
