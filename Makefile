PREFIX ?= $(HOME)/scripts
TDIR ?= $(PREFIX)/maildir_archive
PYTHON ?= python3

.PHONY: install install-clean
install:
	install -d "$(TDIR)/libexec"
	test -x "$(TDIR)/.venv/bin/python" || $(PYTHON) -m venv "$(TDIR)/.venv"
	install -m 750 archive-mails "$(TDIR)/archive-mails"
	install -m 640 cleanup-maildir.py mv-maildir.py "$(TDIR)/libexec/"
	install -m 750 python-launcher "$(TDIR)/cleanup-maildir.py"
	install -m 750 python-launcher "$(TDIR)/mv-maildir.py"

install-clean:
	$(PYTHON) -m venv --clear "$(TDIR)/.venv"
	$(MAKE) install
