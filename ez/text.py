"""Text, Chinese characters and text encodings."""

import re

from ._core import Flag, PathArg, Whole, absolute, typed


@typed
def trim(x: str, how: str = "all", chars: str | None = None) -> str:
    """Remove spaces, tabs and line breaks around a text.

    how: "left" at the start, "right" at the end, "both", or "all": both, and several between words become one.
    chars: the characters to remove instead, such as "_-".
    """
    strip = {"left": x.lstrip, "right": x.rstrip, "both": x.strip}
    if how in strip:
        return strip[how](chars)
    if how != "all":
        raise ValueError("how must be 'left', 'right', 'both' or 'all'.")
    one = r"\s" if chars is None else f"[{re.escape(chars)}]"
    return re.sub(f"^{one}+|{one}+$", "", re.sub(f"({one}){one}+", r"\1", x))


@typed
def hanzifreq(filename: PathArg, size: Whole | None = 10, outfile: PathArg | None = None, encoding: str = "utf8") -> list:
    """Count how often each Chinese character occurs in a text file, without punctuation.

    size: print this many of the most frequent; None prints all.
    outfile: also save what is printed, as character,count. encoding: of the text file.
    Returns all as [(character, count)], most frequent first.
    """
    from collections import Counter

    with open(absolute(filename), encoding=encoding) as stream:
        found = Counter(character for line in stream for character in line
                        if "\u4e00" <= character <= "\u9fa5" or "\uf900" <= character <= "\ufa2d")
    result = sorted(found.items(), key=lambda item: item[1], reverse=True)
    shown = result[:size] if size else result
    print("\n".join(f"{character}\t{count}" for character, count in shown))
    if outfile is not None:
        with open(absolute(outfile), "w", encoding="utf-8", newline="") as stream:
            stream.write("\n".join(f"{character},{count}" for character, count in shown))
    return result


@typed
def pinyinauthor(names: str) -> str:
    """Write author names for an APA reference: "Yuan Zhang Zhu, Jian Zhu" becomes "Zhu, Y. Z., Zhu, J."

    Numbers are removed. More than seven authors become the first six, dots, and the last.
    """
    names = re.sub(r",{2,}", ",", re.sub(r"\d", "", trim(names)))
    people = []
    for name in names.split(", "):
        *given, family = name.split()
        people.append(", ".join([family.title()] + [" ".join(f"{part[0].upper()}." for part in given)] * bool(given)))
    if len(people) > 7:
        people = people[:6] + [". . . " + people[-1]]
    return ", ".join(people)


def _guess(content):
    """Guess the encoding of bytes, or return None."""
    from charset_normalizer import detect
    name = detect(content)["encoding"]
    return name.lower() if name else None


@typed
def encoding_detect(path: PathArg | None = None, n_lines: Whole = 20, *, text: str | bytes | None = None) -> str | None:
    """Guess the encoding of a file, such as "utf-8" or "gb18030". Returns None if it cannot.

    encoding_detect("a.txt")
    encoding_detect(text=content)   content: bytes, such as response.content; a normal text is always "ascii" or "utf-8"

    n_lines: how many lines of a file to read.
    """
    if (path is None) == (text is None):
        raise ValueError("Give either a file or text=...")
    if text is not None:
        return _guess(text.encode() if isinstance(text, str) else text)
    with open(absolute(path), "rb") as stream:
        return _guess(b"".join(stream.readline() for _ in range(n_lines)))


@typed
def encoding_convert(path: PathArg, source_encoding: str | None = None, backup: Flag = False) -> None:
    """Convert a text file to UTF-8, in place.

    source_encoding: its present encoding; without it, ez guesses. Short files are easily guessed wrong.
    backup: keep the original as NAME.bak.
    """
    import shutil
    from ._core import replace_file

    path = absolute(path)
    with open(path, "rb") as stream:
        content = stream.read()
    source_encoding = source_encoding or _guess(content)
    if source_encoding is None:
        print("I cannot guess source encoding (try GB2312 for MS-Windows?)", path)
        return
    print(source_encoding, path)
    converted = content.decode(source_encoding).encode("utf-8")
    if backup:
        shutil.copyfile(path, path + ".bak")
    if converted != content:
        replace_file(path, lambda stream: stream.write(converted))
