import mailbox
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]


class MaildirCommandTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def maildir(self, name):
        return mailbox.Maildir(self.root / name, create=True)

    def add_message(
        self,
        maildir,
        date,
        flags="S",
        mid="<test@example.org>",
        in_reply_to=None,
        references=(),
    ):
        msg = mailbox.MaildirMessage()
        msg["Date"] = date
        if mid is not None:
            msg["Message-ID"] = mid
        if in_reply_to is not None:
            msg["In-Reply-To"] = in_reply_to
        for value in references:
            msg["References"] = value
        msg.set_flags(flags)
        key = maildir.add(msg)
        maildir._refresh()
        path = Path(maildir._path) / maildir._toc[key]
        old = time.mktime((2020, 2, 3, 12, 0, 0, 0, 0, -1))
        os.utime(path, (old, old))
        return path

    def run_script(self, script, *args):
        return subprocess.run(
            [sys.executable, str(ROOT / script), *args], text=True, capture_output=True
        )

    def test_bad_empty_and_missing_dates_use_received_date(self):
        for date in ("invalid", "", None):
            with self.subTest(date=date):
                source_name = "source" + str(date)
                md = self.maildir(source_name)
                msg = mailbox.MaildirMessage()
                if date is not None:
                    msg["Date"] = date
                msg["Message-ID"] = "<date@example.org>"
                key = md.add(msg)
                md._refresh()
                path = Path(md._path) / md._toc[key]
                old = time.mktime((2020, 2, 3, 12, 0, 0, 0, 0, -1))
                os.utime(path, (old, old))
                result = self.run_script(
                    "cleanup-maildir.py",
                    "--maildir-root=" + str(self.root),
                    "--folder-prefix=",
                    "--archive-subfolder=archiv",
                    "--age=1",
                    "-d",
                    "3",
                    "archive",
                    source_name,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                target = self.root / (source_name + ".archiv.2020.02.03")
                self.assertEqual(len(mailbox.Maildir(target, create=False)), 1)
                self.assertEqual(
                    len(mailbox.Maildir(self.root / source_name, create=False)), 0
                )
                if date == "invalid":
                    self.assertIn("using received date", result.stderr)

    def test_valid_date_uses_zero_padded_month(self):
        md = self.maildir("source")
        self.add_message(md, "Tue, 02 Jan 2018 12:00:00 +0000")
        result = self.run_script(
            "cleanup-maildir.py",
            "--maildir-root=" + str(self.root),
            "--folder-prefix=",
            "--archive-subfolder=archiv",
            "--age=1",
            "-d",
            "2",
            "archive",
            "source",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            len(mailbox.Maildir(self.root / "source.archiv.2018.01", create=False)), 1
        )

    def test_archive_preserves_custom_and_standard_flags(self):
        md = self.maildir("source")
        path = self.add_message(md, "Tue, 02 Jan 2018 12:00:00 +0000", "FSa")
        path.rename(path.with_name(path.name.replace(":2,FSa", ":2,aFS")))
        result = self.run_script(
            "cleanup-maildir.py",
            "--maildir-root=" + str(self.root),
            "--folder-prefix=",
            "--archive-subfolder=archiv",
            "--age=1",
            "-d",
            "1",
            "archive",
            "source",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        dest = mailbox.Maildir(self.root / "source.archiv.2018", create=False)
        self.assertEqual(set(next(iter(dest)).get_flags()), set("aFS"))

    def test_move_preserves_flags_and_trial_run_leaves_files_alone(self):
        md = self.maildir("source")
        src = self.add_message(md, "Tue, 02 Jan 2018 12:00:00 +0000", "FSa")
        args = ("--maildir-root=" + str(self.root), "--age=1", "source", "destination")
        trial = self.run_script("mv-maildir.py", "-n", *args)
        self.assertEqual(trial.returncode, 0, trial.stderr)
        self.assertTrue(src.exists())
        self.assertFalse((self.root / "destination").exists())
        result = self.run_script("mv-maildir.py", "-q", *args)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertFalse(src.exists())
        dest = mailbox.Maildir(self.root / "destination", create=False)
        self.assertEqual(len(dest), 1)
        self.assertEqual(set(next(iter(dest)).get_flags()), set("FSa"))

    def test_move_respects_age_and_unread_protection(self):
        md = self.maildir("source")
        self.add_message(md, "Tue, 02 Jan 2018 12:00:00 +0000", "", "<unread>")
        self.add_message(md, "Tue, 02 Jan 2018 12:00:00 +0000", "S", "<old>")
        fresh = self.add_message(md, "Tue, 02 Jan 2018 12:00:00 +0000", "S", "<fresh>")
        os.utime(fresh, None)
        result = self.run_script(
            "mv-maildir.py",
            "--maildir-root=" + str(self.root),
            "--age=90",
            "-u",
            "source",
            "destination",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        remaining = mailbox.Maildir(self.root / "source", create=False)
        self.assertCountEqual(
            [msg["Message-ID"] for msg in remaining], ["<unread>", "<fresh>"]
        )
        dest = mailbox.Maildir(self.root / "destination", create=False)
        self.assertEqual([msg["Message-ID"] for msg in dest], ["<old>"])

    def test_cleanup_protects_connected_threads_and_messages_without_ids(self):
        date = "Tue, 02 Jan 2018 12:00:00 +0000"
        for option, protected_flags in (("-k", "FSa"), ("-u", "a")):
            with self.subTest(option=option):
                source = "source" + option
                md = self.maildir(source)
                root = self.add_message(
                    md, date, protected_flags, "<root>", in_reply_to="<via-references>"
                )
                if option == "-k":
                    root.rename(root.with_name(root.name.replace(":2,FSa", ":2,aFS")))
                self.add_message(md, date, "S", "<reply>", in_reply_to="  <root>  ")
                self.add_message(
                    md,
                    date,
                    "S",
                    "<via-references>",
                    references=("<missing> <reply>", "<other>"),
                )
                self.add_message(
                    md, date, "S", "<references-only>", references=("<other>",)
                )
                self.add_message(md, date, "S", None, references=("<root>",))
                self.add_message(md, date, protected_flags, None)
                self.add_message(md, date, "S", "<unrelated>")
                result = self.run_script(
                    "cleanup-maildir.py",
                    "--maildir-root=" + str(self.root),
                    "--folder-prefix=",
                    "--age=1",
                    option,
                    "delete",
                    source,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                remaining = mailbox.Maildir(self.root / source, create=False)
                self.assertCountEqual(
                    [msg["Message-ID"] for msg in remaining],
                    [
                        "<root>",
                        "<reply>",
                        "<via-references>",
                        "<references-only>",
                        None,
                        None,
                    ],
                )

    def test_protected_message_without_id_protects_its_referenced_thread(self):
        date = "Tue, 02 Jan 2018 12:00:00 +0000"
        md = self.maildir("source")
        self.add_message(md, date, "F", None, references=("<missing> <root>",))
        self.add_message(md, date, "S", "<root>")
        self.add_message(md, date, "S", "<unrelated>")
        result = self.run_script(
            "cleanup-maildir.py",
            "--maildir-root=" + str(self.root),
            "--folder-prefix=",
            "--age=1",
            "-k",
            "delete",
            "source",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        remaining = mailbox.Maildir(self.root / "source", create=False)
        self.assertCountEqual(
            [msg["Message-ID"] for msg in remaining], [None, "<root>"]
        )

    def test_move_protects_connected_threads(self):
        date = "Tue, 02 Jan 2018 12:00:00 +0000"
        md = self.maildir("source")
        self.add_message(md, date, "FS", "<root>")
        self.add_message(md, date, "S", "<reply>", in_reply_to="<root>")
        self.add_message(md, date, "S", "<unrelated>")
        result = self.run_script(
            "mv-maildir.py",
            "--maildir-root=" + str(self.root),
            "--age=1",
            "-k",
            "source",
            "destination",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        remaining = mailbox.Maildir(self.root / "source", create=False)
        self.assertCountEqual(
            [msg["Message-ID"] for msg in remaining], ["<root>", "<reply>"]
        )
        dest = mailbox.Maildir(self.root / "destination", create=False)
        self.assertEqual([msg["Message-ID"] for msg in dest], ["<unrelated>"])

    def test_long_thread_does_not_exceed_recursion_limit(self):
        date = "Tue, 02 Jan 2018 12:00:00 +0000"
        md = self.maildir("source")
        self.add_message(md, date, "FS", "<0>")
        for i in range(1, 1100):
            self.add_message(md, date, "S", "<%s>" % i, in_reply_to="<%s>" % (i - 1))
        self.add_message(md, date, "S", "<unrelated>")
        result = self.run_script(
            "cleanup-maildir.py",
            "--maildir-root=" + str(self.root),
            "--folder-prefix=",
            "--age=1",
            "-k",
            "delete",
            "source",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(mailbox.Maildir(self.root / "source", create=False)), 1100)

    def test_move_rejects_missing_or_identical_source(self):
        result = self.run_script(
            "mv-maildir.py",
            "--maildir-root=" + str(self.root),
            "missing",
            "destination",
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.root / "missing").exists())
        self.maildir("source")
        result = self.run_script(
            "mv-maildir.py", "--maildir-root=" + str(self.root), "source", "source"
        )
        self.assertNotEqual(result.returncode, 0)

    def test_archive_wrapper_handles_spaces_in_folder_and_script_paths(self):
        home = self.root / "home with spaces"
        home.mkdir()
        base = home / "Maildir"
        mailbox.Maildir(base, create=True)
        mailbox.Maildir(base / ".folder with spaces", create=True)
        scripts = self.root / "scripts with spaces"
        scripts.mkdir()
        shutil.copy(ROOT / "archive-mails", scripts / "archive-mails")
        receiver = scripts / "cleanup-maildir.py"
        receiver.write_text(
            '#!/bin/sh\nprintf "%s\\n" "$@" >> "$LOG"\nprintf "%s\\n" END >> "$LOG"\n'
        )
        receiver.chmod(0o755)
        log = self.root / "args"
        env = dict(os.environ, HOME=str(home), LOG=str(log))
        result = subprocess.run(
            ["sh", str(scripts / "archive-mails")],
            cwd=self.root,
            env=env,
            text=True,
            capture_output=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        calls = log.read_text().split("END\n")
        folders = [call.splitlines()[-1] for call in calls if call.splitlines()]
        self.assertCountEqual(folders, ["INBOX", ".folder with spaces"])
        receiver.write_text("#!/bin/sh\nexit 1\n")
        result = subprocess.run(
            ["sh", str(scripts / "archive-mails")],
            cwd=self.root,
            env=env,
            text=True,
            capture_output=True,
        )
        self.assertNotEqual(result.returncode, 0)


if __name__ == "__main__":
    unittest.main()
