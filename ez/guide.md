# Using ez

For people and AI agents. ez makes files, commands, data, documents, mail and cloud services easy from Python, on macOS, Linux and Windows. The Python code below runs as a test of ez, so it works as written. Blocks that need an account or a program are marked `notest`.

## Find a function

```python
import ez
ez.guide("pdf")       # all functions about a topic
ez.guide("readx")     # the full help of one function
```

From a shell: `python -m ez guide pdf`

## Import

- `import ez`, then `ez.ls()`. This always works, and is best in programs.
- `from ez import *` gives the classes (`GDrive GSheet GCal DBox Mail JDict Moment`), `ep`, all `office_...` functions, all converters such as `docx2md`, and common modules: `pd np requests BeautifulSoup os sys re json datetime ...`. Short names such as `ls`, `run` or `rm` are not in it, because they could replace yours. Write `ez.ls`.

## Files

```python
ez.mkdir("project/data")
ez.savet(["name,n", "Ann,1", "Bo,2"], "project/data/a.csv")
ez.cp("project/data/a.csv", "project/b.csv")          # an existing file is replaced
ez.cp("project", "copy")                              # copy is new: it becomes a copy of project
ez.mv(["copy/b.csv", "copy/data/a.csv"], "all/")      # a slash at the end: a folder, made if needed
ez.rn("all/a.csv", "all/c.csv")

ez.ls()                                               # all files in the current folder
ez.ls("all")                                          # a folder alone: all files in it
ez.ls("*.csv", "all")                                 # full paths
ez.fls("*.csv")                                       # with all subfolders
ez.lsd()                                              # folders, names only
ez.ls(regex=r"^[bc]\.csv$", folder="all")             # a regular expression has to be named

folder, name, extension = ez.splitpath("all/c.csv")
ez.rm(["copy", "all"])                                # deletes at once; ez.trash moves to the trash
```

- `~`, `$VAR` and wildcards work in every path. A name that exists exactly as written comes before a wildcard.
- `ez.debug(1)` turns on simulation: `cp mv rn rm trash mkdir lns clorox run applescript rscript send click scroll` only print what they would do. All others still act, such as `save...`, `office_...`, mail and cloud. `ez.debug(0)` turns it off. `cp`, `mv`, `run`, `applescript` and `rscript` also take `debug=True`.

### Where `cp` and `mv` put things

`a` is a folder, `a.txt` a file. **A slash at the end always means: put it inside.**

| Command | `b` is new | `b` is a folder already |
|---|---|---|
| `cp("a.txt", "b")` | `b/a.txt` | `b/a.txt` |
| `mv("a.txt", "b")` | `b/a.txt` | `b/a.txt` |
| `cp("a", "b")` | `b`, a copy of `a` | `b/a` |
| `mv("a", "b")` | `b`, the renamed `a` | `b/a` |
| `cp("a", "b/")` | `b/a` | `b/a` |
| `mv("a", "b/")` | `b/a` | `b/a` |

- One file and a new name: with an extension, such as `b.txt`, it is the new file's name. Without one, such as `b`, it is a folder. To give a file a name without extension, use `rn("a.txt", "b")`.
- A new folder with a dot in its name needs the slash for a file: `cp("a.txt", "v1.2/")`.
- Several sources always go into a folder. A name such as `all.txt` for them is an error.
- `mv("a.txt", "b.txt")` and `cp` replace an existing file without asking. `mv` into a folder that has a file of that name is an error, and so is a folder that is there already: folders are never merged.
- `rn` renames. If the new name is an existing folder, the item moves into it.

### Compared with the shell

| | ez | Shell |
|---|---|---|
| missing folders in a destination, or in `mkdir` | are made | error |
| `rm` | also deletes folders, for good and without asking; what does not exist is ignored | needs `-r` and `-f` |
| `trash` | as `rm`, but to the trash | |
| `cp`, `mv`, `rn` of a name that does not exist | error, before anything is changed | error |
| a wildcard without a match, or an empty name | nothing happens | error |
| `ls` | files only; `lsd` lists folders, by name only | both |
| `cd()` | to the folder of the running script, as `cd(csd())` | home folder |

