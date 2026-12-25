# courier_maildir_backup

In the need for a way to backup my maildir i found https://gist.github.com/fwenzel/280896 by fwenzel and https://gist.github.com/pkern/3730543 which based on that by pkern. 

These scripts do a really big part of what i needed: Separating my huge maildir folders into archive-folders by year and month in order to tar.gz-backup them separately (low frequency) from my new mails (which i rsync high frequently). This greatly reduces the rsync overhead for the not-changing part of my maildir. I just exclude the .archive. folders from the rsync and use local tar-bzip2 backup mechanism for those (with something like debian backup-manager)

I created this repo for the case, i need to modify parts of this in the future and in order to ease deployment on more machines. 

## Installation

Python 3.10 or later and `venv` are required. Run `make install` to
install the scripts into `~/scripts/maildir_archive` and create a private
virtual environment. No third-party packages are required. Repeat `make install`
to update the scripts while reusing the environment. Run `make install-clean` to clear
and recreate that environment before installing. The target directory can be
overridden with `make install TDIR=/path/to/maildir_archive`.

The installed `archive-mails`, `cleanup-maildir.py`, and `mv-maildir.py`
commands use that environment automatically. The `archive-mails` cron command
can continue to use its existing path.

The cleanup command uses a message's received timestamp if its Date header is
missing or invalid; it warns about invalid dates. Archive month and day
directories use two digits. Existing unpadded directories are not renamed.
The `-k` and `-u` options protect connected threads using Message-ID,
In-Reply-To and References headers. Flagged or unread messages are also
protected when they have no Message-ID.

For development, run `python -m unittest discover -s tests`.
