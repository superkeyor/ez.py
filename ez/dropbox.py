"""Dropbox."""

import os

from ._core import absolute, replace_file
from .secrets import ep


def _client():
    """Sign in. Tests replace this function."""
    import dropbox
    return dropbox.Dropbox(ep("DROPBOX_ACCESS_TOKEN"))


class DBox:
    """Your Dropbox. Paths start with a slash, such as "/Investment/data.json".

    dbox = DBox()
    dbox.upload("data.json", "/Investment/data.json")
    dbox.download("/Investment/data.json")
    """

    def __init__(self):
        self.client = _client()

    def _entries(self, folder, recursive, folders):
        result = self.client.files_list_folder("" if folder == "/" else folder, recursive=recursive, limit=2000)
        entries = list(result.entries)
        while result.has_more:
            result = self.client.files_list_folder_continue(result.cursor)
            entries += result.entries
        kind = "FolderMetadata" if folders else "FileMetadata"
        return [[entry.path_display, entry.name] for entry in entries if type(entry).__name__ == kind]

    def ls(self, folder: str = "/", recursive: bool = False) -> list:
        """List the files in a folder as [path, name]. recursive: also in its subfolders."""
        return self._entries(folder, recursive, folders=False)

    def lsd(self, folder: str = "/", recursive: bool = False) -> list:
        """List the folders in a folder as [path, name]. recursive: at every level."""
        return self._entries(folder, recursive, folders=True)

    def upload(self, file: str, cloudfile: str | None = None) -> None:
        """Upload a file of up to 150 MB, replacing one of the same name.

        With only a Dropbox path, the file of this name in the current folder is taken.
        """
        import dropbox
        if cloudfile is None:
            file, cloudfile = os.path.basename(file), file
        with open(absolute(file), "rb") as stream:
            self.client.files_upload(stream.read(), cloudfile, dropbox.files.WriteMode.overwrite, mute=True)

    def download(self, cloudfile: str, file: str | None = None) -> str:
        """Download a file, by default into the current folder, and return the local path."""
        file = os.path.basename(cloudfile) if file is None else file
        content = self.client.files_download(cloudfile)[1].content
        replace_file(absolute(file), lambda stream: stream.write(content))
        return file

    def delete(self, path: str) -> None:
        """Delete a file, or a folder with all that is in it. Dropbox keeps it for some time under Deleted files."""
        self.client.files_delete_v2(path)

    def space(self) -> list:
        """Return [free, used, total] in GB."""
        usage = self.client.users_get_space_usage()
        used, total = usage.used / 1024**3, usage.allocation.get_individual().allocated / 1024**3
        return [round(total - used, 2), round(used, 2), round(total, 2)]
