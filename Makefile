# Maintainer shortcuts; product development uses bun/uv directly.

.DEFAULT_GOAL := help
.PHONY: help

NODE ?= node

# Deletes only when DRY_RUN is unset or exactly one of 0/false/no; any other
# value, including several words such as 'false 0', previews (--dry-run).
CLEAN_DRY_RUN := $(strip $(DRY_RUN))
CLEAN_DRY_RUN_FLAG := $(if $(CLEAN_DRY_RUN),$(if $(and $(filter 1,$(words $(CLEAN_DRY_RUN))),$(filter 0 false no,$(CLEAN_DRY_RUN))),,--dry-run),)

help: ## List the targets
	@grep -E '^[a-z\\:]+:.*## ' $(MAKEFILE_LIST) | sed -E 's/\\//; s/:.*## /\t/'

.PHONY: clean\:all
clean\:all: ## Delete project dependencies, builds/caches and app data; DRY_RUN=1 previews
	$(NODE) scripts/clean-all.mjs $(CLEAN_DRY_RUN_FLAG)
