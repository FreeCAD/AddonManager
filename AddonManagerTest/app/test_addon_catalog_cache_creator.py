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

"""The AddonCatalogCacheCreator is an independent script that is run server-side to generate a
cache of the addon metadata and icons. These tests verify the functionality of its methods."""

import base64
import dataclasses
import io
import os
import zipfile
from unittest import mock
from unittest.mock import MagicMock, patch

from pyfakefs.fake_filesystem_unittest import TestCase

import AddonCatalog
import AddonCatalogCacheCreator as accc


class TestRecursiveSerialize(TestCase):
    def test_simple_object(self):
        result = accc.recursive_serialize("just a string")
        self.assertEqual(result, "just a string")

    def test_list(self):
        result = accc.recursive_serialize(["a", "b", "c"])
        self.assertListEqual(result, ["a", "b", "c"])

    def test_dict(self):
        result = accc.recursive_serialize({"a": 1, "b": 2, "c": 3})
        self.assertDictEqual(result, {"a": 1, "b": 2, "c": 3})

    def test_tuple(self):
        result = accc.recursive_serialize(("a", "b", "c"))
        self.assertTupleEqual(result, ("a", "b", "c"))

    def test_dataclasses(self):
        @dataclasses.dataclass
        class TestClass:
            a: int = 0
            b: str = "b"
            c: float = 1.0

        instance = TestClass()
        result = accc.recursive_serialize(instance)
        self.assertDictEqual(result, {"a": 0, "b": "b", "c": 1.0})

    def test_normal_class(self):
        class TestClass:
            def __init__(self):
                self.a = 0
                self.b = "b"
                self.c = 1.0

        instance = TestClass()
        result = accc.recursive_serialize(instance)
        self.assertDictEqual(result, {"a": 0, "b": "b", "c": 1.0})

    def test_nested_class(self):
        @dataclasses.dataclass
        class TestClassA:
            a: int = 0
            b: str = "b"
            c: float = 1.0

        class TestClassB:
            def __init__(self):
                self.a = TestClassA()

        instance = TestClassB()
        result = accc.recursive_serialize(instance)
        self.assertDictEqual(result, {"a": {"a": 0, "b": "b", "c": 1.0}})

    def test_real_catalog(self):
        catalog_dict = {
            "TestMod1": [
                {"repository": "https://some.url", "git_ref": "branch-1"},
                {"repository": "https://some.url", "git_ref": "branch-2"},
            ],
            "TestMod2": [
                {"zip_url": "zip1"},
                {"zip_url": "zip2"},
            ],
        }
        catalog = AddonCatalog.AddonCatalog(catalog_dict)
        result = accc.recursive_serialize(catalog.get_catalog())
        self.assertIn("TestMod1", result)
        self.assertIn("TestMod2", result)


