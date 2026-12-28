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

from PySideWrapper import QtGui, QtWidgets

from Widgets.addonmanager_widget_readme_browser import WidgetReadmeBrowser


class TestWidgetReadmeBrowser(unittest.TestCase):
    def setUp(self):
        self.window = QtWidgets.QDialog()
        self.window.setObjectName("Test Widget Readme Browser Window")
        self.pdv = WidgetReadmeBrowser(self.window)

    def tearDown(self):
        self.window.close()
        del self.window

    def test_instantiation(self):
        self.assertIsInstance(self.pdv, WidgetReadmeBrowser)

    def test_images_are_displayed(self):
        for markdown in (
            '<img src="a.png">',
            '<p align="center">\n<img src="a.png">\n</p>',
            "<table><tr><td><img src='a.png'></td></tr></table>\n\nAfter",
        ):
            with self.subTest(markdown=markdown):
                self.pdv.setMarkdown(markdown)
                self.assertIn("\N{OBJECT REPLACEMENT CHARACTER}", self.pdv.toPlainText())

    def test_code_is_unchanged(self):
        for markdown in (
            '```\n<img src="a.png">\n```',
            "Code:\n\n    text = '<img src=\"a.png\">'",
        ):
            with self.subTest(markdown=markdown):
                self.assertEqual(markdown, self.pdv._clean_markdown(markdown))

    def test_wide_image_is_scaled_to_fit(self):
        self.pdv.resize(400, 300)
        image = QtGui.QImage(1000, 10, QtGui.QImage.Format_RGB32)

        scaled = self.pdv._ensure_appropriate_width(image)

        self.assertAlmostEqual(388, scaled.width() / scaled.devicePixelRatio())
