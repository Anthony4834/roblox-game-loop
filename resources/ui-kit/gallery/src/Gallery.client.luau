-- Shows every block in every state. Set the player's Page attribute to 1 to 8 to turn the page.
local Assets, Http = game:GetService("AssetService"), game:GetService("EncodingService")
local player = game:GetService("Players").LocalPlayer
local kit = script.Parent:WaitForChild("Kit")
local Ui, Motion = require(kit:WaitForChild("Ui")), require(kit:WaitForChild("UiMotion"))
local icons = {}
for _, folder in game:GetService("ReplicatedStorage"):WaitForChild("Pixels"):GetChildren() do
    local text = {}
    local parts = folder:GetChildren()
    table.sort(parts, function(a, b) return a.Name < b.Name end)
    for _, part in parts do table.insert(text, part.Value) end
    local size = Vector2.new(folder:GetAttribute("W"), folder:GetAttribute("H"))
    local image = Assets:CreateEditableImage({Size = size})
    image:WritePixelsBuffer(Vector2.zero, size, Http:Base64Decode(buffer.fromstring(table.concat(text))))
    icons[folder.Name] = Content.fromObject(image)
end
Ui.start({icons = icons, studs = icons.studs, rays = icons.rays}, function() return player:GetAttribute("Calm") == true end)
local screen = player:WaitForChild("PlayerGui")
local root, front = Ui.root(screen, "Gallery"), Ui.root(screen, "Front", true)
local function none() end
local function at(own, x, y, wide, tall)
    own.item.Position, own.item.Size = x and UDim2.new(x[1], x[2], y[1], y[2]), UDim2.fromOffset(wide, tall)
    return own
end
local pages = {}
-- 1. What is on the screen all the time
pages[1] = function(hold)
    local wins = Ui.counter(hold, {icon = "wins", value = 1200, show = function(n) return if n >= 1000 then string.format("%.1fK", n / 1000) else tostring(math.floor(n)) end})
    at(wins, {0, 26}, {0, 8}, 150, 40)
    local brain = Ui.counter(hold, {icon = "brain", value = 82})
    at(brain, {0, 26}, {0, 58}, 150, 40)
    Ui.sides(hold, 106, {{text = "Shop", icon = "shop", look = "hot", onPress = none}, {text = "Pets", icon = "paw", look = "go", onPress = none, waiting = true},
        {text = "Index", icon = "book", look = "pick", onPress = none}, {text = "Codes", icon = "code", look = "pink", onPress = none}})
    local bar = Ui.meter(hold, {part = 0.4, text = "82 / 50 IQ"})
    bar.item.AnchorPoint = Vector2.new(0.5, 0)
    at(bar, {0.5, 0}, {0, 14}, 280, 26)
    task.delay(1, function()
        wins.set(4800)
        bar.set({part = 0.8, text = "58 / 50 IQ"})
    end)
    at(Ui.button(hold, {text = "SIT", look = "go", size = "title", onPress = none}), {0.5, 0}, {1, -44}, 210, 64)
    local goal = Ui.goal(hold, {icon = "wall", text = "Break 3 walls", part = 0.33, count = "1/3"})
    goal.item.AnchorPoint = Vector2.new(1, 0)
    goal.item.Position = UDim2.new(1, -12, 0, 70)
    local prompt = Ui.prompt(hold, {key = "E", text = "Buy Crayon", note = "2 Wins"})
    prompt.item.Position = UDim2.fromScale(0.5, 0.5)
    prompt.set(0.6)
    local tap = Ui.prompt(hold, {text = "Hatch"})
    tap.item.Position = UDim2.new(0.5, 180, 0.5, 0)
    Ui.toast(root, {icon = "star", text = "New head!", look = "pink"})
    Ui.toast(root, {icon = "wins", text = "+3 Wins", look = "hot"})
end
local function cards(window, list, wide, tall, isWide)
    Ui.grid(window.body, wide, tall)
    for i, row in list do
        row.wide, row.onPress = isWide, none
        local card = Ui.card(window.body, row)
        card.item.LayoutOrder = i
    end
