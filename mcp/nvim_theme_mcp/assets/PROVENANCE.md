# Bundled assets

- Pipeline: `samesense/nvim-theme-color-dist`, branch `maul`, commit
  `7e1de9d` (2026-04-08). Wheels include the checkout's `src/bin/` scripts.
- Catppuccin Neovim runtime (`lua/` and `colors/`):
  https://github.com/catppuccin/nvim at
  `edefef779ab08ce1a4a404713e3012b0d202bd35`.
  MIT license retained in `CATPPUCCIN-LICENSE.md`.
- `constraints.json`: regenerated from those four Catppuccin palette files using
  `scripts/build_mcp_constraints.py` and the upstream role analysis scripts.
- `render.lua`: local headless syntax-color export for the MCP preview renderer.
