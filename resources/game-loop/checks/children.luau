-- Inspect delivered model data only. Never run model code.
local roblox = require("@lune/roblox")
local serde = require("@lune/serde")
local fs = require("@lune/fs")
local ids = {}
local function add(kind, content)
    if content == "" then return end
    local id = assert(content:match("^rbxassetid://(%d+)$") or content:match("^https?://www.roblox.com/asset/%?id=(%d+)$"))
    assert(ids[id] == nil or ids[id] == kind)
    ids[id] = kind
end
local function inspect(o)
    if o:IsA("MeshPart") then
        add("Mesh", o.MeshId)
        add("Image", o.TextureID)
    elseif o:IsA("SpecialMesh") then
        add("Mesh", o.MeshId)
        add("Image", o.TextureId)
    else
        assert(o:IsA("Model") or o:IsA("Folder") or o:IsA("Part") or o:IsA("Attachment")
            or o:IsA("WeldConstraint") or o:IsA("Bone"))
    end
end
for _, root in roblox.deserializeModel(fs.readFile("model.rbxm")) do
    inspect(root)
    for _, o in root:GetDescendants() do inspect(o) end
end
print(serde.encode("json", ids))