## Commands

Write `t"..."`, not `f"..."`, and no quotes around `{value}`: ez quotes each value itself, also with spaces, apostrophes and `$`.

```python
name = "it's $5.txt"
ez.savet(["hello"], name)
code = ez.run(t"echo {name}")                         # shows the output, returns the exit code
text = ez.run(t"echo {name}", capture=True)           # returns the output; an error if the command fails
```

```python notest
ez.run(t"ffmpeg -i {source} {target}")
ez.run(t"rm {files}")                                 # a list becomes several arguments
ez.applescript(t"tell application {app} to activate")
answer = ez.rscript(t"cat(mean({numbers}))", capture=True)
```

- `run` does not stop your script when a command fails: check the exit code, or use `capture=True`.
- `{x:raw}` puts in a piece of code without quotes. For normal text, such as messages and file names, use `f"..."`.

## Data

```python
ez.savex([["Ann", 1], ["Bo", 2.5]], "a.xlsx", header=["name", "n"])
ez.readx("a.xlsx")                                    # [["Ann", 1], ["Bo", 2.5]]; the header is left out
ez.readx("a.xlsx", r=None, c=0)                       # the first column with its header; numbers count from 0
ez.savej({"a": 1}, "a.json")
ez.readj("a.json")["a"]
ez.readt("project/data/a.csv")                        # lines, each with its line break

df = ez.pd.DataFrame({"n": [1, 2]})
ez.savexlist([df, df], "two sheets.xlsx")
```

- `readx` returns lists. For a table with columns, use `pd.read_excel`. Its rows `r` and columns `c` count from 0:

| `r` | Rows |
|---|---|
| `[1,]`, the default | from the second row to the end, without the header |
| `[1, 2]` | only the second and the third row |
| `1` | the second row, as a simple list |
| `None` | all |

- `savex` and the other `save...` functions replace an existing file.
- `num("3.7")` and `num(3.7)` are 3.7, and `num("abc")` is `pd.NA`, not an error. `isempty(0)` is False.
- `hashes("a.zip")` prints a file's checksums. `hashes(text="...")` returns a salted hash of a text, different each time; check it with `hashes(reference=HASH, text="...")`.
- `ez.rget(url)` gives JSON or text and tries again when the server is busy. `ez.rget(url, "a.zip")` saves a file.

```python
now = ez.Moment()                                     # your local time; ez.Moment("America/New_York") for New York
now.datestr, now.year, now.shift(days=-1).format("%Y%m%d")
ez.Moment.parse("2026-12-25 18:30", tz="America/New_York").convert("Asia/Shanghai").time
```

## Office, PDF and Markdown

`office_ACTION` changes an Office file, `office_pdf_ACTION` a PDF, `KIND2KIND` converts.

```python
ez.savew(["Dear NAME", "Bye"], "letter.docx")
ez.office_replace("letter.docx", {"NAME": "Ann"}, "ann.docx")   # without a third argument the file itself changes
```

```python notest
ez.office_pdf_from("ann.docx")                        # ann.pdf, by Microsoft Office (Mac, with the tool vba) or LibreOffice
ez.office_pdf_merge(["a.pdf", "b.pdf"], out="all.pdf")
ez.office_pdf_ocr("scan.pdf")                          # scan_ocr.pdf, with text that can be searched (Mac)
text = ez.docx2md("ann.docx", out="ann.md")           # also pptx2md xlsx2md pdf2md, and in the Terminal: docx2md ann.docx
ez.pdfann2md("paper.pdf")                             # what is highlighted, and the notes
```

