# owly-gui - development and packaging targets

SHELL := /bin/bash
VERSION := 0.1.0
EXT_UUID := owly-gui@rarroy2.github.io
PYTHON ?= python3
RPMTOP := $(CURDIR)/dist/rpmbuild
RPMDEF := --define "_topdir $(RPMTOP)"

.PHONY: all check compile test js spec desktop run run-safe install uninstall pack prepare-rpm rpm clean

all: check

check: compile test js spec desktop

compile:
	$(PYTHON) -m compileall -q owly_gui

test:
	$(PYTHON) -m unittest discover -s tests -v

js:
	@if command -v node >/dev/null 2>&1; then \
		tmp=$$(mktemp --suffix=.mjs); \
		cp extension/extension.js "$$tmp"; \
		node --check "$$tmp"; \
		rm -f "$$tmp"; \
	else \
		echo "node no encontrado; se omite la comprobación de extension.js"; \
	fi

spec:
	@if command -v rpmspec >/dev/null 2>&1; then \
		rpmspec -P packaging/owly-gui.spec >/dev/null; \
	else \
		echo "rpmspec no encontrado; se omite la comprobación del spec"; \
	fi

desktop:
	@if command -v desktop-file-validate >/dev/null 2>&1; then \
		desktop-file-validate data/io.github.rarroy2.OwlyGui.desktop; \
	fi

run:
	$(PYTHON) -m owly_gui

run-safe:
	$(PYTHON) -m owly_gui --no-radio

install:
	./install.sh

uninstall:
	./uninstall.sh

pack:
	@mkdir -p dist
	gnome-extensions pack --force --extra-source=icons --out-dir=dist extension
	@echo "empaquetado dist/$(EXT_UUID).shell-extension.zip"

prepare-rpm:
	@mkdir -p "$(RPMTOP)/SOURCES" "$(RPMTOP)/SPECS"
	tar --exclude=./.git --exclude=./dist --exclude='*/__pycache__' \
		--transform 's,^\.,owly-gui-$(VERSION),' \
		-czf "$(RPMTOP)/SOURCES/owly-gui-$(VERSION).tar.gz" .
	cp packaging/owly-gui.spec "$(RPMTOP)/SPECS/"

rpm: prepare-rpm
	rpmbuild -ba $(RPMDEF) "$(RPMTOP)/SPECS/owly-gui.spec"
	@echo "built:"
	@find "$(RPMTOP)/RPMS" -name '*.rpm' -print

clean:
	rm -rf dist owly_gui/__pycache__ tests/__pycache__
