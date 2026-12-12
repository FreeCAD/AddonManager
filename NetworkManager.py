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

"""
#############################################################################
#
# ABOUT NETWORK MANAGER
#
# A wrapper around QNetworkAccessManager providing proxy-handling
# capabilities, and simplified access to submitting requests from any
# application thread.
#
#
# USAGE
#
# Once imported, this file provides access to a global object called
# AM_NETWORK_MANAGER. This is a QObject running on the main thread, but
# designed to be interacted with from any other application thread. It
# provides two principal methods: submit_unmonitored_get() and
# submit_monitored_get(). Use the unmonitored version for small amounts of
# data (suitable for caching in RAM, and without a need to show a progress
# bar during download), and the monitored version for larger amounts of data.
# Both functions take a URL, and return an integer index. That index allows
# tracking of the completed request by attaching to the signals completed(),
# progress_made(), and progress_complete(). All three provide, as the first
# argument to the signal, the index of the request the signal refers to.
# Code attached to those signals should filter them to look for the indices
# of the requests they care about. Requests may complete in any order.
#
# A secondary blocking interface is also provided, for very short network
# accesses: the blocking_get() function blocks until the network transmission
# is complete, directly returning a QByteArray object with the received data.
# Do not run on the main GUI thread: a request made there can only be launched
# once control returns to the event loop, so blocking there would deadlock, and
# is refused.
"""

import threading
import os
import queue
import itertools
import tempfile
import time
from typing import Dict, List, Optional, Set

import addonmanager_freecad_interface as fci
from addonmanager_preferences_migrations import migrate_proxy_settings_2025

from PySideWrapper import QtCore, QtGui, QtNetwork, QtWidgets

translate = fci.translate


# This is the global instance of the NetworkManager that outside code
# should access
AM_NETWORK_MANAGER = None

# Added in Qt 5.15
if hasattr(QtNetwork.QNetworkRequest, "DefaultTransferTimeoutConstant"):
    timeoutConstant = QtNetwork.QNetworkRequest.DefaultTransferTimeoutConstant
    if hasattr(timeoutConstant, "value"):
        # Qt 6 changed the timeout constant to have a 'value' attribute.
        # The function setTransferTimeout does not accept
        # DefaultTransferTimeoutConstant of type
        # QtNetwork.QNetworkRequest.TransferTimeoutConstant any
        # longer but only an int.
        default_timeout = timeoutConstant.value
    else:
        # In Qt 5.15 we can use the timeoutConstant as is.
        default_timeout = timeoutConstant
else:
    default_timeout = 30000


class QueueItem:
    """A container for information about an item in the network queue."""

    def __init__(
        self,
        index: int,
        request: QtNetwork.QNetworkRequest,
        track_progress: bool,
        operation: QtNetwork.QNetworkAccessManager.Operation = QtNetwork.QNetworkAccessManager.GetOperation,
    ):
        self.index = index
        self.request = request
        self.original_url = request.url()
        self.track_progress = track_progress
        self.operation = operation