- In `office_replace`, the search text is a regular expression: write `\.` for a dot.
- `office_pdf_unlock`, `_crop`, `_compress`, `_ocr` and `_bookmarkrm` make a new file beside the old one. `office_pdf_autoname` renames the file.
- The converters return the text. Without `out` they also print it. An existing `out` is an error without `overwrite=True`.
- `pdfann2md(folder, "notes.md")` keeps one section for each PDF in the notes. Run it again at any time: only sections with new marks change. The PDFs are never changed.
  Your own notes are safe below the quote of a section, or as a comment on the marked text in the PDF; inside the quote they are overwritten.
  `heading=` and `link=` take functions of the path of a PDF, for your own headings, and for links that work on another computer.
- `office_pdf_ocr` adds invisible text to scanned pages, so that they can be searched and highlighted. It works only on a Mac; the new PDF works everywhere.

## Passwords, mail and cloud

`ez.ep("NAME")` returns a secret from the vault of the tool `ep` (its file ez.env), in a Docker container from the mounted file /run/secrets/ez.env, or else from the environment. Never print it.

```python notest
box = ez.Mail()                                       # Gmail; ez.Mail("ymail") for Yahoo
box.send("a@example.com", "Subject", "Text or <b>HTML</b>", attachments=["a.pdf"])
box.send("a@example.com", "Report", text=output)      # text is shown exactly as it is
for mail in box.get(days=7, sender="boss@example.com"):
    print(mail["date"], mail["subject"], mail["message"])
ez.notify("Download failed", details)                 # a push to the user's own phone; via="mail" for a mail

gd = ez.GDrive()
gd.upload("report.docx", folder_id)                   # replaces a file with this name in this folder
gd.download(file_id, "report.docx")

jan = ez.GSheet("https://docs.google.com/spreadsheets/d/...", "Jan")
feb = jan.sheet("Feb")                                # another sheet; jan stays what it is
df = jan.df()                                         # the table as a dataframe; jan.values: rows of texts, as you see them
jan.get("C3:N30", raw=True)                           # numbers instead of "$1,200.50"
jan.update("G1", "Ann")                               # one value, a row, rows, or a dataframe
jan.append(["Ann", 5])                                # below the last row

ez.GCal().add("Call", datetime.datetime(2026, 12, 31, 18), minutes_before_popup_reminder=10)
ez.DBox().download("/folder/data.json")
```

- `Mail.get` reads only unread mails, marks them as read, and saves attachments in the current folder. `mark_seen=False` and `attachments=False` change this.
- The names in ep: all in ez.env: `GOOGLE_KEY DROPBOX_ACCESS_TOKEN`; for `Mail()`, `GMAIL_EMAIL GMAIL_PASSWORD` and, if wanted, the sender's `GMAIL_NAME`; for `Mail("ymail")`, `YMAIL_...`; for another account, `Mail("work")`, `WORK_...`. A login that is not there is read from the account's own file, such as gmail.env. Short names, `EMAIL PASSWORD NAME`, also work in that file, and in ez.env for Gmail or Yahoo, whichever the address is at.
- Each use of a `GSheet` asks Google, at most 60 times a minute. Keep a result that you need again: `rows = jan.values`.
- Google opens the browser for the first sign-in, one for Drive, Sheets and Calendar. The token is kept in ep, as `GOOGLE_REFRESH_TOKEN` in ez.env, or without a vault in `~/.config/ez`.

## Desktop

```python notest
ez.setclip("text"); ez.getclip()
ez.send("cmd+s")                                      # keys; ez.send(text="abc") types a text exactly
ez.click(200, 300)
ez.open("a.pdf")
```

## For agents

- These act outside your folder, so ask the user first: `Mail.send`, `notify`, `GDrive`, `DBox`, `GSheet` and `GCal` when they write, `rm`, `office_pdf_autoname`, `require` (installs a package), `send` and `click`.
- Functions print little and return their result. `ls` and the readers print nothing.
- A wrong kind of argument is a `TypeError` that names it, such as `ls: folder should be a string, got int`.
- Use Python itself for `sort`, `join`, regular expressions and random numbers. ez has no functions for them.
