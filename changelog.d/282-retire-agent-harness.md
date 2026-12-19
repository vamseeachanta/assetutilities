### Removed: the Agent OS harness (`assetutilities.agent_os` and `src/modules/`)

- **Breaking for anyone importing it.** The `assetutilities.agent_os` package is removed from the
  wheel: `import assetutilities.agent_os` now raises `ImportError`. No library module, entry point,
  script, CI job or code in digitalmodel, worldenergydata or aceengineer-website imported it
  (#280, #282). This includes the offline agent configuration loader `agent_os.agent_config`.
- `src/modules/` (`agent-os/`, `agent_os/`, `web-contextualization/`), which was never in the
  wheel, is removed with the tests that only tested it.
- The broken scripts `create-module-agent.py` (root and `src/assetutilities/cli/`) and
  `scripts/tools/manage-agent-resources.py` are removed: they pointed at folders and modules that
  do not exist.