class NetworkManager(QtCore.QObject):
    """A single global instance of NetworkManager is instantiated and stored as
    AM_NETWORK_MANAGER. Outside threads should send GET requests to this class by
    calling the submit_unmonitored_request() or submit_monitored_request() function,
    as needed. See the documentation of those functions for details."""

    # Connect to complete for requests with no progress monitoring (e.g. small amounts of data)
    completed = QtCore.Signal(
        int, int, QtCore.QByteArray
    )  # Index, http response code, received data (if any)

    content_length = QtCore.Signal(int, int, int)

    # Connect to progress_made and progress_complete for large amounts of data, which get buffered into a temp file
    # That temp file should be deleted when your code is done with it
    progress_made = QtCore.Signal(int, int, int)  # Index, bytes read, total bytes (may be None)

    progress_complete = QtCore.Signal(int, int, os.PathLike)  # Index, http response code, filename

    __request_queued = QtCore.Signal()
    __abort_requested = QtCore.Signal(int)
    __abort_all_requested = QtCore.Signal()

    def __init__(self):
        super().__init__()

        self.counting_iterator = itertools.count()
        self.queue = queue.Queue()
        self.__last_started_index = 0
        self.__abort_when_found: List[int] = []
        self.replies: Dict[int, QtNetwork.QNetworkReply] = {}
        self.file_buffers = {}

        # We support an arbitrary number of threads using synchronous GET calls:
        self.synchronous_lock = threading.Lock()
        self.synchronous_complete: Dict[int, threading.Event] = {}
        self.synchronous_result_data: Dict[int, QtCore.QByteArray] = {}
        self.synchronous_quiet: Set[int] = set()  # Indices whose failures are not reported

        # Only one size request at a time:
        self.download_size_lock = threading.Lock()

        # Make sure we exit nicely on quit
        if QtCore.QCoreApplication.instance() is not None:
            QtCore.QCoreApplication.instance().aboutToQuit.connect(self.__aboutToQuit)

        # Create the QNAM on this thread:
        self.QNAM = QtNetwork.QNetworkAccessManager()
        self.QNAM.proxyAuthenticationRequired.connect(self.__authenticate_proxy)
        self.QNAM.authenticationRequired.connect(self.__authenticate_resource)
        self.QNAM.setRedirectPolicy(QtNetwork.QNetworkRequest.ManualRedirectPolicy)

        qnam_cache = QtCore.QStandardPaths.writableLocation(QtCore.QStandardPaths.CacheLocation)
        os.makedirs(qnam_cache, exist_ok=True)
        self.diskCache = QtNetwork.QNetworkDiskCache()
        self.diskCache.setCacheDirectory(qnam_cache)
        self.QNAM.setCache(self.diskCache)

        self.monitored_connections: List[int] = []
        self._setup_proxy()

        # A helper connection for our blocking interface
        self.completed.connect(self.__complete_synchronous_request)

        queued = QtCore.Qt.ConnectionType.QueuedConnection
        self.__request_queued.connect(self.__setup_network_request, queued)
        self.__abort_requested.connect(self._abort_request, queued)
        self.__abort_all_requested.connect(self._abort_all_requests, queued)

        self._move_to_application_thread()

    def _move_to_application_thread(self):
        """Put this object, and the QNetworkAccessManager it owns, on the thread running the
        application. Whichever thread asks for the manager first is the one that constructs it,
        and that may be a worker (which would later die)."""
        application = QtCore.QCoreApplication.instance()
        if application is None or self.thread() == application.thread():
            return
        fci.Console.PrintWarning(
            translate(
                "AddonsInstaller",
                "The Addon Manager network manager was created on a worker thread: moving it to"
                " the main thread",
            )
            + "\n"
        )
        if self.diskCache.parent() is None:
            self.diskCache.moveToThread(application.thread())
        self.QNAM.moveToThread(application.thread())
        self.moveToThread(application.thread())

    def _on_owning_thread(self) -> bool:
        """Whether the caller is running on the thread that owns the QNetworkAccessManager."""
        return QtCore.QThread.currentThread() == self.thread()

    def _refuse_blocking_request(self) -> bool:
        """Whether a blocking request has to be turned away. One made on the owning thread stops
        that thread from ever launching it, so it would wait forever."""
        if not self._on_owning_thread():
            return False
        fci.Console.PrintError(
            translate(
                "AddonsInstaller",
                "Addon Manager internal error: a blocking network request was made on the thread"
                " that owns the network manager, where it could never complete. The request was"
                " refused.",
            )
            + "\n"
        )
        return True

    def _setup_proxy(self):
        """Set up the proxy based on user preferences or prompts on command line"""

        # Set up the proxy, if necessary:
        if fci.FreeCAD:
            migrate_proxy_settings_2025()
            proxy_type = fci.Preferences().get("proxy_type")
            proxy_host = fci.Preferences().get("proxy_host")
            proxy_port = fci.Preferences().get("proxy_port")
        else:
            proxy_type, proxy_host, proxy_port = self._setup_proxy_standalone()

        if proxy_type == "none":
            pass
        elif proxy_type == "system":
            query = QtNetwork.QNetworkProxyQuery(QtCore.QUrl("https://github.com/FreeCAD/FreeCAD"))
            proxy = QtNetwork.QNetworkProxyFactory.systemProxyForQuery(query)
            if proxy and proxy[0]:
                self.QNAM.setProxy(proxy[0])  # This may still be QNetworkProxy.NoProxy
        elif proxy_type == "custom":
            try:
                fci.Console.PrintMessage(f"Using proxy {proxy_host}:{proxy_port} \n")
                proxy = QtNetwork.QNetworkProxy(
                    QtNetwork.QNetworkProxy.HttpProxy, proxy_host, proxy_port
                )
                self.QNAM.setProxy(proxy)
            except Exception as e:
                fci.Console.PrintError(f"Error setting up proxy: {e}\n")

    def _setup_proxy_standalone(self):
        """If we are NOT running inside FreeCAD, prompt the user for proxy information"""
        print("Please select a proxy type:")
        print("1) No proxy")
        print("2) Use system proxy settings")
        print("3) Custom proxy settings")
        result = input("Choice: ")
        if result == "1":
            return "none", "", ""
        elif result == "2":
            return "system", "", ""
        elif result == "3":
            host = input("Enter proxy host: ")
            port = int(input("Enter proxy port: "))
        else:
            print("Defaulting to system proxy settings")
            return "system", "", ""
        return "custom", host, port

    def __aboutToQuit(self):
        """Called when the application is about to quit. Not currently used."""

    @QtCore.Slot()
    def __setup_network_request(self):
        """Get the next request off the queue and launch it. Runs on the thread that owns the
        QNetworkAccessManager, whichever thread queued the request."""
        try:
            item = self.queue.get_nowait()
            if item:
                if item.index in self.__abort_when_found:
                    self.__abort_when_found.remove(item.index)
                    return  # Do not do anything with this item, it's been aborted...
                if item.track_progress:
                    self.monitored_connections.append(item.index)
                self.__launch_request(item.index, item.request, item.operation)
        except queue.Empty:
            # Once the queue is empty, there's nothing left to do for now
            pass

    def __launch_request(
        self,
        index: int,
        request: QtNetwork.QNetworkRequest,
        operation: QtNetwork.QNetworkAccessManager.Operation,
    ) -> None:
        """Given a network request, ask the QNetworkAccessManager to begin processing it."""
        if operation == QtNetwork.QNetworkAccessManager.GetOperation:
            reply = self.QNAM.get(request)
        elif operation == QtNetwork.QNetworkAccessManager.HeadOperation:
            reply = self.QNAM.head(request)
        else:
            raise NotImplementedError(f"Unknown operation {operation.name}")
        self.replies[index] = reply

        self.__last_started_index = index
        reply.finished.connect(self.__reply_finished)
        reply.sslErrors.connect(self.__on_ssl_error)
        if index in self.monitored_connections:
            reply.readyRead.connect(self.__ready_to_read)
            reply.downloadProgress.connect(self.__download_progress)

    def query_download_size(self, url: str, timeout_ms: int = default_timeout):
        """A query to get the download size in the 'Content-Length' header, or zero if the server
        doesn't support it. Connect to the download_size signal to get the result when it arrives.
        """
        with self.download_size_lock:
            current_index = next(self.counting_iterator)  # A thread-safe counter
            item = QueueItem(
                current_index,
                self.__create_get_request(url, timeout_ms, disable_cache=True),
                track_progress=False,
                operation=QtNetwork.QNetworkAccessManager.HeadOperation,
            )
            self.queue.put(item)
            self.__request_queued.emit()
            return current_index

    def submit_unmonitored_get(
        self, url: str, timeout_ms: int = default_timeout, disable_cache: bool = False
    ) -> int:
        """Adds this request to the queue, and returns an index that can be used by calling code
        in conjunction with the completed() signal to handle the results of the call. All data is
        kept in memory, and the completed() call includes a direct handle to the bytes returned. It
        is not called until the data transfer has finished and the connection is closed."""

        current_index = next(self.counting_iterator)  # A thread-safe counter
        # Use a queue because the QNAM may only be used from the thread that owns it
        self.queue.put(
            QueueItem(
                current_index,
                self.__create_get_request(url, timeout_ms, disable_cache),
                track_progress=False,
            )
        )
        self.__request_queued.emit()
        return current_index

    def submit_monitored_get(
        self, url: str, timeout_ms: int = default_timeout, disable_cache: bool = False
    ) -> int:
        """Adds this request to the queue, and returns an index that can be used by calling code
        in conjunction with the progress_made() and progress_completed() signals to handle the
        results of the call. All data is cached to disk, and progress is reported periodically
        as the underlying QNetworkReply reports its progress. The progress_completed() signal
        contains a path to a temporary file with the stored data. Calling code should delete this
        file when done with it (or move it into its final place, etc.)."""

        current_index = next(self.counting_iterator)  # A thread-safe counter
        # Use a queue because the QNAM may only be used from the thread that owns it
        self.queue.put(
            QueueItem(
                current_index,
                self.__create_get_request(url, timeout_ms, disable_cache),
                track_progress=True,
            )
        )
        self.__request_queued.emit()
        return current_index

    def blocking_get_with_retries(
        self,
        url: str,
        timeout_ms: int = default_timeout,
        max_attempts: int = 3,
        delay_ms: int = 1000,
        disable_cache: bool = False,
        quiet: bool = False,
    ):
        """Submits a GET request to the QNetworkAccessManager and blocks until it is complete. Do
        not use on the main GUI thread, it will prevent any event processing while it blocks.
        :url: The URL to fetch
        :timeout_ms: The timeout in milliseconds
        :max_attempts: The number of attempts to make if the request fails
        :delay_ms: The delay between attempts in milliseconds
        :quiet: Do not report a failed request to the user: the file is allowed to be missing
        :returns: The response data, or None if the request failed after max_attempts attempts.
        """
        if max_attempts < 1:
            raise ValueError("max_attempts must be greater than 0")
        if timeout_ms < 1:
            raise ValueError("timeout_ms must be greater than 0")
        if self._refuse_blocking_request():
            return None
        attempt = 0
        while True:
            attempt += 1
            p = self.blocking_get(url, timeout_ms, disable_cache, quiet)
            if p is not None or attempt >= max_attempts:
                return p
            if QtCore.QThread.currentThread().isInterruptionRequested():
                return None
            if not quiet:
                fci.Console.PrintWarning(
                    f"Failed to get {url}, retrying in {delay_ms}ms… (attempt {attempt} of {max_attempts})\n"
                )
            time.sleep(delay_ms / 1000)

    def blocking_get(
        self,
        url: str,
        timeout_ms: int = default_timeout,
        disable_cache: bool = False,
        quiet: bool = False,
    ) -> Optional[QtCore.QByteArray]:
        """Submits a GET request to the QNetworkAccessManager and blocks until it is complete. Do
        not use on the main GUI thread, it will prevent any event processing while it blocks.
        :url: The URL to fetch
        :timeout_ms: The timeout in milliseconds
        :quiet: Do not report a failed request to the user: the file is allowed to be missing
        :returns: The response data, or None if the request failed after max_attempts attempts.
        """
        if self._refuse_blocking_request():
            return None

        current_index = next(self.counting_iterator)  # A thread-safe counter
        completion = threading.Event()
        with self.synchronous_lock:
            self.synchronous_complete[current_index] = completion
            if quiet:
                self.synchronous_quiet.add(current_index)

        self.queue.put(
            QueueItem(
                current_index,
                self.__create_get_request(url, timeout_ms, disable_cache),
                track_progress=False,
            )
        )
        self.__request_queued.emit()
        while not completion.wait(0.1):
            if QtCore.QThread.currentThread().isInterruptionRequested():
                return None

        with self.synchronous_lock:
            self.synchronous_complete.pop(current_index)
            self.synchronous_quiet.discard(current_index)
            if current_index in self.synchronous_result_data:
                return self.synchronous_result_data.pop(current_index)
            return None

    def __complete_synchronous_request(
        self, index: int, code: int, data: QtCore.QByteArray
    ) -> None:
        """Slot for the completed signal. The signal is shared with the asynchronous interface and
        cannot carry the quiet flag, which applies to a single request, so it is looked up here."""
        with self.synchronous_lock:
            quiet = index in self.synchronous_quiet
        self.__synchronous_process_completion(index, code, data, quiet)

    def __synchronous_process_completion(
        self, index: int, code: int, data: QtCore.QByteArray, quiet: bool = False
    ) -> None:
        """Check the return status of a completed process, and handle its returned data (if
        any). When quiet is set, a failed request is not reported to the user: the caller has
        asked for a file that it knows may not exist."""
        with self.synchronous_lock:
            if index in self.synchronous_complete:
                if code == 200:
                    self.synchronous_result_data[index] = data
                elif not quiet:
                    fci.Console.PrintWarning(
                        translate(
                            "AddonsInstaller",
                            "Addon Manager: Unexpected {} response from server",
                        ).format(code)
                        + "\n"
                    )
                self.synchronous_complete[index].set()

    @staticmethod
    def __create_get_request(
        url: str, timeout_ms: int, disable_cache: bool
    ) -> QtNetwork.QNetworkRequest:
        """Construct a network request to a given URL"""
        request = QtNetwork.QNetworkRequest(QtCore.QUrl(url))
        request.setAttribute(
            QtNetwork.QNetworkRequest.RedirectPolicyAttribute,
            QtNetwork.QNetworkRequest.ManualRedirectPolicy,
        )
        if disable_cache:
            request.setAttribute(QtNetwork.QNetworkRequest.CacheSaveControlAttribute, False)
            request.setAttribute(
                QtNetwork.QNetworkRequest.CacheLoadControlAttribute,
                QtNetwork.QNetworkRequest.AlwaysNetwork,
            )
        else:
            request.setAttribute(QtNetwork.QNetworkRequest.CacheSaveControlAttribute, True)
            request.setAttribute(
                QtNetwork.QNetworkRequest.CacheLoadControlAttribute,
                QtNetwork.QNetworkRequest.PreferNetwork,
            )
        if hasattr(request, "setTransferTimeout"):
            # Added in Qt 5.15
            # In Qt 5, the function setTransferTimeout seems to accept
            # DefaultTransferTimeoutConstant of type
            # PySide2.QtNetwork.QNetworkRequest.TransferTimeoutConstant,
            # whereas in Qt 6, the function seems to only accept an
            # integer.
            request.setTransferTimeout(timeout_ms)
        request.setRawHeader(b"User-Agent", b"FreeCAD AddonManager/1.0")
        return request

    def abort_all(self):
        """Abort ALL network calls in progress, including clearing the queue"""
        if self._on_owning_thread():
            self._abort_all_requests()
        else:
            self.__abort_all_requested.emit()

    @QtCore.Slot()
    def _abort_all_requests(self):
        for reply in self.replies.values():
            if reply.isRunning():
                reply.abort()
        while True:
            try:
                self.queue.get_nowait()
                self.queue.task_done()
            except queue.Empty:
                break

    def abort(self, index: int):
        """Abort a specific request"""
        if self._on_owning_thread():
            self._abort_request(index)
        else:
            self.__abort_requested.emit(index)

    @QtCore.Slot(int)
    def _abort_request(self, index: int):
        if index in self.replies and self.replies[index].isRunning():
            self.replies[index].abort()
        elif index < self.__last_started_index:
            # It's still in the queue. Mark it for later destruction.
            self.__abort_when_found.append(index)

    def __authenticate_proxy(
        self,
        reply: QtNetwork.QNetworkProxy,
        authenticator: QtNetwork.QAuthenticator,
    ):
        """If proxy authentication is required, attempt to authenticate. If the GUI is running this displays
        a window asking for credentials. If the GUI is not running, it prompts on the command line.
        """
        if fci.FreeCAD and fci.GuiUp:
            proxy_authentication = fci.loadUi(
                os.path.join(os.path.dirname(__file__), "proxy_authentication.ui")
            )
            proxy_authentication.setObjectName("AddonManager_ProxyAuthenticationDialog")
            # Show the right labels, etc.
            proxy_authentication.labelProxyAddress.setText(f"{reply.hostName()}:{reply.port()}")
            if authenticator.realm():
                proxy_authentication.labelProxyRealm.setText(authenticator.realm())
            else:
                proxy_authentication.labelProxyRealm.hide()
                proxy_authentication.labelRealmCaption.hide()

            eye_icon = QtGui.QIcon.fromTheme(
                "view-visible",
                QtGui.QIcon(
                    os.path.join(os.path.dirname(__file__), "Resources", "icons", "eye.svg")
                ),
            )

            eye_off_icon = QtGui.QIcon.fromTheme(
                "view-hidden",
                QtGui.QIcon(
                    os.path.join(os.path.dirname(__file__), "Resources", "icons", "eye_off.svg")
                ),
            )

            toggle_password_action = proxy_authentication.lineEditPassword.addAction(
                eye_icon,
                QtWidgets.QLineEdit.ActionPosition.TrailingPosition,
            )
            toggle_password_action.setCheckable(True)
            toggle_password_action.setToolTip(translate("AddonsInstaller", "Show password"))

            def toggle_password_visibility(checked: bool):
                if checked:
                    proxy_authentication.lineEditPassword.setEchoMode(
                        QtWidgets.QLineEdit.EchoMode.Normal
                    )
                    toggle_password_action.setIcon(eye_off_icon)
                    toggle_password_action.setToolTip(
                        translate("AddonsInstaller", "Hide password")
                    )
                else:
                    proxy_authentication.lineEditPassword.setEchoMode(
                        QtWidgets.QLineEdit.EchoMode.Password
                    )
                    toggle_password_action.setIcon(eye_icon)
                    toggle_password_action.setToolTip(
                        translate("AddonsInstaller", "Show password")
                    )

            toggle_password_action.toggled.connect(toggle_password_visibility)

            result = proxy_authentication.exec()
            if result == QtWidgets.QDialogButtonBox.Ok:
                authenticator.setUser(proxy_authentication.lineEditUsername.text())
                authenticator.setPassword(proxy_authentication.lineEditPassword.text())

    def __authenticate_resource(
        self,
        _reply: QtNetwork.QNetworkReply,
        _authenticator: QtNetwork.QAuthenticator,
    ):
        """Unused."""

    def __on_ssl_error(self, reply: str, errors: List[str] = None):
        """Called when an SSL error occurs: prints the error information."""
        fci.Console.PrintWarning(
            translate("AddonsInstaller", "Error with encrypted connection") + "\n:"
        )
        fci.Console.PrintWarning(reply)
        if errors is not None:
            for error in errors:
                fci.Console.PrintWarning(error)

    def __download_progress(self, bytesReceived: int, bytesTotal: int) -> None:
        """Monitors download progress and emits a progress_made signal"""
        sender = self.sender()
        if not sender:
            return
        for index, reply in self.replies.items():
            if reply == sender:
                self.progress_made.emit(index, bytesReceived, bytesTotal)
                return

    def __ready_to_read(self) -> None:
        """Called when data is available, this reads that data."""
        sender = self.sender()
        if not sender:
            return

        for index, reply in self.replies.items():
            if reply == sender:
                self.__data_incoming(index, reply)
                return

    def __data_incoming(self, index: int, reply: QtNetwork.QNetworkReply) -> None:
        """Read incoming data and attach it to a data object"""
        if not index in self.replies:
            # We already finished this reply, this is a vestigial signal
            return
        buffer = reply.readAll()
        if not index in self.file_buffers:
            f = tempfile.NamedTemporaryFile("wb", delete=False)
            self.file_buffers[index] = f
        else:
            f = self.file_buffers[index]
        try:
            f.write(buffer.data())
        except OSError as e:
            fci.Console.PrintError(f"Network Manager internal error: {str(e)}")

    def __reply_finished(self) -> None:
        """Called when a reply has been completed: this makes sure the data has been read and
        any notifications have been called."""
        reply: QtNetwork.QNetworkReply = self.sender()
        if not reply:
            # This can happen during a cancellation operation: silently do nothing
            return

        index = None
        for key, value in self.replies.items():
            if reply == value:
                index = key
                break
        if index is None:
            return

        response_code = reply.attribute(QtNetwork.QNetworkRequest.HttpStatusCodeAttribute)
        redirect_codes = [301, 302, 303, 305, 307, 308]
        if response_code in redirect_codes:  # This is a redirect
            timeout_ms = default_timeout
            if hasattr(reply, "request"):
                request = reply.request()
                if hasattr(request, "transferTimeout"):
                    timeout_ms = request.transferTimeout()
            new_url = reply.attribute(QtNetwork.QNetworkRequest.RedirectionTargetAttribute)
            disable_cache = not reply.request().attribute(
                QtNetwork.QNetworkRequest.CacheSaveControlAttribute
            )
            self.__launch_request(
                index,
                self.__create_get_request(new_url, timeout_ms, disable_cache=disable_cache),
                reply.operation(),
            )
            return  # The task is not done, so get out of this method now
        if reply.error() != QtNetwork.QNetworkReply.NetworkError.OperationCanceledError:
            # It this was not a timeout, make sure we mark the queue task done
            self.queue.task_done()
        if reply.error() == QtNetwork.QNetworkReply.NetworkError.NoError:
            if index in self.monitored_connections:
                # Make sure to read any remaining data
                self.__data_incoming(index, reply)
                self.monitored_connections.remove(index)
                f = self.file_buffers[index]
                f.close()
                self.progress_complete.emit(index, response_code, f.name)
            elif reply.operation() == QtNetwork.QNetworkAccessManager.HeadOperation:
                # The data we were trying to read was the ContentLengthHeader, so make sure that's what we emit
                data = reply.header(QtNetwork.QNetworkRequest.ContentLengthHeader)
                if data is None:
                    data = 0
                self.content_length.emit(index, response_code, data)
            else:
                data = reply.readAll()
                self.completed.emit(index, response_code, data)
        else:
            if index in self.monitored_connections:
                self.progress_complete.emit(index, response_code, "")
            elif reply.operation() == QtNetwork.QNetworkAccessManager.HeadOperation:
                self.content_length.emit(index, response_code, 0)
            else:
                self.completed.emit(index, response_code, None)
        self.replies.pop(index)


def InitializeNetworkManager():
    """Called once at the beginning of program execution to create the appropriate manager object"""
    global AM_NETWORK_MANAGER
    if AM_NETWORK_MANAGER is None:
        AM_NETWORK_MANAGER = NetworkManager()


def ForceReinitializeNetworkManager():
    """Called when the user changes the network settings, to force a re-initialization of the
    network manager."""
    global AM_NETWORK_MANAGER
    AM_NETWORK_MANAGER = NetworkManager()
