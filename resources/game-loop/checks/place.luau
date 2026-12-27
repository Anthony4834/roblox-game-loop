-- Only this installed script runs under Lune. Never require or evaluate game code.
local fs = require("@lune/fs")
local serde = require("@lune/serde")
local args = require("@lune/process").args
local post = #args == 2
local plan = serde.decode("json", fs.readFile(args[#args]))
local seen = {}
local function check(ok, gate)
    if not ok then
        print("LOOP_FAIL " .. gate)
        error("place gate failed")
    end
end

for path, item in plan.instances do
    check(not seen[string.lower(path)], "alias")
    seen[string.lower(path)] = true
    if item.source then
        local source = fs.readFile(item.source)
        check(serde.hash("sha256", source) == item.sha, "source")
        check(not source:find("LOOP_RESULT", 1, true), "diagnostic")
        if item.class == "LocalScript" or path:sub(1, 13) == "StarterPlayer" then
            for _, dot in {"·", "•", "⋅", "∙", "‧"} do
                check(not source:find(dot, 1, true), "copy")
            end
        end
    end
end
if not post then
    print("LOOP_OK inventory")
    return
end

local rb = require("@lune/roblox")
local model = rb.deserializePlace(fs.readFile(args[1]))
local found = {}
for _, node in model:GetDescendants() do
    local path = node:GetFullName()
    local item = plan.instances[path]
    check(item and node.ClassName == item.class and not found[path], "inventory")
    found[path] = true
    if node:IsA("LuaSourceContainer") then
        check(item.source and node.Source == fs.readFile(item.source), "script")
        if node:IsA("BaseScript") then
            check(not node.Disabled, "disabled")
        end
    elseif node:IsA("RemoteEvent") or node:IsA("RemoteFunction") then
        check(plan.remotes[path] == node.ClassName, "remote")
    elseif item.property then
        check(node[item.property] == item.value, "asset")
    end
end
for path in plan.instances do
    check(found[path], "missing")
end
print("LOOP_OK place")
