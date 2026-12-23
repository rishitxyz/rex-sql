local SQL = rex.block_type { name = "xyz.rishit.sql", title = "SQL" }
local accent = rex.tui.style { fg = "cyan", bold = true }
local literal = rex.tui.style { fg = "green" }
local dim = rex.tui.style { dim = true }
local keywords = {}
for word in ([[
  ALL ALTER AND AS ASC BETWEEN BY CASE CAST CREATE CROSS DELETE DESC DISTINCT
  DROP ELSE END EXCEPT EXISTS FALSE FETCH FILTER FIRST FROM FULL GROUP HAVING IN
  INNER INSERT INTERVAL INTO IS JOIN LEFT LIKE LIMIT NOT NULL OFFSET ON OR ORDER
  OUTER OVER PARTITION RECURSIVE RETURNING RIGHT SELECT SET THEN TRUE UNION
  UPDATE VALUES WHEN WHERE WITH
]]):gmatch("%u+") do keywords[word] = true end

local function paint(frame, x, y, line)
  local i = 1
  while i <= #line do
    local token = line:match("^%-%-.*", i) or line:match("^'[^']*'", i)
      or line:match('^"[^"]*"', i) or line:match("^[%w_]+", i)
      or line:match("^[^%w_'\"%-]+", i) or line:sub(i, i)
    local style = keywords[token:upper()] and accent
      or token:sub(1,2) == "--" and dim
      or token:match("^['%d]") and literal
    frame:print(x, y, style and style(token) or token)
    x = x + rex.text.width(token)
    i = i + #token
  end
end

