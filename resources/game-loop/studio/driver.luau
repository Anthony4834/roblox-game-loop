-- Lune owns the copy. Trial data never becomes Luau source.
-- Patterns from work/framepass/build.luau and work/close-relics/build.luau.
local fs = require("@lune/fs")
local rb = require("@lune/roblox")
local serde = require("@lune/serde")
local args = require("@lune/process").args
assert(#args == 3 and not fs.isFile(args[3]))
local bytes = fs.readFile(args[1])
local config = fs.readFile(args[2])
local trial = serde.decode("json", config)
assert(trial.clients == 1 or trial.clients == 2)
assert(trial.mode ~= "clean" and #trial.nonce == 32)

local server = [==[
local run = game:GetService("RunService")
local test = game:GetService("StudioTestService")
local players = game:GetService("Players")
local rs = game:GetService("ReplicatedStorage")
local wire = rs.LoopWire
local cfg = game:GetService("HttpService"):JSONDecode(rs.LoopTrial.Value)
assert(run:IsStudio() and game.PlaceId == 0)
local ended, clients, views, chunks, turns = false, {}, {}, {}, {}
local serverId = game:GetService("HttpService"):GenerateGUID(false)
local function close(success)
    if ended then return end
    ended = true
    test:EndTest({trial=cfg.id, nonce=cfg.nonce, server=serverId, success=success,
        fixture=cfg.fixture, build=cfg.build, turns=turns,
        ended=true, views=views, chunks=chunks})
end
task.delay(cfg.durationMs / 1000 + 110, function() close(false) end)
local ok, args = pcall(test.GetTestArgs, test)
if not ok or not args or args.nonce ~= cfg.nonce or args.id ~= cfg.id
    or args.fixture ~= cfg.fixture or args.build ~= cfg.build or args.clients ~= cfg.clients then
    close(false)
    return
end
players.PlayerRemoving:Connect(function() close(false) end)
if cfg.clients == 2 then
    print("LOOP_PEER "..cfg.nonce.." "..cfg.fixture.." "..cfg.build.." "..serverId.." server")
end
local phase = "join"
local function receive(p, nonce, kind, data)
    assert(not ended and nonce == cfg.nonce)
    if kind == "hello" then
        assert(not clients[p] and #views < cfg.clients)
        local index = #views + 1
        clients[p] = index
        views[index] = {client="c"..index, uid=p.UserId, server=serverId, ready=false,
            actions=0, finished=false, nonce=nonce}
        wire:FireClient(p, nonce, "role", index, serverId)
        return
    end
    local v = assert(views[clients[p]])
    if kind == "ready" then
        assert(not v.ready)
        v.ready = true
        v.state = data
    elseif kind == "state" then
        assert(v.ready and not v.finished)
        v.state = data
    elseif kind == "samples" then
        assert(cfg.mode == "perf" and #data <= 120 and #chunks < 10000)
        table.insert(chunks, data)
    elseif kind == "action" then
        assert(v.ready and not v.finished)
        v.actions += 1
        v.state = data
    elseif kind == "finish" then
        assert(phase == "finish" and not v.finished and v.actions > 0 and data.held == 0)
        v.state, v.finished = data, true
        for _, a in views do if not a.finished then return end end
        close(#views == cfg.clients)
    else
        close(false)
    end
end
wire.OnServerEvent:Connect(function(...)
    if not pcall(receive, ...) then close(false) end
end)
-- Broker calls a finite vocabulary only. Hex digits carry data if normal MCP
-- input is unavailable. No game-supplied source, expressions, paths or instance IDs.
local port = Instance.new("BindableFunction")
port.Name = "LoopPort"
local digits, lastDown = "", nil
local actor = 1
local function dispatch(payload)
    for player, index in clients do
        if index == actor then
            wire:FireClient(player, cfg.nonce, "input", payload)
            return
        end
    end
    error("missing active player")
end
port.OnInvoke = function(cmd)
    assert(not ended)
    if cmd ~= "peek" then
        assert(#views == cfg.clients)
        for _, v in views do assert(v.ready) end
        if cmd == "first" or cmd == "second" then
            assert(phase == "play" and cfg.clients == 2 and digits == "" and not lastDown)
            actor = if cmd == "first" then 1 else 2
        elseif cmd:match("^[0-9a-f]$") then
            assert(#digits < 14)
            digits ..= cmd
        elseif cmd == "send" then
            assert(#digits == 14 and phase == "play")
            lastDown = if digits:sub(2,2) == "1" then digits else nil
            dispatch(digits)
            digits = ""
        elseif cmd == "release" then
            assert(lastDown and phase == "play" and digits == "")
            dispatch(lastDown:sub(1,1).."2"..lastDown:sub(3))
            lastDown = nil
        elseif cmd == "begin" then
            assert(phase == "join")
            phase = "play"
            wire:FireAllClients(cfg.nonce, cmd)
        elseif cmd == "final" then
            assert(phase == "play")
            phase = "final"
            wire:FireAllClients(cfg.nonce, cmd)
        elseif cmd == "finish" then
            assert(phase == "final")
            phase = "finish"
            task.delay(.35, function() wire:FireAllClients(cfg.nonce, "finish") end)
        else
            error("unsupported")
        end
    end
    return {trial=cfg.id, nonce=cfg.nonce, server=serverId, views=views, phase=phase, actor=actor}
end
port.Parent = game.ServerStorage

-- Multiplayer runs in separate Studio processes with anonymous MCP rows.
-- Only run this fixed route when the broker has tiled BOTH authenticated
-- client windows to the launch-specific size. No input to the Edit window.
if cfg.clients == 2 then
    local function tiled()
        if #views ~= 2 then return false end
        for _,v in views do
            if not v.ready or v.state.width ~= cfg.tileWidth or v.state.height ~= cfg.tileHeight then
                return false
            end
        end
        return true
    end
    local function step(cmd)
        assert(tiled() and not ended)
        return port:Invoke(cmd)
    end
    local function snapshot()
        return {views[1].state, views[2].state}
    end
    repeat task.wait(.1) until tiled() or ended
    -- 9 s more than the recorder needs, for the same reason as the wait in play.py's _open_pair.
    task.wait(14)
    step("begin")
    task.wait(1.5)
    for i, cmd in {"first","second"} do
        step(cmd)
        for _, key in {5,1,9} do
            local turn = {actor=i, key=key, before=snapshot()}
            local code = string.format("11%02x0000000000", key)
            for digit in code:gmatch(".") do step(digit) end
            step("send")
            task.wait(if key == 1 then .45 else .3)
            turn.down = snapshot()
            step("release")
            task.wait(.35)
            turn.up = snapshot()
            table.insert(turns, turn)
        end
    end
    step("final")
    task.wait(3)
    step("finish")
end
]==]

local client = [==[
-- https://create.roblox.com/docs/reference/engine/classes/VirtualInput
local run = game:GetService("RunService")
local stats = game:GetService("Stats")
local input = game:GetService("UserInputService")
local p = game:GetService("Players").LocalPlayer
local rs = game:GetService("ReplicatedStorage")
local cfg = game:GetService("HttpService"):JSONDecode(rs:WaitForChild("LoopTrial").Value)
local wire = rs:WaitForChild("LoopWire")
assert(run:IsStudio() and game.PlaceId == 0)
local function tell(kind, data) wire:FireServer(cfg.nonce, kind, data) end
local phase, sampling, samples = "join", cfg.mode == "perf", {}
local elapsed, role, ready, mark = 0, nil, false, 0
local epoch = DateTime.now().UnixTimestampMillis
local function flush()
    while #samples > 60 do
        local part = table.create(60)
        table.move(samples, 1, 60, 1, part)
        local tail = {}
        table.move(samples, 61, #samples, 1, tail)
        samples = tail
        tell("samples", part)
    end
    if #samples > 0 then tell("samples", samples) samples = {} end
end
local function clock() return math.round(elapsed * 1000) end
local focused, altered = true, false
input.WindowFocusReleased:Connect(function() focused = false end)
run.PreRender:Connect(function(dt)
    elapsed += dt
    if sampling then
        local item = stats:FindFirstChild("Scripts")
        local scriptCost = -1
        if item and item:IsA("StatsItem") then
            scriptCost = tonumber(item:GetValueString():match("^([%d.]+)%s*ms$")) or -1
        end
        table.insert(samples, {phase, clock(), dt*1000, stats:GetTotalMemoryUsageMb(),
            stats.RenderCPUFrameTime*1000, stats.RenderGPUFrameTime*1000,
            stats.SceneDrawcallCount, stats.SceneTriangleCount,
            scriptCost, focused, DateTime.now().UnixTimestampMillis-epoch})
        if role and #samples >= 60 then flush() end
    end
end)
local pg = p:WaitForChild("PlayerGui")
local camera, cameraType, surface
local pressed, serial, last, edge = {}, 0, "", ""
local press = nil -- Studio glides the pointer after a click. Movement never replaces the click's own receipt.
local eventMs = 0
local feedback, pending = nil, nil
-- Time the first locally observed consequence, never an MCP round trip. A new
-- action supersedes an unacknowledged one and cannot claim its predecessor's cue.
run.PreRender:Connect(function()
    if not pending or not ready or not p.Character then return end
    local q = pending
    local now = clock()
    if now-q.at > 2000 then pending = nil return end
    local delta = p.Character:GetPivot().Position-q.pos
    local turn = (workspace.CurrentCamera.CFrame.LookVector-q.dir).Magnitude
    local moved = (q.code == "Space" and delta.Y > .05) or
        (q.code:match("^[WASD]$") and Vector3.new(delta.X,0,delta.Z).Magnitude > .05)
    local aimed = (q.code == "MouseMovement" or q.code == "Touch") and turn > .001
    if moved or aimed or p:GetAttribute("Lights") ~= q.lights then
        feedback = {serial=q.serial, ms=now, delay=now-q.at}
        pending = nil
    end
end)
-- A respawn leaves the player without a character for a moment. Report the last known place until it returns.
local place = Vector3.zero
local function where()
    if p.Character then place = p.Character:GetPivot().Position end
    return place
end
local function state()
    local cam = workspace.CurrentCamera
    if cam ~= camera or cam.CameraType ~= cameraType then altered = true end
    local pos = where()
    local dir = cam.CFrame.LookVector
    local count = 0
    for _ in pressed do count += 1 end
    local lights = p:GetAttribute("Lights")
    local size = if cfg.phone then surface.AbsoluteSize else cam.ViewportSize
    return {ms=clock(), width=size.X, height=size.Y,
        camera=cam.CameraType.Name, altered=altered, focused=focused, held=count,
        pos={pos.X,pos.Y,pos.Z}, look={dir.X,dir.Y,dir.Z}, serial=serial, code=last,
        edge=edge, eventMs=eventMs, press=press, touch=input.TouchEnabled,
        inset=game:GetService("GuiService"):GetGuiInset().Y, locked=input.MouseBehavior ~= Enum.MouseBehavior.Default, mark=mark, feedback=feedback,
        lights=if type(lights) == "number" then lights else -1}
end
local function event(obj, change)
    if not ready or phase == "join" then return end
    local name = if obj.UserInputType == Enum.UserInputType.Keyboard then obj.KeyCode.Name
        else obj.UserInputType.Name
    if change == "move" and name ~= "Touch" and name ~= "MouseMovement" then return end
    local key = if name == "Touch" then obj else name
    if change == "down" then pressed[key] = true elseif change == "up" then pressed[key] = nil end
    serial += 1
    eventMs = clock()
    phase = "active"
    if change ~= "up" and not (name == "MouseMovement" and pending and pending.code ~= name) then
        pending = {serial=serial, at=clock(), pos=where(),
            dir=workspace.CurrentCamera.CFrame.LookVector, lights=p:GetAttribute("Lights"), code=name}
    end
    last, edge = name, change
    if name ~= "MouseMovement" then press = {serial=serial, code=name, edge=change, eventMs=eventMs} end
    tell("action", state())
end
input.InputBegan:Connect(function(o) event(o, "down") end)
input.InputEnded:Connect(function(o) event(o, "up") end)
input.InputChanged:Connect(function(o) event(o, "move") end)

-- A narrow optical clock binds every frame to this nonce, client and live game time.
-- The harness masks just these pixels before review. No camera or character writes.
local chirp
local function installClock()
    local gui = Instance.new("ScreenGui")
    gui.Name, gui.ResetOnSpawn, gui.DisplayOrder = "LoopClock", false, 2147483647
    gui.IgnoreGuiInset = true
    gui.ScreenInsets = Enum.ScreenInsets.None
    gui.ClipToDeviceSafeArea = false
    gui.Parent = pg
    surface = gui
    local cells = {}
    for i=1,60 do
        local cell = Instance.new("Frame")
        cell.BorderSizePixel = 0
        cell.Size = UDim2.fromOffset(3, 3)
        cell.Position = UDim2.fromOffset((if cfg.phone then 64 else 0)+(i-1)*3, 0)
        cell.Parent = gui
        cells[i] = cell
    end
    local tag = tonumber(string.sub(cfg.nonce,1,8),16)
    run.PreRender:Connect(function()
        local tail = role * 2^26 + mark * 2^24 + clock()
        for i, cell in cells do
            local bit = if i <= 32 then bit32.extract(tag, i-1) else bit32.extract(tail, i-33)
            cell.BackgroundColor3 = if bit == 1 then Color3.new(1,0,1) else Color3.new(0,1,0)
        end
    end)
    chirp = Instance.new("Sound")
    chirp.SoundId = "rbxasset://sounds/volume_slider.ogg"
    chirp.Parent = gui
    game:GetService("ContentProvider"):PreloadAsync({chirp})
    assert(chirp.IsLoaded)
end
local function sync(n)
    if chirp then
        run.PreRender:Wait()
        chirp:Play()
        -- Play queues audio ahead of the mixer. Schedule the calibration
        -- flash for playback, retaining the original QPC and sample clocks.
        task.wait(.065)
        mark = n
        task.wait(1)
        mark = 0
    end
end

local keys = {"W","A","S","D","E","F","Q","R","Space","One","Two","Three","Four"}
local vi
local function control(hex)
    assert(#hex == 14 and hex:match("^%x+$") and not input:GetFocusedTextBox())
    local kind, mode = tonumber(hex:sub(1,1),16), tonumber(hex:sub(2,2),16)
    local code = tonumber(hex:sub(3,4),16)
    local x, y = tonumber(hex:sub(5,8),16), tonumber(hex:sub(9,12),16)
    assert(hex:sub(13) == "00" and mode <= 2)
    local down = mode == 1
    -- The tester aims at the picture. On a phone that is the whole screen, and ViewportSize is only its safe area.
    local size = if cfg.phone then surface.AbsoluteSize else camera.ViewportSize
    local point = Vector2.new(math.round(x/65535*(size.X-1)), math.round(y/65535*(size.Y-1)))
    vi = vi or input:CreateVirtualInput()
    if kind == 1 then
        assert(mode ~= 0)
        vi:SendKey(down, Enum.KeyCode[assert(keys[code])], false)
    elseif kind == 2 then
        assert(mode ~= 0 and (code == 1 or code == 2))
        vi:SendMouseButton(point, Enum.UserInputType["MouseButton"..code], down, 0)
    elseif kind == 3 then
        vi:SendMousePosition(point)
    elseif kind == 4 then
        local dx, dy = x-32768, y-32768
        assert(math.abs(dx) <= 512 and math.abs(dy) <= 512)
        vi:SendMouseDelta(Vector2.new(dx,dy))
    elseif kind == 5 then
        assert(input.TouchEnabled and (code == 1 or code == 2))
        local states = Enum.UserInputState
        vi:SendTouch(code, if mode == 0 then states.Change elseif down then states.Begin else states.End, point)
    else
        error("unsupported")
    end
end
local function handle(nonce, cmd, data, serverId)
    assert(nonce == cfg.nonce)
    if cmd == "role" then
        assert(not role)
        role = data
        if sampling then flush() else installClock() end
        while not p.Character or not p.Character:FindFirstChild("HumanoidRootPart") do task.wait() end
        -- A character may already exist while the render surface is 1 x 1.
        -- Bind the actual player camera at readiness, never the temporary
        -- loading camera. No viewpoint or input is changed to obtain it.
        -- A game may script its own camera, so a solo run takes any other one.
        -- The time limit is for a game that keeps a fixed camera.
        local since = os.clock()
        local function loading(current)
            return current.CameraType == Enum.CameraType.Fixed and os.clock()-since < 3
        end
        local function playerCamera()
            local current = workspace.CurrentCamera
            if current and ((cfg.clients == 1 and not loading(current)) or (current.CameraType == Enum.CameraType.Custom and current.CameraSubject
                and p.Character and current.CameraSubject:IsDescendantOf(p.Character)))
                and current.ViewportSize.X >= 180 and current.ViewportSize.Y >= 120 then
                return current
            end
            return nil
        end
        repeat run.PreRender:Wait() until playerCamera()
        if cfg.clients == 2 then
            -- Qt can resize the render leaf again when the device toolbar loads.
            local size, since = workspace.CurrentCamera.ViewportSize, os.clock()
            repeat
                run.PreRender:Wait()
                local current = playerCamera()
                if not current then
                    since = os.clock()
                elseif size ~= current.ViewportSize then
                    size, since = current.ViewportSize, os.clock()
                end
            until size.X >= 180 and size.Y >= 120 and os.clock()-since >= 1.5
            print("LOOP_PEER "..cfg.nonce.." "..cfg.fixture.." "..cfg.build.." "..serverId.." c"..role
                .." "..size.X.." "..size.Y)
        end
        camera = assert(playerCamera())
        cameraType = camera.CameraType
        ready = true
        tell("ready", state())
        while ready do
            task.wait(.1)
            if ready then tell("state", state()) end
        end
    elseif cmd == "begin" then
        sync(1)
        phase = "idle"
    elseif cmd == "input" then
        assert(phase ~= "join")
        phase = "active"
        control(data)
    elseif cmd == "final" then
        sampling = false
        sync(2)
    elseif cmd == "finish" then
        ready, sampling = false, false
        flush()
        tell("finish", state())
    end
end
wire.OnClientEvent:Connect(function(...)
    if not pcall(handle, ...) then tell("error") end
end)
tell("hello")
]==]

local place = rb.deserializePlace(bytes)
local paths = {
    {place.ReplicatedStorage, "StringValue", "LoopTrial", config},
    {place.ReplicatedStorage, "RemoteEvent", "LoopWire"},
    {place.ServerScriptService, "Script", "LoopServer", server},
    {place.StarterPlayer.StarterPlayerScripts, "LocalScript", "LoopClient", client},
}
-- Which version of the main loop to play, while a game still has several. The game reads it when the server starts.
if trial.variant > 0 then table.insert(paths, {place.ReplicatedStorage, "IntValue", "LoopVariant", trial.variant}) end
for _, item in place:GetDescendants() do
    assert(item.Name ~= "LoopTrial" and item.Name ~= "LoopWire"
        and item.Name ~= "LoopServer" and item.Name ~= "LoopClient" and item.Name ~= "LoopPort" and item.Name ~= "LoopArm"
        and item.Name ~= "LoopVariant")
end
local normalized = rb.serializePlace(place)
for _, row in paths do
    local inst = rb.Instance.new(row[2])
    inst.Name = row[3]
    if row[2] == "StringValue" or row[2] == "IntValue" then inst.Value = row[4]
    elseif row[4] then inst.Source = row[4] end
    inst.Parent = row[1]
end
local result = rb.serializePlace(place)
local copy = rb.deserializePlace(result)
local roots = {copy.ReplicatedStorage, copy.ReplicatedStorage, copy.ServerScriptService,
    copy.StarterPlayer.StarterPlayerScripts, copy.ReplicatedStorage}
for i, row in paths do
    local inst = assert(roots[i]:FindFirstChild(row[3]))
    assert(inst.ClassName == row[2] and #inst:GetChildren() == 0)
    if row[2] == "StringValue" or row[2] == "IntValue" then assert(inst.Value == row[4])
    elseif row[4] then assert(inst.Source == row[4]) end
    inst:Destroy()
end
assert(rb.serializePlace(copy) == rb.serializePlace(rb.deserializePlace(normalized)), "unexpected delta")
fs.writeFile(args[3], result)