class TestCacheWriter(TestCase):
    def setUp(self):
        self.setUpPyfakefs()

    def test_get_directory_name_with_branch_name(self):
        """If a branch display name is present, that should be appended to the name."""
        writer = accc.CacheWriter()
        ace = AddonCatalog.AddonCatalogEntry({"branch_display_name": "test_branch"})
        result = writer.get_directory_name("test_addon", 99, ace)
        self.assertEqual(result, os.path.join("test_addon", "99-test_branch"))

    def test_get_directory_name_with_git_ref(self):
        """If a branch display name is present, that should be appended to the name."""
        writer = accc.CacheWriter()
        ace = AddonCatalog.AddonCatalogEntry({"git_ref": "test_ref"})
        result = writer.get_directory_name("test_addon", 99, ace)
        self.assertEqual(result, os.path.join("test_addon", "99-test_ref"))

    def test_get_directory_name_with_branch_and_ref(self):
        """If a branch and git ref are both present, then the branch display name is used."""
        writer = accc.CacheWriter()
        ace = AddonCatalog.AddonCatalogEntry(
            {"branch_display_name": "test_branch", "git_ref": "test_ref"}
        )
        result = writer.get_directory_name("test_addon", 99, ace)
        self.assertEqual(result, os.path.join("test_addon", "99-test_branch"))

    def test_get_directory_name_with_no_information(self):
        """If there is no branch name or git ref information, a valid directory name is still generated."""
        writer = accc.CacheWriter()
        ace = AddonCatalog.AddonCatalogEntry({})
        result = writer.get_directory_name("test_addon", 99, ace)
        self.assertTrue(result.startswith(os.path.join("test_addon", "99")))

    def test_find_file_with_existing_file(self):
        """Find file locates a given file at the top level of the addon"""
        ace = AddonCatalog.AddonCatalogEntry({"git_ref": "main"})
        file_path = os.path.abspath(
            os.path.join("home", "cache", "TestMod", "1-main", "some_fake_file.txt")
        )
        self.fake_fs().create_file(file_path, contents="test")
        writer = accc.CacheWriter()
        writer.cwd = os.path.abspath(os.path.join("home", "cache"))
        result = writer.find_file("some_fake_file.txt", "TestMod", 1, ace)
        self.assertEqual(result, file_path)

    def test_find_file_with_non_existent_file(self):
        """Find file returns None if the file is not present"""
        ace = AddonCatalog.AddonCatalogEntry({"git_ref": "main"})
        writer = accc.CacheWriter()
        writer.cwd = os.path.abspath(os.path.join("home", "cache"))
        self.fake_fs().create_dir(os.path.join("home", "cache", "TestMod", "1-main"))
        result = writer.find_file("some_other_fake_file.txt", "TestMod", 1, ace)
        self.assertIsNone(result)

    def test_find_file_ignores_files_in_subdirectories(self):
        """A file of the same name in a subdirectory, such as docs/requirements.txt, is not found"""
        ace = AddonCatalog.AddonCatalogEntry({"git_ref": "main"})
        self.fake_fs().create_file(
            os.path.join("home", "cache", "TestMod", "1-main", "docs", "requirements.txt"),
            contents="sphinx",
        )
        writer = accc.CacheWriter()
        writer.cwd = os.path.abspath(os.path.join("home", "cache"))
        result = writer.find_file("requirements.txt", "TestMod", 1, ace)
        self.assertIsNone(result)

    def test_generate_cache_entry_from_package_xml_bad_metadata(self):
        """Given an invalid metadata file, no cache entry is generated, but also no exception is
        raised."""
        file_path = os.path.abspath(
            os.path.join("home", "cache", "TestMod", "1-main", "package.xml")
        )
        self.fake_fs().create_file(file_path, contents="this is not valid metadata")
        writer = accc.CacheWriter()
        writer.cwd = os.path.abspath(os.path.join("home", "cache"))
        cache_entry = writer.generate_cache_entry_from_package_xml(file_path)
        self.assertIsNone(cache_entry)

    @patch("AddonCatalogCacheCreator.addonmanager_metadata.MetadataReader.from_bytes")
    def test_generate_cache_entry_from_package_xml(self, _):
        """Given a good metadata file, its contents are embedded into the cache."""

        file_path = os.path.abspath(
            os.path.join("home", "cache", "TestMod", "1-main", "package.xml")
        )
        xml_data = "Some data for testing"
        self.fake_fs().create_file(file_path, contents=xml_data)
        writer = accc.CacheWriter()
        writer.cwd = os.path.abspath(os.path.join("home", "cache"))
        cache_entry = writer.generate_cache_entry_from_package_xml(file_path)
        self.assertIsNotNone(cache_entry)
        self.assertEqual(cache_entry.package_xml, xml_data)

    @patch("AddonCatalogCacheCreator.addonmanager_metadata.MetadataReader.from_bytes")
    @patch("AddonCatalogCacheCreator.CacheWriter.get_icon_from_metadata")
    def test_generate_cache_entry_from_package_xml_with_icon(self, mock_icon, _):
        """Given a metadata file that contains an icon, that icon's contents are base64-encoded and embedded in the cache."""

        file_path = os.path.abspath(
            os.path.join("home", "cache", "TestMod", "1-main", "package.xml")
        )
        icon_path = os.path.abspath(
            os.path.join("home", "cache", "TestMod", "1-main", "icons", "TestMod.svg")
        )
        icon_data = "<svg xmlns='http://www.w3.org/2000/svg'/>"
        self.fake_fs().create_file(file_path, contents="test data")
        self.fake_fs().create_file(icon_path, contents=icon_data)
        mock_icon.return_value = os.path.join("icons", "TestMod.svg")
        writer = accc.CacheWriter()
        writer.cwd = os.path.abspath(os.path.join("home", "cache"))
        cache_entry = writer.generate_cache_entry_from_package_xml(file_path)
        self.assertEqual(
            base64.b64encode(icon_data.encode("utf-8")).decode("utf-8"),
            cache_entry.icon_data,
        )

    def test_generate_cache_entry_with_requirements(self):
        """Given an addon that includes a requirements.txt file, the requirements.txt file is added
        to the cache"""
        ace = AddonCatalog.AddonCatalogEntry({"git_ref": "main"})
        file_path = os.path.abspath(
            os.path.join("home", "cache", "TestMod", "1-main", "requirements.txt")
        )
        self.fake_fs().create_file(file_path, contents="test data")
        writer = accc.CacheWriter()
        writer.cwd = os.path.abspath(os.path.join("home", "cache"))
        cache_entry = writer.generate_cache_entry("TestMod", 1, ace)
        self.assertEqual("test data", cache_entry.requirements_txt)

    def test_generate_cache_entry_with_metadata(self):
        """Given an addon that includes a metadata.txt file, the metadata.txt file is added to
        the cache"""
        ace = AddonCatalog.AddonCatalogEntry({"git_ref": "main"})
        file_path = os.path.abspath(
            os.path.join("home", "cache", "TestMod", "1-main", "metadata.txt")
        )
        self.fake_fs().create_file(file_path, contents="test data")
        writer = accc.CacheWriter()
        writer.cwd = os.path.abspath(os.path.join("home", "cache"))
        cache_entry = writer.generate_cache_entry("TestMod", 1, ace)
        self.assertEqual("test data", cache_entry.metadata_txt)

    def test_generate_cache_entry_with_nothing_to_cache(self):
        """If there is no package.xml file, requirements.txt file, or metadata.txt file, then there
        should be no cache entry created."""
        ace = AddonCatalog.AddonCatalogEntry({"git_ref": "main"})
        self.fake_fs().create_dir(os.path.join("home", "cache", "TestMod", "1-main"))
        writer = accc.CacheWriter()
        writer.cwd = os.path.abspath(os.path.join("home", "cache"))
        cache_entry = writer.generate_cache_entry("TestMod", 1, ace)
        self.assertIsNone(cache_entry)

    def test_generate_cache_entry_with_approval(self):
        """If the addon appears in the catalog (as opposed to just the index), it gets marked as approved."""

    def test_should_use_sparse_clone_when_the_catalog_asks_for_it(self):
        """A catalog entry that asks for a sparse cache and has everything needed for one gets
        one, even though its addon is not in the hard-coded list."""
        ace = AddonCatalog.AddonCatalogEntry(
            {
                "repository": "https://some.url",
                "git_ref": "main",
                "zip_url": "zip",
                "sparse_cache": True,
            }
        )
        writer = accc.CacheWriter()
        self.assertTrue(writer.should_use_sparse_clone("SomeLargeAddon", ace))

    def test_should_use_sparse_clone_without_a_zip_url(self):
        """A sparse cache leaves clients to download the addon from its zip URL, so an entry
        without one is cached normally instead."""
        ace = AddonCatalog.AddonCatalogEntry(
            {"repository": "https://some.url", "git_ref": "main", "sparse_cache": True}
        )
        writer = accc.CacheWriter()
        self.assertFalse(writer.should_use_sparse_clone("SomeLargeAddon", ace))

    def test_should_use_sparse_clone_without_a_repository(self):
        """The metadata files of a sparse cache come from a git clone, so an entry without a
        repository is cached normally instead."""
        ace = AddonCatalog.AddonCatalogEntry({"zip_url": "zip", "sparse_cache": True})
        writer = accc.CacheWriter()
        self.assertFalse(writer.should_use_sparse_clone("SomeLargeAddon", ace))

    def test_should_use_sparse_clone_for_a_normal_addon(self):
        """An addon that does not ask for a sparse cache is cached in full."""
        ace = AddonCatalog.AddonCatalogEntry(
            {"repository": "https://some.url", "git_ref": "main", "zip_url": "zip"}
        )
        writer = accc.CacheWriter()
        self.assertFalse(writer.should_use_sparse_clone("SomeNormalAddon", ace))

    @patch("AddonCatalogCacheCreator.CacheWriter.create_local_copy_of_single_addon_with_git_sparse")
    def test_create_local_copy_of_single_addon_using_sparse_clone(self, mock_create_with_sparse):
        """An entry that asks for a sparse cache is fetched with a sparse clone, and is marked so
        that clients know that only part of it is cached."""
        catalog_entries = [
            AddonCatalog.AddonCatalogEntry(
                {
                    "repository": "https://some.url",
                    "git_ref": "main",
                    "zip_url": "zip",
                    "sparse_cache": True,
                }
            ),
        ]
        writer = accc.CacheWriter()
        writer.catalog = MagicMock()
        writer.cwd = os.path.abspath(os.path.join("home", "cache"))

        writer.create_local_copy_of_single_addon("SomeLargeAddon", catalog_entries)

        self.assertEqual(1, mock_create_with_sparse.call_count)
        self.assertTrue(catalog_entries[0].sparse_cache)

    @patch("AddonCatalogCacheCreator.CacheWriter.create_local_copy_of_single_addon_with_git")
    @patch("AddonCatalogCacheCreator.CacheWriter.create_local_copy_of_single_addon_with_git_sparse")
    def test_create_local_copy_of_single_addon_with_impossible_sparse_clone(
        self, mock_create_with_sparse, mock_create_with_git
    ):
        """An entry that asks for a sparse cache but cannot have one is cached in full, and is not
        marked as sparse: clients must not be told to look for a zip that does not exist."""
        catalog_entries = [
            AddonCatalog.AddonCatalogEntry(
                {
                    "repository": "https://some.url",
                    "git_ref": "main",
                    "sparse_cache": True,
                }
            ),
        ]
        writer = accc.CacheWriter()
        writer.catalog = MagicMock()
        writer.cwd = os.path.abspath(os.path.join("home", "cache"))

        writer.create_local_copy_of_single_addon("SomeLargeAddon", catalog_entries)

        self.assertEqual(0, mock_create_with_sparse.call_count)
        self.assertEqual(1, mock_create_with_git.call_count)
        self.assertFalse(catalog_entries[0].sparse_cache)

    @patch("AddonCatalogCacheCreator.CacheWriter.create_local_copy_of_single_addon_with_git")
    def test_create_local_copy_of_single_addon_using_git(self, mock_create_with_git):
        """Given a single addon, each catalog entry is fetched with git if git info is available."""
        catalog_entries = [
            AddonCatalog.AddonCatalogEntry(
                {"repository": "https://some.url", "git_ref": "branch-1"}
            ),
            AddonCatalog.AddonCatalogEntry(
                {"repository": "https://some.url", "git_ref": "branch-2"}
            ),
            AddonCatalog.AddonCatalogEntry(
                {
                    "repository": "https://some.url",
                    "git_ref": "branch-3",
                    "zip_url": "zip",
                }
            ),
        ]
        writer = accc.CacheWriter()
        writer.catalog = MagicMock()
        writer.cwd = os.path.abspath(os.path.join("home", "cache"))
        writer.create_local_copy_of_single_addon("TestMod", catalog_entries)
        self.assertEqual(mock_create_with_git.call_count, 3)

    @patch("AddonCatalogCacheCreator.CacheWriter.create_local_copy_of_single_addon_with_git")
    @patch("AddonCatalogCacheCreator.CacheWriter.create_local_copy_of_single_addon_with_zip")
    def test_create_local_copy_of_single_addon_using_zip(
        self, mock_create_with_zip, mock_create_with_git
    ):
        """Given a single addon, each catalog entry is fetched with zip if zip info is available
        and no git info is available."""
        catalog_entries = [
            AddonCatalog.AddonCatalogEntry({"zip_url": "zip1"}),
            AddonCatalog.AddonCatalogEntry({"zip_url": "zip2"}),
            AddonCatalog.AddonCatalogEntry(
                {
                    "repository": "https://some.url",
                    "git_ref": "branch-3",
                    "zip_url": "zip3",
                }
            ),
        ]
        writer = accc.CacheWriter()
        writer.catalog = MagicMock()
        writer.cwd = os.path.abspath(os.path.join("home", "cache"))
        writer.create_local_copy_of_single_addon("TestMod", catalog_entries)
        self.assertEqual(mock_create_with_zip.call_count, 2)
        self.assertEqual(mock_create_with_git.call_count, 1)

    @patch("AddonCatalogCacheCreator.CacheWriter.create_local_copy_of_single_addon")
    def test_create_local_copy_of_addons(self, mock_create_single_addon):
        """Given a catalog, each addon is fetched and cached."""

        class MockCatalog:
            def get_catalog(self):
                return {
                    "TestMod1": [
                        AddonCatalog.AddonCatalogEntry(
                            {"repository": "https://some.url", "git_ref": "branch-1"}
                        ),
                        AddonCatalog.AddonCatalogEntry(
                            {"repository": "https://some.url", "git_ref": "branch-2"}
                        ),
                    ],
                    "TestMod2": [
                        AddonCatalog.AddonCatalogEntry({"zip_url": "zip1"}),
                        AddonCatalog.AddonCatalogEntry({"zip_url": "zip2"}),
                    ],
                    "TestMod3": [
                        AddonCatalog.AddonCatalogEntry(
                            {
                                "repository": "https://some.url",
                                "git_ref": "main",
                                "zip_url": "zip1",
                                "sparse_cache": True,
                            }
                        ),
                    ],
                }

        writer = accc.CacheWriter()
        writer.catalog = MockCatalog()
        writer.create_local_copy_of_addons()
        mock_create_single_addon.assert_any_call("TestMod1", mock.ANY)
        mock_create_single_addon.assert_any_call("TestMod2", mock.ANY)
        self.assertEqual(3, mock_create_single_addon.call_count)

    @patch("AddonCatalogCacheCreator.CacheWriter.create_local_copy_of_single_addon")
    def test_create_local_copy_of_addons_processes_previously_failed_addons_first(
        self, mock_create_single_addon
    ):
        """Addons that failed last run are retried before working through the rest, in case the
        failure was caused by rate limiting partway through the previous run."""

        class MockCatalog:
            def get_catalog(self):
                return {
                    "TestMod1": [AddonCatalog.AddonCatalogEntry({"git_ref": "main"})],
                    "TestMod2": [AddonCatalog.AddonCatalogEntry({"git_ref": "main"})],
                    "TestMod3": [AddonCatalog.AddonCatalogEntry({"git_ref": "main"})],
                    "TestMod4": [AddonCatalog.AddonCatalogEntry({"git_ref": "main"})],
                }

        writer = accc.CacheWriter()
        writer.catalog = MockCatalog()
        writer._previously_failed_addon_ids = {"TestMod3"}
        writer.create_local_copy_of_addons()
        processed_order = [call.args[0] for call in mock_create_single_addon.call_args_list]
        self.assertEqual(["TestMod3", "TestMod1", "TestMod2", "TestMod4"], processed_order)

    @patch("AddonCatalogCacheCreator.requests.get")
    def test_zip_download_replaces_the_existing_copy_on_success(self, mock_get):
        """A good download is extracted beside the cached copy and swapped in, so the addon is
        refreshed and no staging directory is left behind."""
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as zf:
            zf.writestr("package.xml", "<package/>")
        mock_get.return_value = MagicMock(status_code=200, content=buffer.getvalue())
        entry = AddonCatalog.AddonCatalogEntry({"zip_url": "https://some.url/addon.zip"})
        writer = accc.CacheWriter()
        dirname = writer.get_directory_name("TestMod", 0, entry)
        self.fake_fs().create_file(os.path.join(os.getcwd(), dirname, "stale-file"))

        writer.create_local_copy_of_single_addon_with_zip("TestMod", 0, entry)

        self.assertTrue(os.path.exists(os.path.join(os.getcwd(), dirname, "package.xml")))
        self.assertFalse(os.path.exists(os.path.join(os.getcwd(), dirname, "stale-file")))
        self.assertFalse(os.path.exists(os.path.join(os.getcwd(), dirname + ".new")))
        self.assertIsNotNone(entry.last_update_time)
        self.assertEqual({}, writer.clone_errors)

    @patch("AddonCatalogCacheCreator.CacheWriter._replace_directory")
    @patch("AddonCatalogCacheCreator.requests.get")
    def test_zip_swap_failure_is_recorded_for_that_addon_only(self, mock_get, mock_replace):
        """A directory that cannot be replaced is an error for one addon, not for the whole run."""
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as zf:
            zf.writestr("package.xml", "<package/>")
        mock_get.return_value = MagicMock(status_code=200, content=buffer.getvalue())
        mock_replace.side_effect = RuntimeError("directory is locked")
        entry = AddonCatalog.AddonCatalogEntry({"zip_url": "https://some.url/addon.zip"})
        writer = accc.CacheWriter()

        writer.create_local_copy_of_single_addon_with_zip("TestMod", 0, entry)

        dirname = writer.get_directory_name("TestMod", 0, entry)
        self.assertEqual({dirname: "directory is locked"}, writer.clone_errors)

    @patch("AddonCatalogCacheCreator.CacheWriter.create_local_copy_of_single_addon")
    def test_directory_names_do_not_depend_on_previous_failures(self, mock_create_single_addon):
        """Processing a failed addon first must not rename the directories of other addons."""
        entries = {
            "TestMod1": [AddonCatalog.AddonCatalogEntry({"git_ref": "version<1"})],
            "TestMod2": [AddonCatalog.AddonCatalogEntry({"git_ref": "main"})],
        }
        names = []
        for previously_failed in (set(), {"TestMod2"}):
            writer = accc.CacheWriter()
            writer.catalog = MagicMock()
            writer.catalog.get_catalog.return_value = entries
            writer._previously_failed_addon_ids = previously_failed
            mock_create_single_addon.side_effect = lambda addon_id, addon_entries: (
                writer.get_directory_name(addon_id, 0, addon_entries[0])
            )
            writer.create_local_copy_of_addons()
            names.append(writer.get_directory_name("TestMod1", 0, entries["TestMod1"][0]))
        self.assertEqual(names[0], names[1])


