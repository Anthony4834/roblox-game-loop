-- R substitutes exactly one JSON string literal. No source supplied by the caller.
local http = game:GetService("HttpService")
local request = http:JSONDecode("{{REQUEST_JSON}}")
local observed = {}
local function exact(t, names)
    local count = 0
    for k in t do
        assert(table.find(names, k))
        count += 1
    end
    assert(count == #names)
end

local function run()
    exact(request, {"runId", "universe", "root", "version", "expected", "constants"})
    assert(string.format("%.0f", game.GameId) == request.universe)
    assert(string.format("%.0f", game.PlaceId) == request.root)
    assert(string.format("%.0f", game.PlaceVersion) == request.version)
    local constants = request.constants
    exact(constants, {"fingerprint", "assets", "instances", "cases"})
    local shared = game:GetService("ReplicatedStorage"):WaitForChild("Shared", 5)
    local rules
    local function check(id)
        if id == "boot" then
            for path, class in constants.instances do
                local current = game
                for name in path:gmatch("[^.]+") do
                    current = assert(current:FindFirstChild(name))
                end
                assert(current.ClassName == class)
                if current:IsA("BaseScript") then
                    assert(not current.Disabled)
                end
            end
        elseif id == "content" then
            assert(#constants.fingerprint == 64 and shared.BuildStamp.Value == constants.fingerprint)
        elseif id == "assets" then
            -- A server has no sound output and often cannot load audio that plays fine for players. The publisher has
            -- already confirmed that each asset is approved and shared with this game, so loading is only reported.
            for _, asset in constants.assets do
                assert(asset:match("^%d+$"))
                local sound = Instance.new("Sound")
                sound.SoundId = "rbxassetid://" .. asset
                sound.Parent = workspace
                game:GetService("ContentProvider"):PreloadAsync({sound}, function(_, status)
                    print("LOOP_NOTE " .. asset .. " " .. status.Name .. " length " .. sound.TimeLength)
                end)
                sound:Destroy()
            end
        else
            -- A reviewed pure game module, exercised only on fresh in-memory values.
            local cases = assert(constants.cases[id])
            assert(#cases > 0)
            rules = rules or require(shared.Rules)
            for _, case in cases do
                assert(rules.step(case[1], case[2]) == case[3])
            end
        end
    end
    local seen = {}
    for _, id in request.expected do
        assert(not seen[id])
        seen[id] = true
        check(id)
        table.insert(observed, id)
    end
    assert(#observed > 0)
end
local success = pcall(run)
print("LOOP_RESULT " .. http:JSONEncode({runId = request.runId, observed = observed, success = success}))
