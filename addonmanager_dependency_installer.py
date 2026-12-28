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

"""Class to manage installation of sets of Python dependencies."""

import os

# Audited: subprocess is used only for its types; commands run through the audited wrappers
# in addonmanager_utilities (added nosec B404)
import subprocess  # nosec B404
from typing import List

import addonmanager_freecad_interface as fci

# Get whatever version of PySide we can
try:
    from PySide import QtCore  # Use the FreeCAD wrapper
except ImportError:
    try:
        from PySide6 import QtCore  # Outside FreeCAD, try Qt6 first
    except ImportError:
        from PySide2 import QtCore  # Fall back to Qt5

import addonmanager_utilities as utils
from Addon import Addon
from addonmanager_installer import AddonInstaller, MacroInstaller

translate = fci.translate


class DependencyInstaller(QtCore.QObject):
    """Install Python dependencies using pip. Intended to be instantiated and then moved into a
    QThread: connect the run() function to the QThread's started() signal."""

    no_python_exe = QtCore.Signal()
    no_pip = QtCore.Signal(str)  # Attempted command
    failure = QtCore.Signal(str, str)  # Short message, detailed message
    finished = QtCore.Signal(bool)  # True if everything completed normally, otherwise false
    progress_message = QtCore.Signal(str)  # A human-readable line describing current activity

    def __init__(
        self,
        addons: List[Addon],
        python_requires: List[str],
        python_optional: List[str],
        location: os.PathLike = None,
    ):
        """Install the various types of dependencies that might be specified. If an optional
         dependency fails this is non-fatal, but other failures are considered fatal. If location
        is specified it overrides the FreeCAD user base directory setting: this is used mostly
        for testing purposes and shouldn't be set by normal code in most circumstances.
        """
        super().__init__()
        self.addons = addons
        self.python_requires = python_requires
        self.python_optional = python_optional
        self.location = location
        self.required_succeeded = False
        self.finished_successfully = False

    def run(self):
        """Normally not called directly, but rather connected to the worker thread's started
        signal."""
        try:
            if self.python_requires or self.python_optional:
                if self._verify_pip():
                    if not QtCore.QThread.currentThread().isInterruptionRequested():
                        self._install_python_packages()
            else:
                self.required_succeeded = True
            if not QtCore.QThread.currentThread().isInterruptionRequested():
                self._install_addons()
                self.finished_successfully = self.required_succeeded
        except RuntimeError as e:
            fci.Console.PrintError(str(e) + "\n")
        self.finished.emit(self.finished_successfully)

    def _install_python_packages(self):
        """Install required and optional Python dependencies using pip."""

        if self.location:
            vendor_path = os.path.join(self.location, "AdditionalPythonPackages")
        else:
            vendor_path = utils.get_pip_target_directory()
        if not os.path.exists(vendor_path):
            os.makedirs(vendor_path)

        self.required_succeeded = self._install_required(vendor_path)
        self._install_optional(vendor_path)

    def _verify_pip(self) -> bool:
        """Ensure that pip is working -- returns True if it is, or False if not. Also emits the
        no_pip signal if pip cannot execute."""
        try:
            proc = self._run_pip(["--version"])
            fci.Console.PrintLog(proc.stdout + "\n")
            if proc.returncode != 0:
                return False
        except subprocess.CalledProcessError as e:
            fci.Console.PrintError(utils.describe_subprocess_failure(e) + "\n")
            call = utils.create_pip_call([])
            self.no_pip.emit(" ".join(call))
            return False
        return True

    def _install_required(self, vendor_path: str) -> bool:
        """Install the required Python package dependencies. If any fail a failure
        signal is emitted and the function exits without proceeding with any additional
        installations."""
        for pymod in self.python_requires:
            if pymod.lower().startswith("pyside"):
                continue  # Do not attempt to install PySide, which must be part of FreeCAD already
            if QtCore.QThread.currentThread().isInterruptionRequested():
                return False
            self.progress_message.emit(
                translate("AddonsInstaller", "Installing Python package {}").format(pymod)
            )
            try:
                proc = self._run_pip(
                    [
                        "install",
                        "--progress-bar",
                        "off",
                        "--target",
                        vendor_path,
                        pymod,
                    ]
                )
                fci.Console.PrintLog(proc.stdout + "\n")
            except subprocess.CalledProcessError as e:
                self.failure.emit(
                    translate(
                        "AddonsInstaller",
                        "Installation of Python package {} failed",
                    ).format(pymod),
                    utils.describe_subprocess_failure(e),
                )
                return False
        return True

    def _install_optional(self, vendor_path: str):
        """Install the optional Python package dependencies. If any fail a message is printed to
        the console, but installation of the others continues."""
        for pymod in self.python_optional:
            if QtCore.QThread.currentThread().isInterruptionRequested():
                return
            self.progress_message.emit(
                translate("AddonsInstaller", "Installing Python package {}").format(pymod)
            )
            try:
                proc = self._run_pip(
                    [
                        "install",
                        "--progress-bar",
                        "off",
                        "--target",
                        vendor_path,
                        pymod,
                    ]
                )
                fci.Console.PrintLog(proc.stdout + "\n")
            except subprocess.CalledProcessError as e:
                fci.Console.PrintError(
                    translate("AddonsInstaller", "Installation of optional package failed")
                    + ":\n"
                    + utils.describe_subprocess_failure(e)
                    + "\n"
                )

    def _run_pip(self, args):
        final_args = utils.create_pip_call(args)
        return self._subprocess_wrapper(final_args)

    def _subprocess_wrapper(self, args) -> subprocess.CompletedProcess:
        """Run pip with no wall-clock timeout, forwarding each output line as a progress message.
        Wrapped in a single method so test code can mock it."""
        return utils.run_monitored_subprocess(args, line_callback=self.progress_message.emit)

    def _install_addons(self):
        for addon in self.addons:
            if QtCore.QThread.currentThread().isInterruptionRequested():
                return
            fci.Console.PrintMessage(
                translate("AddonsInstaller", "Installing required dependency {}").format(addon.name)
                + "\n"
            )
            if addon.macro is None:
                installer = AddonInstaller(addon)
            else:
                installer = MacroInstaller(addon)
            result = installer.run()  # Run in this thread, which should be off the GUI thread
            if not result:
                self.failure.emit(
                    translate("AddonsInstaller", "Installation of addon {} failed").format(
                        addon.name
                    ),
                    "",
                )
                return
