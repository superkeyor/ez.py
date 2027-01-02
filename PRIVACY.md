# Privacy policy of ez

ez is a Python package that runs on your own computer. It has no server, no analytics and no advertising.

## Google data
If you sign in with Google, ez can use your Google Drive, Google Sheets and Google Calendar.

- **Use:** ez reads, creates, changes or deletes files, sheets and events only when a command or script that you run asks for it.
- **Transfer:** data goes directly between your computer and Google. The authors of ez do not receive it. ez does not sell it or pass it on.
- **Storage:** the sign-in token is saved in your own encrypted vault, if you use `ep`. Otherwise it is saved on your computer in `~/.config/ez/google_token.json`, or in the folder set with `EZ_CONFIG_DIR`. Files that you download are saved where you choose.

## Stop access
Remove ez at <https://myaccount.google.com/connections>, and delete `google_token.json`, or `GOOGLE_REFRESH_TOKEN` from your vault.

## Questions
Open an issue at <https://github.com/superkeyor/ez.py/issues>. Issues are public, so do not include private data.
