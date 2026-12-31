-- tools/lsp-nvim-self-smoke.lua — Neovim 内置 LSP 客户端在自举仓代表文件上的全链路冒烟。
-- 两阶段：cold 打开代表文件、验证降级与后台进度、显式索引后跑语义能力与编辑交互、写磁盘缓存；
-- cache 以新进程在同一工作区验证二次启动命中磁盘缓存直接回符号、定义与引用。

vim.cmd('set hidden')
local root = vim.env.PINI_LSP_WORKSPACE
local bin = vim.env.PINI_LSP_BIN
local phase = vim.env.PINI_NVIM_SELF_PHASE or 'cold'
assert(root and #root > 0, '缺 PINI_LSP_WORKSPACE')
assert(bin and #bin > 0, '缺 PINI_LSP_BIN')

local results = {}
local progress_events = {}

local function check(name, ok, detail)
  if not ok then
    io.stderr:write('neovim-self-smoke-fail ' .. phase .. '/' .. name .. '：' .. tostring(detail) .. '\n')
    vim.cmd('cquit 1')
  end
  results[#results + 1] = name
end

local function now_ms()
  return vim.uv.hrtime() / 1e6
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
  local responses = vim.lsp.buf_request_sync(bufnr, method, params, timeout_ms or 15000)
  assert(responses, '无响应：' .. method)
  for cid, response in pairs(responses) do
    assert(vim.lsp.get_client_by_id(cid), '客户端已断开：' .. method)
    if response.err then
      check(method, false, vim.inspect(response.err))
    end
    return response.result
  end
  check(method, false, '空响应表')
end

local function raw_request(client, method, params, timeout_ms)
  local done = false
  local result = nil
  local err_value = nil
  client:request(method, params, function(err, res)
    err_value = err
    result = res
    done = true
  end, nil)
  local ok = vim.wait(timeout_ms or 15000, function()
    return done
  end, 10)
  if not ok then
    return nil, 'timeout'
  end
  return result, err_value
end

local function open_file(path, ensure_attached, client_id)
  vim.cmd('edit ' .. vim.fn.fnameescape(path))
  local buf = vim.api.nvim_get_current_buf()
  ensure_attached(buf, client_id)
  vim.wait(50, function()
    return false
  end, 10)
  return buf
end

local function start_client(first_path)
  vim.cmd('edit ' .. vim.fn.fnameescape(first_path))
  local first_buf = vim.api.nvim_get_current_buf()
  local client_id = vim.lsp.start({
    name = 'pini-lsp',
    cmd = { bin },
    root_dir = root,
  })
  check('start', client_id ~= nil, 'vim.lsp.start 返回空')
  local client = vim.lsp.get_client_by_id(client_id)
  local function ensure_attached(buf, cid)
    if cid == nil or not vim.lsp.buf_is_attached(buf, cid) then
      vim.lsp.buf_attach_client(buf, client_id)
    end
  end
  check(
    'initialized',
    vim.wait(15000, function()
      return client.initialized == true
    end, 20),
    'initialize 超时'
  )
  check(
    'encoding',
    client.server_capabilities.positionEncoding == 'utf-8',
    tostring(client.server_capabilities.positionEncoding)
  )
  return first_buf, client_id, client, ensure_attached
end

local server_path = root .. '/lsp/src/api/server.pini'
local assembly_path = root .. '/packages/semantics/src/api/assembly.pini'
local bodies_path = root .. '/packages/backend-llvm/src/_internal/bodies.pini'
local text_path = root .. '/packages/support/src/api/text.pini'
local fmt_path = root .. '/lsp/src/api/acceptance_fmt.pini'
local bad_path = root .. '/lsp/src/api/acceptance_diag.pini'

vim.api.nvim_create_autocmd('LspProgress', {
  callback = function(args)
    local data = args.data or {}
    local value = (data.params or {}).value or {}
    progress_events[#progress_events + 1] = {
      t = now_ms(),
      kind = value.kind,
      percentage = value.percentage,
      message = value.message,
    }
  end,
})

if phase == 'cold' then
  local server_buf, client_id, client, ensure_attached = start_client(server_path)
  local server_lines = vim.api.nvim_buf_get_lines(server_buf, 0, -1, false)
  vim.wait(200, function()
    return false
  end, 20)
  check('diagnostics-clean-server', #vim.diagnostic.get(server_buf) == 0, vim.inspect(vim.diagnostic.get(server_buf)))

  -- 代表文件：语法诊断干净、文档符号能列出顶格声明。
  local assembly_buf = open_file(assembly_path, ensure_attached, client_id)
  local bodies_buf = open_file(bodies_path, ensure_attached, client_id)
  local text_buf = open_file(text_path, ensure_attached, client_id)
  local fmt_buf = open_file(fmt_path, ensure_attached, client_id)
  local bad_buf = open_file(bad_path, ensure_attached, client_id)
  check('diagnostics-clean-assembly', #vim.diagnostic.get(assembly_buf) == 0, vim.inspect(vim.diagnostic.get(assembly_buf)))
  check('diagnostics-clean-bodies', #vim.diagnostic.get(bodies_buf) == 0, vim.inspect(vim.diagnostic.get(bodies_buf)))
  check('diagnostics-clean-text', #vim.diagnostic.get(text_buf) == 0, vim.inspect(vim.diagnostic.get(text_buf)))

  local server_symbols = request(server_buf, 'textDocument/documentSymbol', {
    textDocument = { uri = vim.uri_from_bufnr(server_buf) },
  })
  check('symbols-server', vim.inspect(server_symbols):find('writeFrames', 1, true) ~= nil and vim.inspect(server_symbols):find('runStdioServer', 1, true) ~= nil,
    vim.inspect(server_symbols):sub(1, 300))
  local assembly_symbols = request(assembly_buf, 'textDocument/documentSymbol', {
    textDocument = { uri = vim.uri_from_bufnr(assembly_buf) },
  })
  check('symbols-assembly', vim.inspect(assembly_symbols):find('assemblePackages', 1, true) ~= nil,
    vim.inspect(assembly_symbols):sub(1, 300))
  local bodies_symbols = request(bodies_buf, 'textDocument/documentSymbol', {
    textDocument = { uri = vim.uri_from_bufnr(bodies_buf) },
  })
  check('symbols-bodies', vim.inspect(bodies_symbols):find('defineSlot', 1, true) ~= nil,
    vim.inspect(bodies_symbols):sub(1, 300))
  local text_symbols = request(text_buf, 'textDocument/documentSymbol', {
    textDocument = { uri = vim.uri_from_bufnr(text_buf) },
  })
  check('symbols-text', vim.inspect(text_symbols):find('intField', 1, true) ~= nil,
    vim.inspect(text_symbols):sub(1, 300))

  -- 未就绪降级：悬停立即回空，不阻塞消息循环。
  -- 已打开缓冲区保持原附着，不重复附着（重复 didOpen 会把工作区标脏）。
  vim.cmd('edit ' .. vim.fn.fnameescape(server_path))
  server_buf = vim.api.nvim_get_current_buf()
  server_lines = vim.api.nvim_buf_get_lines(server_buf, 0, -1, false)
  local usage = find_pos(server_lines, 'writeFrames(tick.outputs)', 3)
  local degraded_start = now_ms()
  local degraded = request(server_buf, 'textDocument/hover', {
    textDocument = { uri = vim.uri_from_bufnr(server_buf) },
    position = usage,
  })
  local degraded_ms = now_ms() - degraded_start
  check('degraded-hover', degraded == nil or degraded == vim.NIL, vim.inspect(degraded))
  check('degraded-fast', degraded_ms < 1000, string.format('%.1f ms', degraded_ms))

  -- 等客户端把缓冲变更防抖队列发完，避免重建期间再来编辑把结果标成过期。
  vim.wait(350, function()
    return false
  end, 20)

  -- 后台索引：异步发命令，在途期间验进度事件与主循环可响应，完成后验回执十二阶段。
  local rebuild_done = false
  local rebuild_err = nil
  local rebuild_result = nil
  local rebuild_start = now_ms()
  client:request('workspace/executeCommand', { command = 'pini.rebuildIndex', arguments = {} }, function(err, result)
    rebuild_err = err
    rebuild_result = result
    rebuild_done = true
  end, server_buf)
  vim.wait(50, function()
    return false
  end, 10)
  local probe_done = false
  local probe_result = nil
  local probe_start = now_ms()
  client:request('textDocument/hover', {
    textDocument = { uri = vim.uri_from_bufnr(server_buf) },
    position = usage,
  }, function(err, res)
    if err == nil then
      probe_result = res
    end
    probe_done = true
  end, server_buf)
  local probe_responsive = vim.wait(2000, function()
    return probe_done
  end, 10)
  local probe_ms = now_ms() - probe_start
  check('index-responsive', probe_responsive and probe_ms < 1000,
    string.format('done=%s %.1f ms', tostring(probe_responsive), probe_ms))

  local token_done = false
  local token_count = 0
  local token_start = now_ms()
  client:request('textDocument/semanticTokens/full', {
    textDocument = { uri = vim.uri_from_bufnr(server_buf) },
  }, function(err, res)
    if err == nil and type(res) == 'table' and type(res.data) == 'table' then
      token_count = #res.data
    end
    token_done = true
  end, server_buf)
  local token_ok = vim.wait(2000, function()
    return token_done
  end, 10)
  local token_ms = now_ms() - token_start
  check('index-semantic-tokens', token_ok and token_count > 0 and token_ms < 1000,
    string.format('count=%d %.1f ms', token_count, token_ms))

  local finished = vim.wait(300000, function()
    return rebuild_done
  end, 50)
  local rebuild_ms = now_ms() - rebuild_start
  check('rebuild-done', finished and rebuild_err == nil, vim.inspect(rebuild_err))

  check('rebuild-stages',
    type(rebuild_result) == 'table' and type(rebuild_result.profile) == 'table'
      and type(rebuild_result.profile.stages) == 'table' and #rebuild_result.profile.stages == 12,
    vim.inspect(rebuild_result):sub(1, 400))
  check('progress-events', #progress_events >= 2, '收到 ' .. tostring(#progress_events) .. ' 个进度事件')
  local saw_begin = false
  for _, event in ipairs(progress_events) do
    if event.kind == 'begin' then
      saw_begin = true
    end
  end
  check('progress-begin', saw_begin, vim.inspect(progress_events))
  io.stdout:write(string.format('neovim-self-cold index %.0f ms events=%d tokens=%d\n', rebuild_ms, #progress_events, token_count))

  -- 语义诊断推送：打开的错误样本在索引完成后收到 E4-001。
  local got_error = vim.wait(5000, function()
    return #vim.diagnostic.get(bad_buf) > 0
  end, 50)
  local has_code = false
  for _, diag in ipairs(vim.diagnostic.get(bad_buf)) do
    if diag.code == 'E4-001' then
      has_code = true
    end
  end
  check('diagnostics-push', got_error and has_code, vim.inspect(vim.diagnostic.get(bad_buf)))

  -- 语义能力：不切换缓冲区，直接按显式参数发请求，避免重附着导致重复 didOpen 把工作区标脏。
  usage = find_pos(server_lines, 'writeFrames(tick.outputs)', 3)
  local server_uri = vim.uri_from_bufnr(server_buf)
  local hover = raw_request(client, 'textDocument/hover', {
    textDocument = { uri = server_uri },
    position = usage,
  })
  check('hover', hover ~= nil and vim.inspect(hover):find('writeFrames(_items', 1, true) ~= nil, vim.inspect(hover):sub(1, 300))

  local def = raw_request(client, 'textDocument/definition', {
    textDocument = { uri = server_uri },
    position = usage,
  })
  check('definition', def ~= nil and vim.inspect(def):find('lsp/src/api/server.pini', 1, true) ~= nil,
    vim.inspect(def):sub(1, 300))

  local member = find_pos(server_lines, 'server.indexStartRequested', 7)
  local comp = raw_request(client, 'textDocument/completion', {
    textDocument = { uri = server_uri },
    position = member,
  })
  local comp_text = vim.inspect(comp)
  check('completion', comp_text:find('indexActive', 1, true) ~= nil, comp_text:sub(1, 400))

  local call_pos = find_pos(server_lines, 'writeFrames(tick.outputs)', 12)
  local sig = raw_request(client, 'textDocument/signatureHelp', {
    textDocument = { uri = server_uri },
    position = call_pos,
  })
  local sig_text = vim.inspect(sig)
  check('signature', sig_text:find('items: Array<String>', 1, true) ~= nil, sig_text:sub(1, 300))

  local symbols = raw_request(client, 'workspace/symbol', { query = 'writeFrames' })
  check('workspace-symbols', symbols ~= nil and vim.inspect(symbols):find('server.pini', 1, true) ~= nil,
    vim.inspect(symbols):sub(1, 400))

  local assembly_lines = vim.api.nvim_buf_get_lines(assembly_buf, 0, -1, false)
  local assembly_uri = vim.uri_from_bufnr(assembly_buf)
  local decl_pos = find_pos(assembly_lines, 'assemblePackages::func(', 3)
  local assembly_hover = raw_request(client, 'textDocument/hover', {
    textDocument = { uri = assembly_uri },
    position = decl_pos,
  })
  check('hover-assembly', assembly_hover ~= nil and vim.inspect(assembly_hover):find('assemblePackages', 1, true) ~= nil,
    vim.inspect(assembly_hover):sub(1, 300))
  local call_assembly = find_pos(assembly_lines, 'return assemblePackages(groups = groups, previous = AssemblyState())', 10)
  local assembly_def = raw_request(client, 'textDocument/definition', {
    textDocument = { uri = assembly_uri },
    position = call_assembly,
  })
  check('definition-assembly', assembly_def ~= nil and vim.inspect(assembly_def):find('assembly.pini', 1, true) ~= nil,
    vim.inspect(assembly_def):sub(1, 300))

  -- 重命名：写帧函数仅在 server.pini 内使用，经 Neovim 客户端请求并把返回编辑应用到临时副本缓冲。
  local decl_line = nil
  for i, line in ipairs(server_lines) do
    if line == 'writeFrames::func(_items: Array<String>,) -> ():' then
      decl_line = i
    end
  end
  check('rename-cursor', decl_line ~= nil, '找不到 writeFrames 声明行')
  local decl_position = { line = decl_line - 1, character = 1 }
  local prep = raw_request(client, 'textDocument/prepareRename', {
    textDocument = { uri = server_uri },
    position = decl_position,
  })
  check('rename-prepare', prep ~= nil and prep.placeholder == 'writeFrames', vim.inspect(prep):sub(1, 300))
  local rename_edit = raw_request(client, 'textDocument/rename', {
    textDocument = { uri = server_uri },
    position = decl_position,
    newName = '写帧',
  })
  local rename_changes = type(rename_edit) == 'table' and rename_edit.changes and rename_edit.changes[server_uri] or nil
  check('rename-edit', type(rename_changes) == 'table' and #rename_changes >= 8, vim.inspect(rename_edit):sub(1, 400))
  vim.lsp.util.apply_text_edits(rename_changes, server_buf, client.offset_encoding or 'utf-8')
  local renamed_text = table.concat(vim.api.nvim_buf_get_lines(server_buf, 0, -1, false), '\n')
  check('rename', renamed_text:find('写帧::func', 1, true) ~= nil and renamed_text:find('写帧(tick.outputs)', 1, true) ~= nil,
    renamed_text:sub(1, 500))

  -- 语法层格式化：不依赖语义快照，经客户端请求编辑并应用到代表文件旁的小样本缓冲。
  local fmt_uri = vim.uri_from_bufnr(fmt_buf)
  local fmt_edits = raw_request(client, 'textDocument/formatting', {
    textDocument = { uri = fmt_uri },
    options = { tabSize = 4, insertSpaces = true },
  })
  check('formatting-edit', type(fmt_edits) == 'table' and #fmt_edits >= 1, vim.inspect(fmt_edits):sub(1, 300))
  vim.lsp.util.apply_text_edits(fmt_edits, fmt_buf, client.offset_encoding or 'utf-8')
  local formatting_lines = vim.api.nvim_buf_get_lines(fmt_buf, 0, -1, false)
  check('formatting', formatting_lines[2] == '    return a + 1', vim.inspect(formatting_lines))

else
  -- 二次启动：新进程不重建，靠磁盘缓存回索引类结果。
  local cache_dir = root .. '/.build/lsp-cache'
  local manifests = vim.fn.glob(cache_dir .. '/v*/manifest-*.idx', false, true)
  check('cache-manifest', #manifests >= 1, '缺缓存清单：' .. cache_dir)
  local server_buf, client_id, client, ensure_attached = start_client(server_path)
  local server_lines = vim.api.nvim_buf_get_lines(server_buf, 0, -1, false)
  local usage = find_pos(server_lines, 'writeFrames(tick.outputs)', 3)
  vim.wait(150, function()
    return false
  end, 20)
  check('diagnostics-clean', #vim.diagnostic.get(server_buf) == 0, vim.inspect(vim.diagnostic.get(server_buf)))

  local symbol_start = now_ms()
  local symbols = request(server_buf, 'workspace/symbol', { query = 'writeFrames' })
  local symbol_ms = now_ms() - symbol_start
  check('cache-symbols', symbols ~= nil and vim.inspect(symbols):find('writeFrames', 1, true) ~= nil,
    vim.inspect(symbols):sub(1, 400))
  check('cache-symbols-fast', symbol_ms < 2000, string.format('%.1f ms', symbol_ms))

  local def_start = now_ms()
  local def = request(server_buf, 'textDocument/definition', {
    textDocument = { uri = vim.uri_from_bufnr(server_buf) },
    position = usage,
  })
  local def_ms = now_ms() - def_start
  check('cache-definition', def ~= nil and vim.inspect(def):find('lsp/src/api/server.pini', 1, true) ~= nil,
    vim.inspect(def):sub(1, 300))
  check('cache-definition-fast', def_ms < 500, string.format('%.1f ms', def_ms))

  local ref_start = now_ms()
  local refs = request(server_buf, 'textDocument/references', {
    textDocument = { uri = vim.uri_from_bufnr(server_buf) },
    position = usage,
    context = { includeDeclaration = true },
  })
  local ref_ms = now_ms() - ref_start
  check('cache-references', type(refs) == 'table' and #refs >= 2 and vim.inspect(refs):find('lsp/src/api/server.pini', 1, true) ~= nil,
    vim.inspect(refs):sub(1, 400))
  check('cache-references-fast', ref_ms < 500, string.format('%.1f ms', ref_ms))
  io.stdout:write(string.format('neovim-self-cache symbol %.0f ms def %.1f ms refs %.1f ms\n', symbol_ms, def_ms, ref_ms))
end

io.stdout:write('neovim-self-smoke-ok ' .. phase .. ' ' .. table.concat(results, ',') .. '\n')
vim.cmd('qa!')
