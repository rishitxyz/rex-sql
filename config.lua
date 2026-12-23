if rex.plugin then
  rex.plugin { name = "rex-sql", module = "rex-sql" }
end

local function sql(ctx, command, id)
  local result, err = rex.exec({ os.getenv("HOME") .. "/.local/bin/rex-sql", command, id }, {
    env = { REX_BLOCK = ctx.block_id },
    timeout = 5,
  })
  if not result then error(err) end
  if not result.ok then error(result.stderr) end
  return result.stdout
end

rex.action {
  name = "copy_sql",
  title = "Copy SQL Query",
  run = function(ctx)
    if ctx.block_id then sql(ctx, "copy") end
  end,
}

rex.action {
  name = "pick_sql",
  title = "Pick SQL Query…",
  run = function(ctx)
    if not ctx.block_id then return end
    local items = {}
    -- Rex can show prompts on multiple clients. Only share the batch titles.
    for i, query in ipairs(rex.json.decode(sql(ctx, "list"))) do
      items[i] = {
        id = query.id,
        title = ("%d. %s"):format(i, query.title),
        icon = "database",
        detail = query.current and "Current" or nil,
      }
    end
    local id, why = rex.ui.pick {
      title = "Pick SQL Query",
      placeholder = "Search by title or number",
      items = items,
    }
    if id then sql(ctx, "select", id)
    elseif why ~= "cancelled" then error("SQL picker: " .. tostring(why)) end
  end,
}
