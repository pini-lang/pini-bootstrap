-- tools/lsp-nvim-smoke.lua — Neovim 内置 LSP 客户端的全链路冒烟驱动。
-- 用例：打开夹具工作区，跑诊断、悬停、补全、签名（含文档注释）、语义记号、跳转、格式化与重命名；任一判据不符非零退出。

local root = vim.env.PINI_LSP_WORKSPACE
local bin = vim.env.PINI_LSP_BIN
assert(root and #root > 0, "缺 PINI_LSP_WORKSPACE")
assert(bin and #bin > 0, "缺 PINI_LSP_BIN")

local results = {}

local function check(name, ok, detail)
  if not ok then
    io.stderr:write("neovim-smoke-fail " .. name .. "：" .. tostring(detail) .. "\n")
    vim.cmd("cquit 1")
  end
  results[#results + 1] = name
end

local function find_pos(lines, needle, extra)
  for i, line in ipairs(lines) do
    local start = line:find(needle, 1, true)
    if start then
      local prefix = line:sub(1, start - 1 + (extra or 0))
      return { line = i - 1, character = #prefix }
    end
  end
  return nil
end

local function request(bufnr, method, params, timeout_ms)
  local responses = vim.lsp.buf_request_sync(bufnr, method, params, timeout_ms or 10000)
  assert(responses, "无响应：" .. method)
  for cid, response in pairs(responses) do
    assert(vim.lsp.get_client_by_id(cid), "客户端已断开：" .. method)
    if response.err then
      check(method, false, vim.inspect(response.err))
    end
    return response.result
  end
  check(method, false, "空响应表")
end

local function rebuild_index(buf)
  -- 等客户端把缓冲变更防抖队列发完，再触发服务端显式索引。
  vim.wait(300, function() return false end, 20)
  local result = request(buf, "workspace/executeCommand", {
    command = "pini.rebuildIndex",
    arguments = {},
  }, 30000)
  check("rebuild-index",
    type(result) == "table" and type(result.profile) == "table"
      and type(result.profile.stages) == "table" and #result.profile.stages == 12,
    vim.inspect(result):sub(1, 400))
  return result
end

local app_path = root .. "/app/src/api/main.pini"
local lib_path = root .. "/lib/src/api/main.pini"
local fmt_path = root .. "/app/src/api/fmt_sample.pini"
local bad_path = root .. "/app/src/api/diag_sample.pini"

vim.cmd("edit " .. vim.fn.fnameescape(app_path))
local app_buf = vim.api.nvim_get_current_buf()
local app_lines = vim.api.nvim_buf_get_lines(app_buf, 0, -1, false)

local client_id = vim.lsp.start({
  name = "pini-lsp",
  cmd = { bin },
  root_dir = root,
})
check("start", client_id ~= nil, "vim.lsp.start 返回空")
local client = vim.lsp.get_client_by_id(client_id)
local function ensure_attached(buf)
  if not vim.lsp.buf_is_attached(buf, client_id) then
    vim.lsp.buf_attach_client(buf, client_id)
  end
end
check("initialized", vim.wait(15000, function()
  return client.initialized == true
end, 20), "initialize 超时")
check("encoding", client.server_capabilities.positionEncoding == "utf-8",
  tostring(client.server_capabilities.positionEncoding))

-- 打开后先落语法诊断推送，合法夹具应为空。
vim.wait(1000, function()
  return #vim.diagnostic.get(app_buf) >= 0
end, 20)
check("diagnostics-clean", #vim.diagnostic.get(app_buf) == 0,
  vim.inspect(vim.diagnostic.get(app_buf)))

local usage = find_pos(app_lines, "辅助.距离", 7)
local degraded_start = vim.uv.hrtime()
local degraded = request(app_buf, "textDocument/hover", {
  textDocument = { uri = vim.uri_from_bufnr(app_buf) },
  position = usage,
})
local degraded_ms = (vim.uv.hrtime() - degraded_start) / 1e6
check("degraded-hover", degraded == nil or degraded == vim.NIL, vim.inspect(degraded))
check("degraded-fast", degraded_ms < 1000, string.format("%.1f ms", degraded_ms))
rebuild_index(app_buf)
local hover = request(app_buf, "textDocument/hover", {
  textDocument = { uri = vim.uri_from_bufnr(app_buf) },
  position = usage,
})
check("hover", hover and vim.inspect(hover):find("距离：库侧函数", 1, true) ~= nil, vim.inspect(hover))

local alias_pos = find_pos(app_lines, "辅助.距离", 3)
local alias_hover = request(app_buf, "textDocument/hover", {
  textDocument = { uri = vim.uri_from_bufnr(app_buf) },
  position = alias_pos,
})
check("alias-doc", alias_hover and vim.inspect(alias_hover):find("辅助：跨包距离函数所在模块。", 1, true) ~= nil,
  vim.inspect(alias_hover))

local def = request(app_buf, "textDocument/definition", {
  textDocument = { uri = vim.uri_from_bufnr(app_buf) },
  position = usage,
})
check("definition", def and vim.inspect(def):find("lib/src/api/main.pini", 1, true) ~= nil,
  vim.inspect(def))

local member = find_pos(app_lines, "点值.x", 7)
local comp = request(app_buf, "textDocument/completion", {
  textDocument = { uri = vim.uri_from_bufnr(app_buf) },
  position = member,
})
local comp_text = vim.inspect(comp)
check("completion", comp_text:find("取横", 1, true) ~= nil and comp_text:find("横坐标：只属应用侧点", 1, true) ~= nil,
  comp_text:sub(1, 400))

local call_pos = find_pos(app_lines, "辅助.距离(", 14)
local sig = request(app_buf, "textDocument/signatureHelp", {
  textDocument = { uri = vim.uri_from_bufnr(app_buf) },
  position = call_pos,
})
local sig_text = vim.inspect(sig)
check("signature", sig_text:find("距离(a: I32, b: I32)", 1, true) ~= nil, sig_text:sub(1, 300))
check("signature-doc", sig_text:find("documentation", 1, true) ~= nil
  and sig_text:find("距离：库侧函数", 1, true) ~= nil, sig_text:sub(1, 400))

-- 语义记号五元组：类型 14 为 comment，修饰位 32 为 documentation。
local tokens = request(app_buf, "textDocument/semanticTokens/full", {
  textDocument = { uri = vim.uri_from_bufnr(app_buf) },
})
local data = tokens and tokens.data or {}
local has_doc_token, has_plain_comment = false, false
for i = 1, #data - 4, 5 do
  if data[i + 3] == 14 and data[i + 4] == 32 then
    has_doc_token = true
  end
  if data[i + 3] == 14 and data[i + 4] == 0 then
    has_plain_comment = true
  end
end
check("semantic-doc-modifier", has_doc_token and has_plain_comment, vim.inspect(tokens):sub(1, 300))

local symbols = request(app_buf, "textDocument/documentSymbol", {
  textDocument = { uri = vim.uri_from_bufnr(app_buf) },
})
check("symbols", vim.inspect(symbols):find("入口", 1, true) ~= nil, vim.inspect(symbols):sub(1, 300))

vim.cmd("edit " .. vim.fn.fnameescape(fmt_path))
local fmt_buf = vim.api.nvim_get_current_buf()
ensure_attached(fmt_buf)
vim.wait(500, function() return #vim.diagnostic.get(fmt_buf) >= 0 end, 20)
vim.lsp.buf.format({ bufnr = fmt_buf, timeout_ms = 10000 })
local formatted = vim.wait(10000, function()
  local lines = vim.api.nvim_buf_get_lines(fmt_buf, 0, -1, false)
  return lines[2] == "    return a + 1"
end, 50)
check("formatting", formatted, vim.inspect(vim.api.nvim_buf_get_lines(fmt_buf, 0, -1, false)))

vim.cmd("edit " .. vim.fn.fnameescape(app_path))
app_buf = vim.api.nvim_get_current_buf()
ensure_attached(app_buf)
rebuild_index(app_buf)
local before_rename = table.concat(vim.api.nvim_buf_get_lines(app_buf, 0, -1, false), "\n")
local rename_line = nil
for i, line in ipairs(vim.api.nvim_buf_get_lines(app_buf, 0, -1, false)) do
  if line == "x: I32 = 0" then
    rename_line = i
  end
end
check("rename-cursor", rename_line ~= nil, "找不到字段声明行")
vim.api.nvim_win_set_cursor(0, { rename_line, 1 })
vim.lsp.buf.rename("横坐标")
local renamed = vim.wait(10000, function()
  local text = table.concat(vim.api.nvim_buf_get_lines(app_buf, 0, -1, false), "\n")
  return text ~= before_rename and text:find("横坐标: I32 = 0", 1, true) ~= nil
end, 50)
local renamed_text = table.concat(vim.api.nvim_buf_get_lines(app_buf, 0, -1, false), "\n")
check("rename", renamed
  and renamed_text:find("self.横坐标", 1, true) ~= nil
  and renamed_text:find("点值.横坐标", 1, true) ~= nil,
  renamed_text)
local lib_text = table.concat(vim.fn.readfile(lib_path), "\n")
check("rename-lib-untouched", lib_text:find("\nx: I32 = 0", 1, true) ~= nil
  and lib_text:find("\n横坐标: I32", 1, true) == nil, lib_text)

vim.cmd("edit " .. vim.fn.fnameescape(bad_path))
local bad_buf = vim.api.nvim_get_current_buf()
ensure_attached(bad_buf)
rebuild_index(bad_buf)
local got_error = vim.wait(15000, function()
  local diags = vim.diagnostic.get(bad_buf)
  return #diags > 0
end, 50)
local bad_diags = vim.diagnostic.get(bad_buf)
local has_code = false
for _, d in ipairs(bad_diags) do
  if d.code == "E4-001" then
    has_code = true
  end
end
check("diagnostics-push", got_error and has_code, vim.inspect(bad_diags))

io.stdout:write("neovim-smoke-ok " .. table.concat(results, ",") .. "\n")
vim.cmd("qa!")