class TestCacheWriterGitUpdate(TestCase):
    """Tests of the git commands used to bring an existing local clone up to date."""

    def setUp(self):
        self.setUpPyfakefs()

    @staticmethod
    def issued_commands(mock_run):
        """Return the list of command argument lists passed to the mocked subprocess.run."""
        return [call.args[0] for call in mock_run.call_args_list]

    @patch("AddonCatalogCacheCreator.subprocess.run")
    @patch("AddonCatalogCacheCreator.CacheWriter.sync_remote_url")
    @patch("AddonCatalogCacheCreator.CacheWriter.determine_git_ref_type")
    def test_fetch_and_reset_with_branch(self, mock_ref_type, mock_sync_remote_url, mock_run):
        """A branch is reset onto the remote tracking branch, not merged, after the origin remote
        is synced to the catalog's current url (see the sync_remote_url tests)."""
        mock_ref_type.return_value = accc.GitRefType.BRANCH
        mock_run.return_value.returncode = 0
        accc.CacheWriter.fetch_and_reset("TestMod", "https://some.url", "main")
        mock_sync_remote_url.assert_called_once_with("TestMod", "https://some.url")
        commands = self.issued_commands(mock_run)
        self.assertEqual(["git", "fetch", "--force"], commands[0])
        self.assertIn(["git", "reset", "--hard", "origin/main", "--quiet"], commands)

    @patch("AddonCatalogCacheCreator.subprocess.run")
    @patch("AddonCatalogCacheCreator.CacheWriter.sync_remote_url")
    @patch("AddonCatalogCacheCreator.CacheWriter.determine_git_ref_type")
    def test_fetch_and_reset_with_tag(self, mock_ref_type, mock_sync_remote_url, mock_run):
        """A tag is reset onto the tag itself, which has no remote tracking equivalent."""
        mock_ref_type.return_value = accc.GitRefType.TAG
        mock_run.return_value.returncode = 0
        accc.CacheWriter.fetch_and_reset("TestMod", "https://some.url", "v1.0")
        self.assertIn(
            ["git", "reset", "--hard", "v1.0", "--quiet"],
            self.issued_commands(mock_run),
        )

    @patch("AddonCatalogCacheCreator.subprocess.run")
    @patch("AddonCatalogCacheCreator.CacheWriter.sync_remote_url")
    @patch("AddonCatalogCacheCreator.CacheWriter.determine_git_ref_type")
    def test_fetch_and_reset_with_hash(self, mock_ref_type, mock_sync_remote_url, mock_run):
        """A hash is reset onto the hash itself."""
        mock_ref_type.return_value = accc.GitRefType.HASH
        mock_run.return_value.returncode = 0
        accc.CacheWriter.fetch_and_reset("TestMod", "https://some.url", "abc123")
        self.assertIn(
            ["git", "reset", "--hard", "abc123", "--quiet"],
            self.issued_commands(mock_run),
        )

    @patch("AddonCatalogCacheCreator.subprocess.run")
    @patch("AddonCatalogCacheCreator.CacheWriter.sync_remote_url")
    @patch("AddonCatalogCacheCreator.CacheWriter.determine_git_ref_type")
    def test_fetch_and_reset_does_not_merge_or_pull(
        self, mock_ref_type, mock_sync_remote_url, mock_run
    ):
        """Neither pull nor merge is used, so a force push on the remote cannot fail the update."""
        mock_ref_type.return_value = accc.GitRefType.BRANCH
        mock_run.return_value.returncode = 0
        accc.CacheWriter.fetch_and_reset("TestMod", "https://some.url", "main")
        for command in self.issued_commands(mock_run):
            self.assertNotIn("pull", command)
            self.assertNotIn("merge", command)

    @patch("AddonCatalogCacheCreator.subprocess.run")
    @patch("AddonCatalogCacheCreator.CacheWriter.sync_remote_url")
    @patch("AddonCatalogCacheCreator.CacheWriter.determine_git_ref_type")
    def test_fetch_and_reset_removes_untracked_files(
        self, mock_ref_type, mock_sync_remote_url, mock_run
    ):
        """Files left over from a previous run are removed."""
        mock_ref_type.return_value = accc.GitRefType.BRANCH
        mock_run.return_value.returncode = 0
        accc.CacheWriter.fetch_and_reset("TestMod", "https://some.url", "main")
        self.assertIn(
            ["git", "clean", "-x", "-f", "-d", "--quiet"],
            self.issued_commands(mock_run),
        )

    @patch("AddonCatalogCacheCreator.subprocess.run")
    @patch("AddonCatalogCacheCreator.CacheWriter.sync_remote_url")
    def test_fetch_and_reset_raises_when_fetch_fails(self, mock_sync_remote_url, mock_run):
        """A failed fetch is reported as a RuntimeError so that the caller can re-clone."""
        mock_run.return_value.returncode = 1
        with self.assertRaises(RuntimeError):
            accc.CacheWriter.fetch_and_reset("TestMod", "https://some.url", "main")

    @patch("AddonCatalogCacheCreator.subprocess.run")
    @patch("AddonCatalogCacheCreator.CacheWriter.sync_remote_url")
    def test_fetch_and_reset_raises_when_fetch_times_out(self, mock_sync_remote_url, mock_run):
        """A timed-out fetch is reported as a RuntimeError so that the caller can re-clone."""
        mock_run.side_effect = accc.subprocess.TimeoutExpired("git fetch", 1)
        with self.assertRaises(RuntimeError):
            accc.CacheWriter.fetch_and_reset("TestMod", "https://some.url", "main")

    @patch("AddonCatalogCacheCreator.subprocess.run")
    @patch("AddonCatalogCacheCreator.CacheWriter.sync_remote_url")
    @patch("AddonCatalogCacheCreator.CacheWriter.determine_git_ref_type")
    def test_fetch_and_reset_raises_when_reset_fails(
        self, mock_ref_type, mock_sync_remote_url, mock_run
    ):
        """A failed reset is reported as a RuntimeError so that the caller can re-clone."""
        mock_ref_type.return_value = accc.GitRefType.BRANCH
        mock_run.side_effect = [MagicMock(returncode=0), MagicMock(returncode=1)]
        with self.assertRaises(RuntimeError):
            accc.CacheWriter.fetch_and_reset("TestMod", "https://some.url", "main")

    def test_git_does_not_search_above_the_directories_clones_are_made_in(self):
        """A damaged clone must never lead git to a repository that encloses it: addons are cloned
        into the cache directory, and the macros repository into the current directory."""
        writer = accc.CacheWriter()
        ceilings = os.environ["GIT_CEILING_DIRECTORIES"].split(os.pathsep)
        self.assertEqual([os.getcwd(), writer.cwd], ceilings)

    @patch("AddonCatalogCacheCreator.CacheWriter.determine_git_ref_type")
    def test_fetch_and_reset_tolerates_undecodable_git_output(self, mock_ref_type):
        """Tag names and server messages are not necessarily valid UTF-8."""
        mock_ref_type.return_value = accc.GitRefType.BRANCH

        def fake_run(_, encoding=None, errors="strict", **__):
            output = b"v\xe9".decode(encoding or "utf-8", errors)
            return MagicMock(returncode=0, stdout=output, stderr=output)

        with patch("AddonCatalogCacheCreator.subprocess.run", side_effect=fake_run):
            accc.CacheWriter.fetch_and_reset("TestMod", "https://some.url", "main")

    @patch("AddonCatalogCacheCreator.subprocess.run")
    def test_sync_remote_url_updates_and_warns_when_changed(self, mock_run):
        """A repository that moved since the local clone was made (renamed, transferred to a new
        owner, etc.) gets its origin remote repointed, with a warning logged so an operator can
        tell from the build logs that this happened."""
        mock_run.side_effect = [
            MagicMock(returncode=0, stdout="https://old.url/repo.git\n"),
            MagicMock(returncode=0),
        ]
        with patch("builtins.print") as mock_print:
            accc.CacheWriter.sync_remote_url("TestMod", "https://new.url/repo.git")
        self.assertEqual(
            [
                ["git", "remote", "get-url", "origin"],
                ["git", "remote", "set-url", "origin", "https://new.url/repo.git"],
            ],
            self.issued_commands(mock_run),
        )
        warnings = [call.args[0] for call in mock_print.call_args_list if "WARNING" in call.args[0]]
        self.assertTrue(
            any(
                "https://old.url/repo.git" in w and "https://new.url/repo.git" in w
                for w in warnings
            )
        )

    @patch("AddonCatalogCacheCreator.time.sleep")
    @patch("AddonCatalogCacheCreator.subprocess.run")
    def test_clone_or_update_raises_after_exhausting_clone_attempts(self, mock_run, mock_sleep):
        """If every attempt fails, the caller is told, with a reason recorded for this addon."""
        mock_run.return_value.returncode = 1
        writer = accc.CacheWriter()
        with self.assertRaises(RuntimeError):
            writer.clone_or_update("TestMod", "https://some.url", "main")
        self.assertEqual(accc.MAX_ATTEMPTS, mock_run.call_count)
        self.assertEqual(accc.MAX_ATTEMPTS - 1, mock_sleep.call_count)
        self.assertIn("TestMod", writer.clone_errors)

    @patch("AddonCatalogCacheCreator.subprocess.run")
    def test_clone_or_update_builds_the_clone_in_a_staging_directory(self, mock_run):
        """A clone is built next to the directory in use and moved into place, so a leftover
        partial checkout never blocks a retry and the old copy outlives every failed attempt."""

        def fake_clone(command, **_):
            os.makedirs(os.path.join(os.getcwd(), command[-1]))
            return MagicMock(returncode=0)

        mock_run.side_effect = fake_clone
        self.fake_fs().create_file(os.path.join(os.getcwd(), "TestMod", "old-file"))
        self.fake_fs().create_file(os.path.join(os.getcwd(), "TestMod.new", "partial-checkout"))
        writer = accc.CacheWriter()
        writer.clone_or_update("TestMod", "https://some.url", "main")
        self.assertEqual(
            [
                [
                    "git",
                    "clone",
                    "--depth",
                    "1",
                    "--branch",
                    "main",
                    "https://some.url",
                    "TestMod.new",
                ]
            ],
            self.issued_commands(mock_run),
        )
        self.assertFalse(mock_run.call_count > 1)  # one attempt is enough when the clone works
        self.assertTrue(os.path.isdir(os.path.join(os.getcwd(), "TestMod")))
        self.assertFalse(os.path.exists(os.path.join(os.getcwd(), "TestMod", "old-file")))
        self.assertFalse(
            os.path.exists(os.path.join(os.getcwd(), "TestMod.new", "partial-checkout"))
        )
        self.assertFalse(os.path.exists(os.path.join(os.getcwd(), "TestMod.new")))
        self.assertEqual({}, writer.clone_errors)

    @patch("AddonCatalogCacheCreator.time.sleep")
    @patch("AddonCatalogCacheCreator.subprocess.run")
    def test_clone_or_update_keeps_the_existing_copy_when_every_clone_attempt_fails(
        self, mock_run, mock_sleep
    ):
        """The reviewer's failure mode: the remote host is unreachable. Rebuilding the cache entry
        must not be the reason the cache ends up with nothing."""
        mock_run.return_value.returncode = 1
        self.fake_fs().create_file(os.path.join(os.getcwd(), "TestMod", ".git", "HEAD"))
        self.fake_fs().create_file(os.path.join(os.getcwd(), "TestMod", "package.xml"))
        writer = accc.CacheWriter()
        with self.assertRaises(RuntimeError):
            writer.clone_or_update("TestMod", "https://some.url", "main")
        self.assertTrue(os.path.exists(os.path.join(os.getcwd(), "TestMod", "package.xml")))
        self.assertIn("TestMod", writer.clone_errors)

    @patch("AddonCatalogCacheCreator.time.sleep")
    @patch("AddonCatalogCacheCreator.subprocess.run")
    @patch("AddonCatalogCacheCreator.CacheWriter.fetch_and_reset")
    def test_clone_or_update_retries_transient_update_failure(
        self, mock_fetch_and_reset, mock_run, mock_sleep
    ):
        """A single transient update failure is retried and self-heals: no deletion, no reclone."""
        mock_fetch_and_reset.side_effect = [RuntimeError("transient"), None]
        clone_path = os.path.join(os.getcwd(), "TestMod")
        self.fake_fs().create_dir(os.path.join(clone_path, ".git"))
        writer = accc.CacheWriter()
        writer.clone_or_update("TestMod", "https://some.url", "main")
        self.assertEqual(2, mock_fetch_and_reset.call_count)
        self.assertEqual(1, mock_sleep.call_count)
        self.assertEqual(0, mock_run.call_count)
        self.assertTrue(os.path.exists(clone_path))
        self.assertEqual({}, writer.clone_errors)

    @patch("AddonCatalogCacheCreator.time.sleep")
    @patch("AddonCatalogCacheCreator.subprocess.run")
    @patch("AddonCatalogCacheCreator.CacheWriter.fetch_and_reset")
    def test_clone_or_update_reclones_after_exhausting_update_retries(
        self, mock_fetch_and_reset, mock_run, mock_sleep
    ):
        """If every in-place update attempt fails, the local copy is rebuilt as a last resort: an
        un-updatable clone must not keep an addon stale forever."""
        mock_fetch_and_reset.side_effect = RuntimeError("persistent failure")

        def fake_clone(command, **_):
            os.makedirs(os.path.join(os.getcwd(), command[-1]))
            return MagicMock(returncode=0)

        mock_run.side_effect = fake_clone
        clone_path = os.path.join(os.getcwd(), "TestMod")
        self.fake_fs().create_file(os.path.join(clone_path, ".git", "HEAD"), contents="stale\n")
        writer = accc.CacheWriter()
        writer.clone_or_update("TestMod", "https://some.url", "main")
        self.assertEqual(accc.MAX_ATTEMPTS, mock_fetch_and_reset.call_count)
        self.assertIn(
            [
                "git",
                "clone",
                "--depth",
                "1",
                "--branch",
                "main",
                "https://some.url",
                "TestMod.new",
            ],
            self.issued_commands(mock_run),
        )
        self.assertEqual({}, writer.clone_errors)

    @patch("AddonCatalogCacheCreator.time.sleep")
    @patch("AddonCatalogCacheCreator.subprocess.run")
    @patch("AddonCatalogCacheCreator.CacheWriter.fetch_and_reset")
    def test_clone_or_update_raises_when_update_and_reclone_both_fail(
        self, mock_fetch_and_reset, mock_run, mock_sleep
    ):
        """Only when the last-resort re-clone fails too is the addon reported as failed, and the
        copy that was there before is left alone."""
        mock_fetch_and_reset.side_effect = RuntimeError("persistent failure")
        mock_run.return_value.returncode = 1
        clone_path = os.path.join(os.getcwd(), "TestMod")
        self.fake_fs().create_file(os.path.join(clone_path, ".git", "HEAD"), contents="stale\n")
        writer = accc.CacheWriter()
        with self.assertRaises(RuntimeError):
            writer.clone_or_update("TestMod", "https://some.url", "main")
        self.assertEqual(accc.MAX_ATTEMPTS, mock_fetch_and_reset.call_count)
        self.assertEqual(accc.MAX_ATTEMPTS, mock_run.call_count)
        self.assertIn("TestMod", writer.clone_errors)
        self.assertIn("re-cloning it failed too", writer.clone_errors["TestMod"])

    @patch("AddonCatalogCacheCreator.time.sleep")
    @patch("AddonCatalogCacheCreator.CacheWriter.sync_remote_url")
    @patch("AddonCatalogCacheCreator.subprocess.run")
    def test_clone_or_update_does_not_retry_timeouts(self, mock_run, _, mock_sleep):
        """A repo that is too large to index costs one fetch and one clone, not three of each."""
        mock_run.side_effect = accc.subprocess.TimeoutExpired("git", 1)
        self.fake_fs().create_dir(os.path.join(os.getcwd(), "TestMod", ".git"))
        writer = accc.CacheWriter()
        with self.assertRaises(RuntimeError):
            writer.clone_or_update("TestMod", "https://some.url", "main")
        self.assertEqual(2, mock_run.call_count)
        mock_sleep.assert_not_called()

    @patch("AddonCatalogCacheCreator.subprocess.run")
    def test_sparse_clone_update_uses_fetch_and_reset(self, mock_run):
        """An existing sparse clone is updated by fetching and resetting, not by pulling."""
        mock_run.return_value.returncode = 0
        self.fake_fs().create_dir(os.path.join(os.getcwd(), "TestMod", ".git"))
        writer = accc.CacheWriter()
        writer.sparse_clone("TestMod", "https://some.url", "main", ["package.xml"])
        commands = self.issued_commands(mock_run)
        self.assertEqual(["git", "fetch", "--force", "--depth=1", "origin", "main"], commands[0])
        self.assertIn(["git", "reset", "--hard", "FETCH_HEAD", "--quiet"], commands)
        self.assertEqual({}, writer.clone_errors)

    @patch("AddonCatalogCacheCreator.subprocess.run")
    def test_add_to_sparse_clone_checks_out_without_network_access(self, mock_run):
        """New sparse checkout entries are taken from the commit that is already local."""
        mock_run.return_value.returncode = 0
        sparse_file = os.path.join(os.getcwd(), "TestMod", ".git", "info", "sparse-checkout")
        self.fake_fs().create_file(sparse_file, contents="package.xml\n")
        writer = accc.CacheWriter()
        writer.add_to_sparse_clone("TestMod", ["icon.svg"])
        commands = self.issued_commands(mock_run)
        self.assertEqual([["git", "read-tree", "-m", "-u", "HEAD"]], commands)
        with open(sparse_file, encoding="utf-8") as f:
            self.assertEqual("package.xml\n/icon.svg\n", f.read())

    @patch("AddonCatalogCacheCreator.subprocess.run")
    def test_new_sparse_clone_checks_out_only_top_level_files(self, mock_run):
        """The sparse checkout patterns of a new clone are anchored to the top of the repository,
        so a docs/requirements.txt file is not mistaken for the addon's requirements.txt."""

        def fake_run(command, **_):
            if command[:2] == ["git", "init"]:
                os.makedirs(os.path.join(".git", "info"))
            return MagicMock(returncode=0)

        mock_run.side_effect = fake_run
        writer = accc.CacheWriter()
        writer.sparse_clone("TestMod", "https://some.url", "main", ["package.xml", "metadata.txt"])
        sparse_file = os.path.join(os.getcwd(), "TestMod", ".git", "info", "sparse-checkout")
        with open(sparse_file, encoding="utf-8") as f:
            self.assertEqual("/package.xml\n/metadata.txt\n", f.read())
        self.assertEqual({}, writer.clone_errors)

    def test_sparse_checkout_patterns_are_anchored_and_normalized(self):
        """Relative paths in any common spelling become a single anchored sparse checkout pattern."""
        self.assertEqual(
            ["/package.xml", "/Resources/icon.svg", "/Resources/icon.svg", "/Resources/icon.svg"],
            accc.CacheWriter.sparse_checkout_patterns(
                [
                    "package.xml",
                    "./Resources/icon.svg",
                    "Resources\\icon.svg",
                    "/Resources/icon.svg",
                ]
            ),
        )

    def test_replace_directory_restores_the_old_copy_when_the_move_fails(self):
        """If the built directory can't be moved into place, the old one is put back: the cache
        must never be left with neither version."""
        self.fake_fs().create_file(os.path.join(os.getcwd(), "TestMod", "package.xml"))
        with self.assertRaises(RuntimeError):
            accc.CacheWriter._replace_directory("TestMod.new", "TestMod")
        self.assertTrue(os.path.exists(os.path.join(os.getcwd(), "TestMod", "package.xml")))
        self.assertFalse(os.path.exists(os.path.join(os.getcwd(), "TestMod.old")))
