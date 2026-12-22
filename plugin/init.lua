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

function SQL:draw(frame)
  local c = self.cache
  local margin = frame.width >= 30 and 2 or 0
  local width = math.max(2, frame.width - 2 * margin)
  local top = frame.height >= 6 and 2 or 1
  c.page = math.max(1, frame.height - top - 1)
  if c.width ~= width then
    c.rows = layout(c.sql or "Waiting for SQL…", width)
    c.width = width
  end
  c.last = math.max(0, #c.rows - c.page)
  c.offset = math.max(0, math.min(c.offset or 0, c.last))
  for i = 1, math.min(c.page, #c.rows - c.offset) do
    paint(frame, 1 + margin, top + i - 1, c.rows[c.offset + i])
  end
  if frame.height < 2 then return end
  local hint = c.copied and "Copied" or "y Copy"
  local keys = width >= 16 and "   q Close" or ""
  if c.last > 0 and width >= 22 then
    local pos = ("   %d/%d"):format(c.offset + c.page, #c.rows)
    keys = keys .. (width >= 29 and "   j/k Scroll" or "   j/k")
    if #hint + #keys + #pos <= width then keys = keys .. pos end
  end
  frame:print(1 + margin, frame.height, accent(hint), dim(keys))
end

SQL.methods.update = {
  args = { sql = "string" },
  run = function(self, args)
    if #args.sql > 262144 or not args.sql:match("%S")
        or args.sql:find("[%z\1-\8\11\12\14-\31\127]") then
      return { ok = false }
    end
    -- Rex persists state across restarts. Query text belongs in the live cache.
    local c = self.cache
    c.sql, c.width, c.offset, c.copied = args.sql, nil, 0, nil
    self:redraw()
    return { ok = true }
  end,
}

local function copy(self)
  local c = self.cache
  if not c.sql then return { ok = false } end
  self:copy(c.sql)
  local marker = {}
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

SQL.methods.copy_query = copy
SQL.keys.y = function(self) copy(self) end
SQL.keys.q = function(self) self:close() end
SQL.keys.j = function(self) self.cache.offset = (self.cache.offset or 0) + 1 end
SQL.keys.k = function(self) self.cache.offset = (self.cache.offset or 0) - 1 end
SQL.keys.down = SQL.keys.j
SQL.keys.up = SQL.keys.k
SQL.keys.g = function(self) self.cache.offset = 0 end
SQL.keys.G = function(self) self.cache.offset = self.cache.last end