end
-- 2. One shop for one kind of thing: every step and its price
pages[2] = function(hold)
    local steps, states = {}, {}
    for i, row in {{"Crayon", "snack"}, {"Desk Gum", "gift"}, {"Battery", "clock"}, {"Old Phone", "camera"}, {"Lost Homework", "book"}, {"The Moon", "star"}} do
        steps[i] = {name = row[1], art = row[2], price = ({"2", "12", "75", "2.3K", "12K", "1.5M"})[i], look = Ui.rarity[i + 1]}
        states[i] = {value = "-" .. 2 ^ i .. " IQ", state = ({"owned", "wearing", "buy", "later", "later", "later"})[i]}
    end
    local own = Ui.ladder(hold, {name = "Snacks", title = "Snacks", icon = "snack", look = "pink", money = "wins", wide = 480, tall = 440, steps = steps, onBuy = none})
    own.steps(states, 3, "Q")
    own.open()
end
-- 3. Paid things, wide cards
pages[3] = function(hold)
    local window = Ui.window(hold, {name = "Robux", title = "Shop", icon = "shop", look = "pick", wide = 560, tall = 380})
    cards(window, {
        {name = "Starter Pack", value = "500 Wins + Bee", art = "gift", price = "99", money = "robux", look = "epic", badge = "BEST VALUE"},
        {name = "x2 Wins", value = "Forever", art = "wins", price = "249", money = "robux", look = "legendary"},
        {name = "x2 Bonks", value = "Forever", art = "bonk", price = "199", money = "robux", look = "mythic"},
        {name = "VIP", value = "x1.5 Wins + Tag", art = "star", state = "owned", look = "rare"},
    }, 400, 84, true)
    window.open()
end
-- 4. Starting again for more
pages[4] = function(hold)
    local window = Ui.window(hold, {name = "Drop", title = "Get Dropped", icon = "drop", look = "pink", wide = 440, tall = 330, foot = 64})
    window.body.ScrollingEnabled = false
    local gain = Ui.text(window.body, 40, "x2.8 IQ", "go")
    gain.Position, gain.Size = UDim2.fromScale(0.04, 0.12), UDim2.new(0.92, 0, 0, 46)
    local need = Ui.meter(window.body, {part = 1, text = "Level 5 / 5"})
    need.item.Position, need.item.Size = UDim2.fromScale(0.08, 0.7), UDim2.new(0.84, 0, 0, 30)
    local go = Ui.button(window.foot, {text = "GET DROPPED", look = "go", onPress = none})
    go.item.Position, go.item.Size = UDim2.new(0.5, 0, 0.5, 0), UDim2.new(0.7, 0, 1, -6)
    Motion.breathe(go.item, true)
    window.open()
end
-- 5. Settings
pages[5] = function(hold)
    local window = Ui.window(hold, {name = "Settings", title = "Settings", icon = "settings", look = "main", wide = 460, tall = 400})
    Ui.list(window.body)
    Ui.steps(window.body, {text = "Music", icon = "music", value = 3, onChange = none})
    Ui.steps(window.body, {text = "Sounds", icon = "sound", value = 5, onChange = none})
    Ui.switch(window.body, {text = "Captions", icon = "captions", on = true, onChange = none})
    Ui.switch(window.body, {text = "Less Motion", icon = "motion", on = false, onChange = none})
    Ui.switch(window.body, {text = "Face Cam", icon = "camera", on = true, onChange = none})
    window.open()
end
-- 6. A prize
pages[6] = function(hold)
    Ui.prize(hold, {title = "NEW BONKER!", value = "Rubber Chicken", art = "bonk", look = "legendary"})
end
-- 8. What came out of an egg
pages[8] = function(hold)
    Ui.reveal(hold, {from = "egg", art = "paw", title = "BEE", value = "x2 HITS", look = "epic", stay = 60})
end
-- 7. A question, and every rarity
pages[7] = function(hold)
    for i, name in Ui.rarity do
        local card = Ui.card(hold, {name = string.upper(string.sub(name, 1, 1)) .. string.sub(name, 2), value = "x" .. i, art = "egg", price = tostring(i * 10), money = "wins", look = name})
        card.item.Position, card.item.Size = UDim2.new((i - 0.5) / #Ui.rarity, -46, 0, 60), UDim2.fromOffset(92, 150)
    end
    Ui.ask(hold, {title = "Delete Bee?", text = "You can't get it back.", icon = "paw", yes = "DELETE", no = "KEEP IT"})
end
local function turn()
    local window = Ui.opened()
    if window then window.close(true) end
    for _, own in {root, front} do
        for _, item in own:GetChildren() do
            if item:IsA("GuiObject") then item:Destroy() end
        end
    end
    local page = player:GetAttribute("Page") or 1
    pages[page](if page == 1 then root else front)
end
player:GetAttributeChangedSignal("Page"):Connect(turn)
turn()
