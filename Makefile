.PHONY: simulation-setup simulation simulation-gui simulation-view simulation-geometry simulation-smoke simulation-schematic simulation-schematic-test

RATPAC_EVENTS ?= 10
RATPAC_JOBS ?= 1
RATPAC_SEED ?= 12345
RATPAC_MACRO ?= simulation/macros/examples/gamma_662kev.mac
RATPAC_VALIDATION ?= outntuple
RATPAC_INPUTS ?= simulation/macros/md_detector.mac simulation/ratdb/MD
SCHEMATIC_GEO ?= simulation/ratdb/MD/MD.geo
SCHEMATIC_OUTPUT ?= results/simulation/schematics/MD_schematic

simulation-setup:
	./simulation/setup.sh

simulation:
	./simulation/run.sh --macro "$(RATPAC_MACRO)" --events "$(RATPAC_EVENTS)" \
	  --jobs "$(RATPAC_JOBS)" --seed "$(RATPAC_SEED)" \
	  --validation "$(RATPAC_VALIDATION)" $(foreach input,$(RATPAC_INPUTS),--input "$(input)")

simulation-gui:
	./simulation/run_gui.sh

simulation-view:
	./simulation/view_geometry.sh

simulation-geometry:
	./simulation/check_geometry.sh

simulation-smoke:
	./simulation/smoke_test.sh

simulation-schematic:
	./simulation/render_schematic.sh "$(SCHEMATIC_GEO)" \
	  --output-prefix "$(SCHEMATIC_OUTPUT)" --force

simulation-schematic-test:
	./simulation/test_schematic.sh
