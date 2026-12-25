#!/usr/bin/python3
"""Move old messages between Maildir folders."""

import argparse
import importlib.util
import logging
import mailbox
import os
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "maildir_cleanup", Path(__file__).with_name("cleanup-maildir.py")
)
cleanup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cleanup)


class MaildirMover(cleanup.MaildirCleaner):
    def move(self, src, dst, min_age):
        if not os.path.isdir(src):
            raise FileNotFoundError("Source Maildir does not exist: %s" % src)
        if not self.isTrialRun:
            for subdir in ("tmp", "new", "cur"):
                os.makedirs(os.path.join(src, subdir), mode=0o700, exist_ok=True)

        self.folderBase = src
        if self.keepFlaggedThreads or self.keepUnreadThreads:
            self.scanSubjects("INBOX")

        maildir = mailbox.Maildir(src, factory=self.messageFactory, create=False)
        writer = cleanup.MaildirWriter()
        for key, msg in maildir.items():
            msg.parsePath(src, maildir._toc[key])
            if (
                self.isProtected(msg)
                or msg.getAge() < min_age
                or (self.keepRead and not msg.isNew())
            ):
                continue
            self.log(
                logging.INFO,
                "%sMoving to %s" % ("(Not really) " if self.isTrialRun else "", dst),
                msg,
            )
            if not self.isTrialRun:
                if not os.path.exists(dst):
                    cleanup.mkMaildir(dst)
                writer.deliver(msg, dst)
                os.unlink(os.path.join(msg.path, msg.filename))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("-q", "--quiet", action="store_true")
    parser.add_argument("-v", "--verbose", action="store_true")
    parser.add_argument("-n", "--trial-run", action="store_true")
    parser.add_argument("-a", "--age", type=int, default=14)
    parser.add_argument("-k", "--keep-flagged-threads", action="store_true")
    parser.add_argument("-u", "--keep-unread-threads", action="store_true")
    parser.add_argument("-r", "--keep-read", action="store_true")
    parser.add_argument(
        "--maildir-root", default=os.path.join(os.path.expanduser("~"), "Maildir")
    )
    parser.add_argument("--version", action="version", version=cleanup.__version__)
    parser.add_argument("source")
    parser.add_argument("destination")
    args = parser.parse_args()

    level = (
        logging.DEBUG
        if args.verbose
        else logging.WARNING if args.quiet else logging.INFO
    )
    logging.basicConfig(level=level)
    logging.disable(level - 1)
    src = (
        args.maildir_root
        if args.source == "INBOX"
        else os.path.join(args.maildir_root, args.source)
    )
    dst = (
        args.maildir_root
        if args.destination == "INBOX"
        else os.path.join(args.maildir_root, args.destination)
    )
    if os.path.realpath(src) == os.path.realpath(dst):
        parser.error("source and destination must be different")

    mover = MaildirMover()
    mover.isTrialRun = args.trial_run
    mover.keepFlaggedThreads = args.keep_flagged_threads
    mover.keepUnreadThreads = args.keep_unread_threads
    mover.keepRead = args.keep_read
    mover.move(src, dst, args.age)


if __name__ == "__main__":
    main()
