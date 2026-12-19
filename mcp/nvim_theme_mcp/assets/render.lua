-- Resolve real Catppuccin + Vim syntax highlights without opening a GUI.
local input = vim.json.decode(table.concat(vim.fn.readfile(arg[1]), '\n'))
vim.opt.runtimepath:prepend(input.runtime)
vim.opt.termguicolors = true
vim.opt.swapfile = false
vim.opt.shadafile = 'NONE'
require('catppuccin').setup({
  flavour = input.flavour,
  compile_path = input.compile_path,
  color_overrides = { [input.flavour] = input.colors },
  integrations = { treesitter = false },
})
vim.cmd('colorscheme catppuccin-' .. input.flavour)
vim.cmd('syntax enable')
vim.api.nvim_buf_set_lines(0, 0, -1, false, input.lines)
vim.bo.filetype = 'python'
vim.cmd('runtime! syntax/python.vim')
vim.cmd('syntax sync fromstart')
local normal = vim.api.nvim_get_hl(0, { name = 'Normal', link = false })
local function hex(value, fallback)
  return value and string.format('#%06x', value) or fallback
end
local result = { background = hex(normal.bg, input.colors.base), lines = {} }
for row, line in ipairs(input.lines) do
  local spans = {}
  for col = 1, #line do
    local id = vim.fn.synIDtrans(vim.fn.synID(row, col, 1))
    local color = vim.fn.synIDattr(id, 'fg#')
    if color == '' then color = hex(normal.fg, input.colors.text) end
    local last = spans[#spans]
    if last and last.color == color then last.text = last.text .. line:sub(col, col)
    else table.insert(spans, { text = line:sub(col, col), color = color }) end
  end
  table.insert(result.lines, spans)
end
vim.fn.writefile({ vim.json.encode(result) }, input.output)
vim.cmd('qa!')
