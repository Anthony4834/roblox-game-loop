-- Every movement the menus make. Each has one job, a fixed length and a quiet version for players who want less motion.
local TweenService = game:GetService("TweenService")
local RunService = game:GetService("RunService")
local Motion = {}
local calm = function() return false end
-- quick answers a press, pop brings something in, settle lets it rest, leave takes it away faster than it came.
Motion.time = {quick = 0.08, pop = 0.24, settle = 0.16, leave = 0.12, count = 0.5, toast = 2.4}
local EASE = {
    quick = TweenInfo.new(0.08, Enum.EasingStyle.Quad, Enum.EasingDirection.Out),
    pop = TweenInfo.new(0.24, Enum.EasingStyle.Back, Enum.EasingDirection.Out),
    settle = TweenInfo.new(0.16, Enum.EasingStyle.Quad, Enum.EasingDirection.Out),
    leave = TweenInfo.new(0.12, Enum.EasingStyle.Quad, Enum.EasingDirection.In),
    breathe = TweenInfo.new(0.7, Enum.EasingStyle.Sine, Enum.EasingDirection.InOut, -1, true),
    turn = TweenInfo.new(14, Enum.EasingStyle.Linear, Enum.EasingDirection.Out, -1),
}
local running = {} -- the tween now playing on each item, by what it changes

function Motion.start(isCalm)
    calm = isCalm or calm
end
function Motion.calm()
    return calm()
end
local function play(item, slot, info, goal)
    local own = running[item]
    if not own then
        own = {}
        running[item] = own
        item.Destroying:Once(function() running[item] = nil end)
    end
    if own[slot] then own[slot]:Cancel() end
    local tween = TweenService:Create(item, info, goal)
    own[slot] = tween
    tween:Play()
    return tween
end
local function size(item)
    local found = item:FindFirstChild("Motion")
    if found then return found end
    local scale = Instance.new("UIScale")
    scale.Name = "Motion"
    scale.Parent = item
    return scale
end

-- Something new: a window, a reward, a toast.
function Motion.pop(item)
    item.Visible = true
    local scale = size(item)
    if calm() then
        scale.Scale = 1
        return
    end
    scale.Scale = 0.7
    play(scale, "Scale", EASE.pop, {Scale = 1})
end
-- Takes it away again and then hides it.
function Motion.leave(item, after)
    local scale = size(item)
    local function done()
        item.Visible = false
        scale.Scale = 1
        if after then after() end
    end
    if calm() then
        done()
        return
    end
    play(scale, "Scale", EASE.leave, {Scale = 0.85}).Completed:Once(function(state)
        if state == Enum.PlaybackState.Completed then done() end
    end)
end
-- A number that has just changed, or a button that has just become worth pressing.
function Motion.bump(item, by)
    if calm() then return end
    local scale = size(item)
    scale.Scale = by or 1.15
    play(scale, "Scale", EASE.settle, {Scale = 1})
end
function Motion.grow(item, to)
    if calm() then return end
    play(size(item), "Scale", EASE.quick, {Scale = to})
end
-- The one thing to press now. Never more than one on the screen.
function Motion.breathe(item, on)
    local scale = size(item)
    if on and not calm() then
        scale.Scale = 1
        play(scale, "Scale", EASE.breathe, {Scale = 1.05})
    elseif running[scale] and running[scale].Scale then
        running[scale].Scale:Cancel()
        scale.Scale = 1
    end
end
function Motion.turn(item)
    if calm() then return end
    item.Rotation = 0
    play(item, "Rotation", EASE.turn, {Rotation = 360})
end
function Motion.move(item, position, kind)
    if calm() then
        item.Position = position
        return
    end
    play(item, "Position", EASE[kind or "settle"], {Position = position})
end
function Motion.fill(item, part)
    local goal = UDim2.fromScale(math.clamp(part, 0, 1), 1)
    if calm() then item.Size = goal else play(item, "Size", EASE.settle, {Size = goal}) end
end
-- No: too poor, locked, full. Three short shakes about the resting place.
function Motion.refuse(item)
    if calm() then return end
    local own = running[item]
    if own and own.refuse then return end
    if not own then
        own = {}
        running[item] = own
        item.Destroying:Once(function() running[item] = nil end)
    end
    own.refuse = true
    local rest, began = item.Position, os.clock()
    local link
    link = RunService.PreRender:Connect(function()
        local u = (os.clock() - began) / 0.24
        if u >= 1 or not item.Parent then
            item.Position = rest
            own.refuse = nil
            link:Disconnect()
        else
            item.Position = rest + UDim2.fromOffset(math.sin(u * math.pi * 6) * 7 * (1 - u), 0)
        end
    end)
end
-- Something is about to burst: it rocks from side to side, harder and harder. Then after runs.
function Motion.rattle(item, long, after)
    local began = os.clock()
    local link
    link = RunService.PreRender:Connect(function()
        local u = (os.clock() - began) / long
        if not item.Parent then
            link:Disconnect()
        elseif u >= 1 then
            link:Disconnect()
            item.Rotation = 0
            after()
        elseif not calm() then
            item.Rotation = math.sin(u * math.pi * 7) * 16 * u
        end
    end)
end
-- Runs a number up or down to its new value. show turns the number into text.
function Motion.count(label, from, to, show)
    if calm() or from == to then
        label.Text = show(to)
        return
    end
    local own = running[label] or {}
    running[label] = own
    local mine, began = {}, os.clock()
    own.count = mine
    local link
    link = RunService.PreRender:Connect(function()
        local u = math.min(1, (os.clock() - began) / Motion.time.count)
        if own.count ~= mine or not label.Parent then
            link:Disconnect()
            return
        end
        label.Text = show(from + (to - from) * (1 - (1 - u) ^ 3))
        if u == 1 then link:Disconnect() end
    end)
end
-- A number or picture that rises from a point and fades: every hit and every payment.
function Motion.rise(item, from, tall)
    item.Visible = true
    local began = os.clock()
    local own = running[item] or {}
    running[item] = own
    local mine = {}
    own.rise = mine
    local lines = item:FindFirstChildWhichIsA("UIStroke")
    local link
    link = RunService.PreRender:Connect(function()
        local u = (os.clock() - began) / 0.8
        if own.rise ~= mine or not item.Parent then
            link:Disconnect()
            return
        end
        if u >= 1 then
            item.Visible = false
            link:Disconnect()
            return
        end
        local up = if calm() then 0.5 else 1 - (1 - u) ^ 3
        item.Position = UDim2.fromOffset(from.X, from.Y - (tall or 90) * up)
        local fade = math.clamp((u - 0.55) / 0.45, 0, 1)
        if item:IsA("TextLabel") then item.TextTransparency = fade else item.ImageTransparency = fade end
        if lines then lines.Transparency = fade end
    end)
end
return Motion
