"""ez/dropbox.py with Dropbox's real client. Only its methods that use the network are replaced."""

from pathlib import Path
import types
import unittest
from unittest.mock import MagicMock, create_autospec

import dropbox

from support import EzTestCase, ez
import ez.dropbox


class DropboxTests(EzTestCase):
    def setUp(self):
        super().setUp()
        self.client = create_autospec(dropbox.Dropbox, instance=True)
        self.patch(ez.dropbox, "_client", lambda: self.client)
        self.dbox = ez.DBox()

    def test_space(self):
        usage = self.client.users_get_space_usage.return_value = MagicMock(used=1024 ** 3)
        usage.allocation.get_individual.return_value.allocated = 3 * 1024 ** 3
        self.assertEqual(self.dbox.space(), [2, 1, 3])

    def test_upload(self):
        self.write("a.txt", "A")
        self.dbox.upload("/cloud/a.txt")
        self.dbox.upload(self.path("a.txt"), "/cloud/b.txt")
        self.assertEqual([call.args for call in self.client.files_upload.call_args_list],
                         [(b"A", name, dropbox.files.WriteMode.overwrite) for name in ("/cloud/a.txt", "/cloud/b.txt")])

    def test_download(self):
        self.client.files_download.return_value = (None, types.SimpleNamespace(content=b"data"))
        self.assertEqual(self.dbox.download("/cloud/a.txt"), "a.txt")
        self.assertEqual(self.dbox.download("/cloud/a.txt", self.path("b.txt")), self.path("b.txt"))
        self.assertEqual((Path("a.txt").read_bytes(), Path("b.txt").read_bytes()), (b"data", b"data"))

    def test_a_failed_download_keeps_the_old_file(self):
        self.write("a.txt", "old")
        self.client.files_download.side_effect = RuntimeError("gone")
        with self.assertRaisesRegex(RuntimeError, "gone"):
            self.dbox.download("/cloud/a.txt")
        self.assertEqual(Path("a.txt").read_text(), "old")

    def test_ls_and_lsd_follow_pages(self):
        file = dropbox.files.FileMetadata(name="a", path_display="/f/a")
        folder = dropbox.files.FolderMetadata(name="b", path_display="/f/b")
        self.client.files_list_folder.side_effect = lambda *args, **kwargs: types.SimpleNamespace(entries=[file], has_more=True, cursor="next")
        self.client.files_list_folder_continue.return_value = types.SimpleNamespace(entries=[folder], has_more=False)
        self.assertEqual((self.dbox.ls("/f"), self.dbox.lsd("/f", recursive=True)), ([["/f/a", "a"]], [["/f/b", "b"]]))
        self.client.files_list_folder_continue.assert_called_with("next")
        self.assertTrue(self.client.files_list_folder.call_args.kwargs["recursive"])
        self.dbox.ls()
        self.assertEqual(self.client.files_list_folder.call_args.args[0], "")

    def test_delete(self):
        self.dbox.delete("/cloud/a.txt")
        self.client.files_delete_v2.assert_called_once_with("/cloud/a.txt")

    def test_the_real_client_has_these_methods(self):
        for name in ("files_list_folder", "files_list_folder_continue", "files_upload", "files_download", "files_delete_v2", "users_get_space_usage"):
            self.assertTrue(callable(getattr(dropbox.Dropbox, name)))


if __name__ == "__main__":
    unittest.main()
