# ICS55 KLayout PV kit -- build / test / generate
#
#   make build     regenerate built decks + layer tables from fragments/tools
#   make check     CI: fail if generated artifacts are stale
#   make test      run the unit test suite (needs klayout in PATH)
#   make corpus    run the decks on the stdcell/IO regression GDS (make unzip)
#   make compare   compare KLayout vs the ecc-tools internal DRC (iDRC) cases
#
KLAYOUT := $(dir $(abspath $(lastword $(MAKEFILE_LIST))))
PY      := python3
KL      := klayout
# compare_drc.py writes GDS via the klayout Python module; override KLPY with an
# interpreter that has klayout.db if your default python3 lacks it.
KLPY    ?= $(PY)
# ecc-tools iDRC case corpus (sibling checkout). Override to point elsewhere.
ECC_CASES ?= /home/ayoub/Pictures/push/ecc-tools/src/operation/iDRC/test/cases

.PHONY: build check test corpus compare clean

build:
	$(PY) $(KLAYOUT)tools/extract_layers.py
	$(PY) $(KLAYOUT)tools/extract_calibre_rules.py
	$(PY) $(KLAYOUT)tools/gen_rules.py
	$(PY) $(KLAYOUT)tools/map_drm.py
	$(PY) $(KLAYOUT)tools/build_deck.py

check:
	$(PY) $(KLAYOUT)tools/build_deck.py --check

test:
	$(PY) $(KLAYOUT)tools/extract_layers.py >/dev/null
	$(PY) $(KLAYOUT)tools/gen_rules.py >/dev/null
	$(PY) $(KLAYOUT)tools/map_drm.py >/dev/null
	$(PY) $(KLAYOUT)tools/build_deck.py >/dev/null
	$(KL) -b -r $(KLAYOUT)tools/run_tests.py

compare:
	$(KLPY) $(KLAYOUT)tools/compare_drc.py \
	    --cases $(ECC_CASES) \
	    --report $(KLAYOUT)docs/klayout_vs_eccdrc.md

corpus:
	$(KL) -b -r $(KLAYOUT)drc/icsprout55.drc -rd input=$(CORPUS_GDS) \
	      -rd report=corpus_drc.lyrdb
	$(KL) -b -r $(KLAYOUT)drc/icsprout55_ant.drc -rd input=$(CORPUS_GDS) \
	      -rd report=corpus_ant.lyrdb
	$(KL) -b -r $(KLAYOUT)drc/icsprout55_density.drc -rd input=$(CORPUS_GDS) \
	      -rd report=corpus_density.lyrdb

clean:
	rm -f $(KLAYOUT)drc/icsprout55*.drc $(KLAYOUT)drc/modules/gen_rules.drc \
	      $(KLAYOUT)tools/testcases_gen.py
