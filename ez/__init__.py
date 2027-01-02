"""Easy commands for files, data, documents, the desktop and cloud services, on macOS, Linux and Windows.

import ez, then ez.ls("*.txt"). ez.guide() explains how to use it, and ez.guide("pdf") finds functions.
from ez import * gives the classes, ep, the office_ functions, the converters such as docx2md, and common modules such as pd and np.
"""

import datetime
import io
import json
import os
import platform
import random
import re
import sqlite3
import string
import sys
from typing import TYPE_CHECKING
import urllib.parse as urlparse

from .data import (mergep, readj, readk, readp, readplist, readt, readx, retry, rget, savej, savek, savep, savet, savew, savex, savexlist,
                   writej, writek, writep, writet, writew, writex, writexlist, xlcolconv)
from .desktop import (applescript_finder_alias, applescript_preview_moveactive, cf, click, getclip, getkmvar, menubar, msgbox, open,
                      position, runkm, scroll, send, setclip, setkmvar, vx)
from .dropbox import DBox
from .files import (abspath, basename, cd, cleanpath, clorox, clx, cp, csd, csf, cwd, dirname, exists, expanduser, extpath, fls, flsd,
                    fp, fullpath, gapfile, hashes, isdir, isfile, joinpath, jp, lns, ls, lsd, mkdir, mv, parentdir, pr, pwd, realpath,
                    rm, rn, sp, splitext, splitpath, trash, tree, xp)
from .google import GCal, GDrive, GSheet
from .mail import Mail, notify
from .markdown import docx2md, pdf2md, pdfann2md, pptx2md, xlsx2md
from .office import (img2gif, office_pdf_autoname, office_pdf_bookmarkrm, office_pdf_compress, office_pdf_crop, office_pdf_from,
                     office_pdf_merge, office_pdf_ocr, office_pdf_unlock, office_replace, office_replace_font, pdf2gif)
from .secrets import ep, getpassword, setpassword
from .shell import (applescript, beep, debug, error, getos, guide, logoff, logon, pause, pprint, require, rscript, run, sleep, ver,
                    version, wait, where, which)
from .text import encoding_convert, encoding_detect, hanzifreq, pinyinauthor, trim
from .values import (JDict, Moment, compare, duplicated, iff, ifelse, intersect, isempty, keygen, num, round2, setdiff, setdiff2, union,
                     unique)

if TYPE_CHECKING:
    from bs4 import BeautifulSoup
    import numpy as np
    import pandas as pd
    import requests

# What from ez import * gives. Short names such as ls or run stay out, because they could replace something of yours.
__all__ = [
    "JDict", "Moment", "GDrive", "GSheet", "GCal", "DBox", "Mail", "ep",
    "office_replace", "office_replace_font", "office_pdf_from", "office_pdf_unlock", "office_pdf_crop", "office_pdf_compress",
    "office_pdf_merge", "office_pdf_ocr", "office_pdf_autoname", "office_pdf_bookmarkrm",
    "docx2md", "pptx2md", "xlsx2md", "pdf2md", "pdfann2md", "pdf2gif", "img2gif",
    "pd", "np", "requests", "BeautifulSoup",
    "datetime", "io", "json", "os", "platform", "random", "re", "sqlite3", "string", "sys", "urlparse",
]


def __getattr__(name):
    """Load the large packages only when they are used, because pandas alone takes most of a second."""
    from importlib import import_module
    if name == "__version__":
        from ._core import version as installed
        value = installed()
    elif name == "BeautifulSoup":
        value = import_module("bs4").BeautifulSoup
    elif name in ("pd", "np", "requests"):
        value = import_module({"pd": "pandas", "np": "numpy"}.get(name, name))
    else:
        raise AttributeError(f"module 'ez' has no attribute {name!r}")
    globals()[name] = value
    return value
