-- RunScript on a disposable local place. Only the returned EndTest value counts.
-- https://create.roblox.com/docs/reference/engine/classes/StudioTestService
local http = game:GetService("HttpService")
local test = game:GetService("StudioTestService")
assert(game:GetService("RunService"):IsStudio() and game.PlaceId == 0)
local trial = game.ReplicatedStorage:WaitForChild("LoopTrial", 12)
if not trial then print("LOOP_FAILURE missing_trial") return end
local config = http:JSONDecode(trial.Value)
assert(config.clients == 1 or config.clients == 2)
print("LOOP_START " .. config.clients)
-- RunScript may start while Studio is still opening the document.
local arm = Instance.new("BindableFunction")
arm.Name = "LoopArm"
local armed = false
arm.OnInvoke = function()
    armed = true
    return config.nonce
end
arm.Parent = game.ServerStorage
local deadline = os.clock() + 60
repeat task.wait() until armed or os.clock() >= deadline
arm:Destroy()
if not armed then print("LOOP_FAILURE unbound") return end
task.wait(.5)
-- The disposable Edit controller survives the transition back from Play.
-- Do not replace an existing active simulator or create/edit a preset.
local simulator
local ok, result = pcall(function()
    if config.phone then
        local service = game:GetService("StudioDeviceSimulatorService")
        assert(service:GetDeviceAsync() == "default")
        local id = "samsung_galaxy_a06"
        local info = service:GetDeviceInfoAsync(id)
        assert(not info.IsCustom and info.DeviceForm == Enum.DeviceForm.Phone)
        simulator = service
        service:SetDeviceAsync(id)
        service:SetScalingModeAsync(Enum.DeviceSimulatorScalingMode.ActualResolution)
        assert(service:GetDeviceAsync() == id)
        task.wait(.5)
    end
    if config.clients == 2 then
        return test:ExecuteMultiplayerTestAsync(2, config)
    end
    return test:ExecutePlayModeAsync(config)
end)
if simulator then
    simulator:StopSimulationAsync()
    assert(simulator:GetDeviceAsync() == "default")
    if type(result) == "table" then result.restored = true end
end
if not ok then print("LOOP_FAILURE test_launch") return end
if type(result) ~= "table" or result.trial ~= config.id or result.nonce ~= config.nonce then
    print("LOOP_FAILURE test_result_" .. type(result))
    return
end
if result.ended ~= true or result.success ~= true or #result.views ~= config.clients then
    print("LOOP_FAILURE test_incomplete")
    return
end
local chunks = result.chunks
result.chunks = #chunks
for i, chunk in chunks do
    print("LOOP_SAMPLE " .. http:JSONEncode({nonce=config.nonce, seq=i, rows=chunk}))
end
print("LOOP_END " .. http:JSONEncode(result))