-- Keep the original text independent of tab expansion and soft wrapping.
local function layout(sql, width)
  local rows = {}
  local text = sql:gsub("\r\n", "\n"):gsub("\t", "    "):gsub("\n$", "")
  for line in (text .. "\n"):gmatch("(.-)\n") do
    local pos = 1
    repeat
      -- Limit work per row even on an unbroken SQL dump. Cut at a UTF-8 boundary.
      local stop = pos + 4 * width
      while line:byte(stop) and line:byte(stop) >= 128 and line:byte(stop) < 192 do
        stop = stop + 1
      end
      local part = rex.text.truncate(line:sub(pos, stop - 1), width)
      if #part == 0 and pos <= #line then break end
      rows[#rows + 1] = part
      pos = pos + #part
    until pos > #line
  end
  return rows
end

local function select_query(c, index)
  c.index, c.width, c.offset, c.copied = index, nil, 0, nil
end

local function text(c, query)
  return c.formatted and query.formatted or query.sql
end

function SQL:draw(frame)
  local c = self.cache
  local margin = frame.width >= 30 and 2 or 0
  local width = math.max(2, frame.width - 2 * margin)
  local query = c.queries and c.queries[c.index]
  local multiple = c.queries and #c.queries > 1
  local top = frame.height >= 6 and 2 or 1
  if multiple and frame.height >= 3 then
    local counter = ("%d/%d"):format(c.index, #c.queries)
    if width >= #counter + 4 then counter = "← " .. counter .. " →" end
    local available = width - rex.text.width(counter) - 2
    if available >= 2 then
      local title = query.title
      if rex.text.width(title) > available then
        title = rex.text.truncate(title, available - 1) .. "…"
      end
      frame:print(1 + margin, 1, accent(title))
    end
    frame:print(math.max(1, frame.width - margin - rex.text.width(counter) + 1), 1, counter)
    top = frame.height >= 6 and 3 or 2
  end
  local two_rows = multiple and width < 40 and frame.height >= 6
  c.page = math.max(1, frame.height - top - (two_rows and 2 or 1))
  if c.width ~= width then
    c.rows = layout(query and text(c, query) or "Waiting for SQL…", width)
    c.width = width
  end
  c.last = math.max(0, #c.rows - c.page)
  c.offset = math.max(0, math.min(c.offset or 0, c.last))
  for i = 1, math.min(c.page, #c.rows - c.offset) do
    paint(frame, 1 + margin, top + i - 1, c.rows[c.offset + i])
  end
  if frame.height < 2 then return end
  local hint = c.copied and c.copied.message or "y Copy"
  local keys = multiple and hint ~= "Copied all" and "  Y Copy all" or ""
  local controls = c.formatted and "f Original" or "f Format"
  if multiple then controls = controls .. "  ⌘⇧L Pick" end
  if two_rows then
    frame:print(1 + margin, frame.height - 1, dim(controls))
  else
    keys = keys .. "  " .. controls
  end
  local free = width - rex.text.width(hint .. keys)
  if c.last > 0 and free >= 6 then
    local pos = ("   %d/%d"):format(c.offset + c.page, #c.rows)
    keys = keys .. (free >= 13 and "   j/k Scroll" or "   j/k")
    if rex.text.width(hint .. keys .. pos) <= width then keys = keys .. pos end
  end
  if rex.text.width(hint .. keys) + 9 <= width then keys = keys .. "  q Close" end
  frame:print(1 + margin, frame.height, accent(hint), dim(keys))
end

local function valid(text)
  return type(text) == "string" and text:match("%S")
    and not text:find("[%z\1-\8\11\12\14-\31\127]") and not text:find("\194[\128-\159]")
end

local function update(self, queries)
  if type(queries) ~= "table" or #queries == 0 then return { ok = false } end
  local bytes = 0
  for i, query in ipairs(queries) do
    if type(query) ~= "table" or not valid(query.sql) then return { ok = false } end
    if query.formatted and not valid(query.formatted) then return { ok = false } end
    bytes = bytes + #query.sql
    if #queries > 1 then
      if not valid(query.title) or query.title:find("[\r\n]") then return { ok = false } end
      bytes = bytes + #query.title + #tostring(i) + 6 + (i > 1 and 2 or 0)
    end
  end
  if bytes > 262144 then return { ok = false } end
  -- Rex persists state across restarts. Query text belongs in the live cache.
  self.cache.queries = queries
  self.cache.formatted = false
  select_query(self.cache, 1)
  self:redraw()
  return { ok = true }
end

SQL.methods.update = {
  args = { sql = "string" },
  run = function(self, args) return update(self, { args }) end,
}

SQL.methods.update_batch = {
  args = { queries = "string" },
  run = function(self, args)
    return update(self, rex.json.decode(args.queries))
  end,
}

SQL.methods.list_queries = function(self)
  local c = self.cache
  if not c.queries then return { ok = false } end
  local items = {}
  for i, query in ipairs(c.queries) do
    items[i] = { id = query.id, title = query.title or "SQL query", current = i == c.index }
  end
  return { ok = true, items = items }
end

SQL.methods.select_query = {
  args = { id = "string" },
  run = function(self, args)
    for i, query in ipairs(self.cache.queries or {}) do
      if query.id == args.id then
        select_query(self.cache, i)
        self:redraw()
        return { ok = true }
      end
    end
    return { ok = false }
  end,
}

local function copy(self, all)
  local c = self.cache
  if not c.queries then return { ok = false } end
  local marker = { message = "Copied" }
  if all and #c.queries > 1 then
    local parts = {}
    for i, query in ipairs(c.queries) do
      parts[i] = ("-- %d. %s\n%s"):format(i, query.title, text(c, query))
    end
    self:copy(table.concat(parts, "\n\n"))
    marker.message = "Copied all"
  else
    self:copy(text(c, c.queries[c.index]))
  end
  c.copied = marker
  self:redraw()
  self:after(1.5, function()
    if c.copied == marker then
      c.copied = nil
      self:redraw()
    end
  end)
  return { ok = true }
end

local function navigate(self, delta)
  local c = self.cache
  if c.queries and #c.queries > 1 then
    select_query(c, (c.index - 1 + delta) % #c.queries + 1)
  end
end

SQL.methods.copy_query = function(self) return copy(self) end
SQL.methods.copy_all = function(self) return copy(self, true) end
SQL.keys.y = function(self) copy(self) end
SQL.keys.Y = function(self) copy(self, true) end
SQL.keys.f = function(self)
  local c = self.cache
  c.formatted = not c.formatted
  select_query(c, c.index)
end
SQL.keys.left = function(self) navigate(self, -1) end
SQL.keys.right = function(self) navigate(self, 1) end
SQL.keys.q = function(self) self:close() end
SQL.keys.j = function(self) self.cache.offset = (self.cache.offset or 0) + 1 end
SQL.keys.k = function(self) self.cache.offset = (self.cache.offset or 0) - 1 end
SQL.keys.down = SQL.keys.j
SQL.keys.up = SQL.keys.k
SQL.keys.g = function(self) self.cache.offset = 0 end
SQL.keys.G = function(self) self.cache.offset = self.cache.last end
