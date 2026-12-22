if rex.plugin then
  rex.plugin { name = "rex-sql", module = "rex-sql" }
end

rex.action {
  name = "copy_sql",
  title = "Copy SQL Query",
  run = function(ctx)
    if not ctx.block_id then return end
    local result, err = rex.exec({ os.getenv("HOME") .. "/.local/bin/rex-sql", "copy" }, {
      env = { REX_BLOCK = ctx.block_id },
      timeout = 5,
    })
    if not result then error(err) end
    if not result.ok then error(result.stderr) end
  end,
}
