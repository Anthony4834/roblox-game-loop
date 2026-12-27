-- The building blocks of every menu. A game chooses colours, icons and words. It never draws its own buttons.
-- Each block returns a table with item, the thing on the screen, and set, which takes only what has changed.
local Motion = require(script.Parent:WaitForChild("UiMotion"))
local Ui = {}
local function rgb(hex) return Color3.fromHex(hex) end
local WHITE = Color3.new(1, 1, 1)

local theme = {
    font = Enum.Font.FredokaOne,
    ink = rgb("26184A"), text = WHITE, note = rgb("FFE27A"), quiet = rgb("C9C0EA"),
    body = rgb("3A2C72"), well = rgb("251A50"), plate = rgb("5C3EB0"),
    go = rgb("2EB248"), pick = rgb("2880E8"), main = rgb("804EE0"), stop = rgb("D6384A"), hot = rgb("F5951E"),
    pink = rgb("EC4F8B"), gold = rgb("FFC02E"), off = rgb("686480"),
    common = rgb("8E9AB5"), uncommon = rgb("3DB65A"), rare = rgb("2F8BEA"), epic = rgb("9A54EC"), legendary = rgb("F5A21E"),
    mythic = rgb("E8407C"), special = rgb("2B2145"),
    icons = {}, -- name to picture
    studs = "", rays = "", -- tiling studs for window tops and cards, sun rays for behind a prize
}
Ui.size = {hero = 56, title = 28, button = 24, label = 18, small = 15, least = 11}
Ui.gap, Ui.touch = 8, 48
-- The icons in art/kit/icons.png, in order. Give them to Ui.sheet.
Ui.names = {"again", "aura", "bag", "bee", "bonk", "book", "brain", "camera", "captions", "chest", "clock", "close", "code", "crown", "drop", "egg", "friends", "gift", "gold", "head", "help", "lock", "motion", "music", "mute", "paw", "settings", "shop", "snack", "sound", "star", "tap", "up", "wall", "wins"}
Ui.rarity = {"common", "uncommon", "rare", "epic", "legendary", "mythic", "special"}
local sound = function(_) end

-- set holds colours, icons and textures to replace. heard is called with press, open, close, buy, refuse or prize.
function Ui.start(set, calm, heard)
    for name, value in set or {} do theme[name] = value end
    Motion.start(calm)
    sound = heard or sound
end
function Ui.colour(name)
    return if typeof(name) == "Color3" then name else theme[name or "pick"]
end
function Ui.sound(name)
    sound(name)
end

-- Enlarges everything in item together on a bigger screen. Roblox does that for places and sizes. Outlines and the
-- largest text size are done here. Returns the scale, and fit, which has to run whenever the screen changes.
function Ui.grow(item)
    local scale = Instance.new("UIScale")
    scale.Parent = item
    local sized = {}
    local function resize(piece)
        if piece:IsA("UIStroke") then
            piece.Thickness = sized[piece] * scale.Scale
        else
            piece.MaxTextSize = sized[piece] * scale.Scale
        end
    end
    local function add(piece)
        if sized[piece] or not (piece:IsA("UIStroke") or piece:IsA("UITextSizeConstraint")) then return end
        sized[piece] = if piece:IsA("UIStroke") then piece.Thickness else piece.MaxTextSize
        piece.Destroying:Once(function() sized[piece] = nil end)
        resize(piece)
    end
    item.DescendantAdded:Connect(add)
    for _, piece in item:GetDescendants() do add(piece) end
    return scale, function(space)
        local new = math.clamp(math.min(space.X / 1000, space.Y / 520), 1, 1.8)
        if new == scale.Scale then return new end
        scale.Scale = new
        for piece in sized do resize(piece) end
        return new
    end
end
-- Where a game puts its blocks. Sizes are written for a phone, and this enlarges them together on a bigger screen.
-- Give the player's PlayerGui and a name. full is for windows and prizes: it uses the whole height, also beside Roblox's own buttons.
local roots = {}
function Ui.root(parent, name, full)
    local gui = Instance.new("ScreenGui")
    gui.Name, gui.ResetOnSpawn = name, false
    gui.ZIndexBehavior = Enum.ZIndexBehavior.Sibling
    gui.ScreenInsets = if full then Enum.ScreenInsets.DeviceSafeInsets else Enum.ScreenInsets.CoreUISafeInsets
    gui.DisplayOrder = if full then 20 else 5
    local item = Instance.new("Frame")
    item.Name, item.BackgroundTransparency = "Root", 1
    local scale, enlarge = Ui.grow(item)
    roots[item] = {scale = scale, full = full}
    local function fit()
        local space = gui.AbsoluteSize
        if space.X <= 0 then return end
        local by = enlarge(space)
        item.Size = UDim2.fromScale(1 / by, 1 / by)
    end
    gui:GetPropertyChangedSignal("AbsoluteSize"):Connect(fit)
    item.Parent = gui
    gui.Parent = parent
    fit()
    return item
end
-- The width and height there is to lay out in.
function Ui.space(parent)
    return parent.AbsoluteSize / (if roots[parent] then roots[parent].scale.Scale else 1)
end
-- True on a screen so low that everything has to share it with the thumbs.
function Ui.short(parent)
    return Ui.space(parent).Y < 400
end

-- SMALL PIECES
-- A sheet is one picture with many icons in it: six columns of square cells, in the order of names. Later sheets add to earlier ones.
function Ui.sheet(image, names, cell, columns)
    cell, columns = cell or 170, columns or 6
    for i, name in names do
        theme.icons[name] = {image, Vector2.new((i - 1) % columns * cell, (i - 1) // columns * cell), Vector2.new(cell, cell)}
    end
end
-- Pictures of any size: name to {image, left and top, width and height}.
function Ui.pictures(list)
    for name, picture in list do theme.icons[name] = picture end
end
local function put(item, name, value)
    if item[name] ~= value then item[name] = value end
end
Ui.put = put
function Ui.round(item, by)
    local corner = Instance.new("UICorner")
    corner.CornerRadius = UDim.new(0, by)
    corner.Parent = item
    return corner
end
function Ui.line(item, thick, colour, letters)
    local line = Instance.new("UIStroke")
    line.ApplyStrokeMode = if letters then Enum.ApplyStrokeMode.Contextual else Enum.ApplyStrokeMode.Border
    line.Color = colour or theme.ink
    line.Thickness = thick
    line.LineJoinMode = Enum.LineJoinMode.Round
    line.Parent = item
    return line
end
-- Light at the top, darker below, over any colour.
function Ui.shade(item, low)
    local blend = Instance.new("UIGradient")
    blend.Rotation = 90
    blend.Color = ColorSequence.new(WHITE, Color3.new(low, low, low))
    blend.Parent = item
    return blend
end
function Ui.frame(parent, colour, by, see)
    local item = Instance.new("Frame")
    item.BackgroundColor3 = Ui.colour(colour)
    item.BackgroundTransparency = see or 0
    item.BorderSizePixel = 0
    if by then Ui.round(item, by) end
    item.Parent = parent
    return item
end
local function empty(parent)
    return Ui.frame(parent, WHITE, nil, 1)
end
function Ui.place(item, x, y, wide, tall)
    item.Position, item.Size = UDim2.fromOffset(x, y), UDim2.fromOffset(wide, tall)
end
-- Outlined words. kind is a name in Ui.size. They shrink to fit and never go under the smallest size.
function Ui.text(parent, kind, words, colour)
    local item = Instance.new("TextLabel")
    local most = if type(kind) == "number" then kind else Ui.size[kind or "label"]
    item.BackgroundTransparency = 1
    item.Font = theme.font
    item.TextColor3 = if colour then Ui.colour(colour) else theme.text
    item.Text = words or ""
    item.TextScaled = true
    item.TextWrapped = true
    local limit = Instance.new("UITextSizeConstraint")
    limit.MaxTextSize = most
    limit.MinTextSize = math.min(most, Ui.size.least)
    limit.Parent = item
    Ui.line(item, if most >= 40 then 4 elseif most >= 24 then 2.5 else 2, theme.ink, true)
    item.Parent = parent
    return item
end
-- Puts a picture on an ImageLabel by its name in the theme. An unknown name shows nothing. Returns whether there is one.
function Ui.draw(item, name)
    local found = theme.icons[name] or (if name == "studs" or name == "rays" then theme[name] else nil) or ""
    if type(found) == "table" then
        put(item, "ImageRectOffset", found[2])
        put(item, "ImageRectSize", found[3])
        found = found[1]
    else
        put(item, "ImageRectSize", Vector2.zero)
    end
    if type(found) == "string" then put(item, "Image", found) else item.ImageContent = found end
    return found ~= ""
end
function Ui.has(name)
    return name ~= nil and theme.icons[name] ~= nil
end
function Ui.icon(parent, name)
    local item = Instance.new("ImageLabel")
    item.BackgroundTransparency = 1
    item.ScaleType = Enum.ScaleType.Fit
    Ui.draw(item, name)
    item.Parent = parent
    return item
end
local function studs(parent, by, see)
    if theme.studs == "" then return end
    local item = Instance.new("ImageLabel")
    item.Name = "Studs"
    item.BackgroundTransparency = 1
    Ui.draw(item, "studs")
    item.ImageTransparency = see or 0.86
    item.ScaleType = Enum.ScaleType.Tile
    item.TileSize = UDim2.fromOffset(28, 28)
    item.Size = UDim2.fromScale(1, 1)
    Ui.round(item, by)
    item.Parent = parent
end
-- Raised block: dark rim, thick lower lip, coloured top, a strip of gloss. Buttons, counters and tabs are all this.
local LIP = 6
local function block(parent, class, colour, by)
    local item = Instance.new(class)
    item.BackgroundColor3 = theme.ink
    item.BorderSizePixel = 0
    Ui.round(item, by)
    local top = Ui.frame(item, colour, by - 3)
    top.Name = "Top"
    top.Position, top.Size = UDim2.fromOffset(3, 3), UDim2.new(1, -6, 1, -3 - LIP)
    Ui.shade(top, 0.8)
    local gloss = Ui.frame(top, WHITE, by - 5, 0.8)
    gloss.Position, gloss.Size = UDim2.fromOffset(4, 3), UDim2.new(1, -8, 0.32, 0)
    item.Parent = parent
    return item, top
end

-- BUTTON. look is go, pick, main, stop, hot, off or any colour name. Give onPress, or leave it out and call press.
-- set takes text, icon, look, on, picked and key, the keyboard key that does the same.
function Ui.button(parent, p)
    local item, top = block(parent, "TextButton", p.look, 14)
    item.Name = p.name or p.text or "Button"
    item.Text = ""
    item.AutoButtonColor = false
    item.Active = true
    item.AnchorPoint = Vector2.new(0.5, 0.5)
    local say = Ui.text(top, p.size or "button", p.text)
    local picture = Ui.icon(top, p.icon)
    say.ZIndex, picture.ZIndex = 3, 3
    local edge = Ui.line(item, 4, WHITE)
    edge.Enabled = false
    local own = {item = item, top = top, say = say, picture = picture, edge = edge, on = p.on ~= false}
    local shown = p.icon
    local function arrange()
        local has, words = Ui.has(shown), say.Text ~= ""
        picture.Visible, say.Visible = has, words
        if has and words then
            local side = p.iconSize or 26
            picture.Position, picture.Size = UDim2.new(0, 7, 0.5, -side / 2), UDim2.fromOffset(side, side)
            -- On a large button the words stay in the middle. On a small one they take all the room beside the picture.
            local right = if side >= 32 then side + 11 else 7
            say.Position, say.Size = UDim2.fromOffset(side + 11, 2), UDim2.new(1, -side - 11 - right, 1, -4)
        else
            picture.Position, picture.Size = UDim2.fromScale(0.12, 0.08), UDim2.fromScale(0.76, 0.84)
            say.Position, say.Size = UDim2.fromOffset(6, 2), UDim2.new(1, -12, 1, -4)
        end
    end
    function own.set(new)
        if new.text and new.text ~= say.Text or new.icon then
            say.Text = new.text or say.Text
            if new.icon then
                shown = new.icon
                Ui.draw(picture, shown)
            end
            arrange()
        end
        if new.key ~= nil then
            if new.key and not own.cap then
                own.cap = Ui.badge(item, new.key, "plate")
                own.cap.item.Position = UDim2.fromOffset(6, 5)
            end
            if own.cap then
                own.cap.item.Visible = new.key ~= false
                own.cap.say.Text = new.key or ""
                own.cap.item.Size = UDim2.fromOffset(14 + 9 * utf8.len(new.key or ""), 24)
            end
        end
        if new.look then p.look = new.look end
        if new.on ~= nil then own.on = new.on end
        if new.picked ~= nil then edge.Enabled = new.picked end
        put(top, "BackgroundColor3", if own.on then Ui.colour(p.look) else theme.off)
        put(say, "TextColor3", if own.on then theme.text else theme.quiet)
    end
    function own.down(is)
        top.Position = UDim2.fromOffset(3, if is then 3 + LIP - 2 else 3)
    end
    function own.press()
        own.down(true)
        task.delay(Motion.time.quick, own.down, false)
        sound(if own.on then p.heard or "press" else "refuse")
        if not own.on then Motion.refuse(item) end
    end
    if p.onPress then
        item.MouseEnter:Connect(function() Motion.grow(item, 1.04) end)
        item.MouseLeave:Connect(function()
            own.down(false)
            Motion.grow(item, 1)
        end)
        item.Activated:Connect(function()
            own.press()
            if own.on then p.onPress() end
        end)
    end
    own.set({picked = p.picked == true})
    arrange()
    return own
end
-- A price. Robux and game money look the same, except for the sign in front. Short of money it turns gray but keeps the price.
local ROBUX = utf8.char(0xE002)
function Ui.price(parent, p)
    return Ui.button(parent, {name = "Price", text = p.text, icon = p.icon, look = "go", size = p.size or "label", iconSize = p.iconSize or 20,
        on = p.on, onPress = p.onPress, heard = "buy"})
end
-- SIDE BUTTON. A picture with one word under it, and a red dot when something waits inside.
function Ui.side(parent, p)
    local own = Ui.button(parent, {name = p.text, icon = p.icon, look = p.look or "pick", onPress = p.onPress})
    local name = Ui.text(own.item, "small", p.text)
    name.AnchorPoint = Vector2.new(0.5, 0.5)
    name.Position, name.Size, name.ZIndex = UDim2.new(0.5, 0, 1, -3), UDim2.new(1, 12, 0, 18), 4
    local dot = Ui.badge(own.item, "!", "stop")
    dot.item.Position, dot.item.Size = UDim2.new(1, -4, 0, 4), UDim2.fromOffset(22, 22)
    dot.item.Visible = p.waiting == true
    function own.waiting(is)
        if is and not dot.item.Visible then Motion.pop(dot.item) end
        dot.item.Visible = is
    end
    return own
end
-- All side buttons at the left, below top. On a low screen they stand in one row, clear of the stick under the left thumb.
function Ui.sides(parent, top, list)
    local all = {}
    for i, row in list do all[i] = Ui.side(parent, row) end
    local function fit()
        local low = Ui.short(parent)
        local size, columns = if low then 50 else 62, if low then #all else 2
        for i, own in all do
            local column, row = (i - 1) % columns, (i - 1) // columns
            own.item.Position = UDim2.fromOffset(12 + size / 2 + column * (size + 12), top + size / 2 + row * (size + 20))
            own.item.Size = UDim2.fromOffset(size, size)
        end
    end
    parent:GetPropertyChangedSignal("AbsoluteSize"):Connect(fit)
    fit()
    return all
end
-- BADGE. One or two words on a corner: NEW, BEST VALUE, x3.
function Ui.badge(parent, words, look)
    local item = Ui.frame(parent, look or "stop", 11)
    item.Name = "Badge"
    item.AnchorPoint = Vector2.new(0.5, 0.5)
    item.Size, item.ZIndex = UDim2.fromOffset(16 + 9 * utf8.len(words), 22), 6
    Ui.line(item, 2.5)
    Ui.shade(item, 0.84)
    local say = Ui.text(item, "small", words)
    say.Position, say.Size = UDim2.fromOffset(3, 1), UDim2.new(1, -6, 1, -2)
    return {item = item, say = say}
end
-- COUNTER. Money or a stat. It runs to a new value and jumps.
function Ui.counter(parent, p)
    local item = Ui.frame(parent, "plate", 14)
    item.Name = p.name or "Counter"
    Ui.line(item, 3)
    Ui.shade(item, 0.82)
    local picture = Ui.icon(item, p.icon)
    picture.AnchorPoint = Vector2.new(0.5, 0.5)
    picture.Position, picture.Size, picture.ZIndex = UDim2.new(0, 14, 0.5, 0), UDim2.new(1.35, 0, 1.35, 0), 3
    picture.SizeConstraint = Enum.SizeConstraint.RelativeYY
    local say = Ui.text(item, "button", "")
    say.TextXAlignment = Enum.TextXAlignment.Left
    -- The picture is taller than the plate and hangs over its left end. The number starts after it.
    local function fit()
        local from = math.floor(18 + item.Size.Y.Offset * 0.68)
        say.Position, say.Size = UDim2.new(0, from, 0, 2), UDim2.new(1, -from - 8, 1, -4)
    end
    item:GetPropertyChangedSignal("Size"):Connect(fit)
    fit()
    local show, value = p.show or tostring, nil
    local own = {item = item, say = say, picture = picture}
    function own.set(new)
        if new == value then return end
        if value then
            Motion.count(say, value, new, show)
            Motion.bump(picture, 1.25)
        else
            say.Text = show(new)
        end
        value = new
    end
    if p.value then own.set(p.value) end
    return own
end
-- METER. Progress with its words on it.
function Ui.meter(parent, p)
    local item = Ui.frame(parent, "well", 10)
    item.Name = p.name or "Meter"
    Ui.line(item, 3)
    local hold = empty(item)
    hold.Size, hold.ClipsDescendants = UDim2.fromScale(1, 1), true
    local fill = Ui.frame(hold, p.look or "go", 10)
    Ui.shade(fill, 0.78)
    fill.Size = UDim2.fromScale(math.clamp(p.part or 0, 0, 1), 1)
    local say = Ui.text(item, "small", p.text)
    say.Position, say.Size, say.ZIndex = UDim2.fromOffset(6, 0), UDim2.new(1, -12, 1, 0), 3
    return {item = item, say = say, fill = fill, set = function(new)
        if new.text then put(say, "Text", new.text) end
        if new.look then fill.BackgroundColor3 = Ui.colour(new.look) end
        if new.part then Motion.fill(fill, new.part) end
    end}
end

-- CARD. One thing to buy, wear or open. look is a colour or a rarity. art is a picture's name, or false to draw it yourself.
-- state is buy, poor, owned, wearing, locked or full. later is a step that needs the ones before it: everything can be
-- read, with a lock beside the price. fact shows a value where the price would be, with nothing to press.
-- value is what it does, in at most three words.
local WORDS = {owned = "OWNED", wearing = "EQUIPPED", full = "MAX"}
function Ui.card(parent, p)
    local item = Instance.new("TextButton")
    item.Name, item.Text, item.AutoButtonColor = p.name, "", false
    item.BackgroundColor3 = theme.ink
    item.BorderSizePixel = 0
    Ui.round(item, 14)
    item.Parent = parent
    local edge = Ui.line(item, 4, WHITE)
    local back = Ui.frame(item, p.look or "pick", 11)
    back.Position, back.Size = UDim2.fromOffset(3, 3), UDim2.new(1, -6, 1, -8)
    Ui.shade(back, 0.76)
    studs(back, 11)
    local wide = p.wide == true
    local name = Ui.text(back, "label", p.name)
    local value = Ui.text(back, "small", p.value, "note")
    local art = Instance.new(if p.art == false then "ViewportFrame" else "ImageLabel")
    art.Name, art.BackgroundTransparency = "Art", 1
    if art:IsA("ImageLabel") then
        art.ScaleType = Enum.ScaleType.Fit
        Ui.draw(art, p.art)
    end
    art.Parent = back
    if p.money == "robux" then p.price, p.money = ROBUX .. " " .. p.price, nil end
    local price = Ui.price(back, {text = p.price or "", icon = p.money, onPress = p.onPress})
    name.ZIndex, value.ZIndex, art.ZIndex = 3, 3, 2
    if wide then -- picture at the left, words in the middle, price at the right
        art.Position, art.Size = UDim2.new(0, 4, 0, 4), UDim2.new(0, p.artSize or 64, 1, -8)
        local from = (p.artSize or 64) + 12
        name.Position, name.Size = UDim2.new(0, from, 0.1, 0), UDim2.new(1, -from - 118, 0.42, 0)
        value.Position, value.Size = UDim2.new(0, from, 0.54, 0), UDim2.new(1, -from - 118, 0.34, 0)
        name.TextXAlignment, value.TextXAlignment = Enum.TextXAlignment.Left, Enum.TextXAlignment.Left
        price.item.Position, price.item.Size = UDim2.new(1, -58, 0.5, 0), UDim2.fromOffset(102, 44)
    else -- name, picture, what it does, price
        -- Long names get a second and a third line.
        local tall = p.nameTall or 22
        name.Position, name.Size = UDim2.fromOffset(6, 4), UDim2.new(1, -12, 0, tall)
        art.Position, art.Size = UDim2.new(0.08, 0, 0, tall + 4), UDim2.new(0.84, 0, 1, -tall - 70)
        value.Position, value.Size = UDim2.new(0, 6, 1, -64), UDim2.new(1, -12, 0, 18)
        price.item.Position, price.item.Size = UDim2.new(0.5, 0, 1, -23), UDim2.new(1, -16, 0, 38)
    end
    local lock = Ui.icon(back, "lock")
    lock.AnchorPoint, lock.Position, lock.Size, lock.ZIndex = Vector2.new(0.5, 0.5), UDim2.fromScale(0.5, 0.45), UDim2.fromOffset(38, 38), 5
    local badge = p.badge and Ui.badge(item, p.badge, p.badgeLook)
    if badge then badge.item.Position = UDim2.new(1, -badge.item.Size.X.Offset / 2 + 4, 0, 4) end
    local own = {item = item, art = art, price = price, name = name, value = value}
    function own.set(new)
        for key, now in new do p[key] = now end
        local state = p.state or "buy"
        put(name, "Text", if state == "locked" and not p.known then "???" else p.name)
        put(value, "Text", p.value or "")
        put(back, "BackgroundColor3", if state == "locked" then theme.off elseif state == "later" then Ui.colour(p.look):Lerp(theme.well, 0.55) else Ui.colour(p.look))
        put(lock, "Visible", state == "locked")
        if art:IsA("ImageLabel") then
            Ui.draw(art, p.art)
            put(art, "ImageColor3", if state == "locked" then Color3.new(0, 0, 0) else WHITE)
        end
        price.set({text = if state == "wearing" and p.on then p.on else WORDS[state] or p.price or "",
            icon = if state == "later" then "lock" elseif WORDS[state] or state == "locked" then "" else p.money or "",
            on = state == "buy" or state == "fact" or state == "wearing", look = if state == "fact" or state == "wearing" then "plate" else "go"})
        put(edge, "Enabled", p.picked == true)
    end
    own.set({})
    return own
end

-- WINDOW. A coloured top with its picture breaking out of the corner, a red close, and a body that scrolls.
-- tabs is a list of names. Only one window is open at a time.
-- With placed = true the game sets its place, shows it and handles its presses itself.
local open
function Ui.window(gui, p)
    local item = Ui.frame(gui, "ink", 20)
    item.Name = p.name
    item.AnchorPoint, item.Position = Vector2.new(0.5, 0.5), UDim2.fromScale(0.5, 0.5)
    item.Active, item.Visible, item.ZIndex = true, false, 20
    local inner = Ui.frame(item, "body", 16)
    inner.Position, inner.Size = UDim2.fromOffset(4, 4), UDim2.new(1, -8, 1, -10)
    Ui.shade(inner, 0.86)
    local top = Ui.frame(inner, p.look or "pick", 16)
    top.Name, top.Size = "Top", UDim2.new(1, 0, 0, 48)
    Ui.shade(top, 0.8)
    studs(top, 16, 0.84)
    local rule = Ui.frame(inner, "ink")
    rule.Position, rule.Size = UDim2.fromOffset(0, 44), UDim2.new(1, 0, 0, 4)
    local picture = Ui.icon(item, p.icon)
    picture.AnchorPoint, picture.Rotation = Vector2.new(0.5, 0.5), -8
    picture.Position, picture.Size, picture.ZIndex = UDim2.fromOffset(30, 20), UDim2.fromOffset(76, 76), 4
    local has = Ui.has(p.icon)
    local title = Ui.text(top, "title", p.title)
    title.Position, title.Size = UDim2.fromOffset(if has then 74 else 18, 4), UDim2.new(1, if has then -140 else -80, 1, -10)
    title.TextXAlignment, title.ZIndex = Enum.TextXAlignment.Left, 3
    local own = {item = item, title = title}
    local cross = Ui.button(item, {name = "Close", icon = "close", text = if Ui.has("close") then "" else "X", look = "stop", heard = "close",
        onPress = if p.placed then nil elseif p.onClose then p.onClose else function() own.close() end})
    cross.item.Position, cross.item.Size, cross.item.ZIndex = UDim2.new(1, -26, 0, 22), UDim2.fromOffset(48, 48), 5
    own.cross = cross
    local head = if p.tabs then 104 else 58
    if p.tabs then
        local row = empty(inner)
        row.Name, row.Position, row.Size = "Tabs", UDim2.fromOffset(10, 56), UDim2.new(1, -20, 0, 42)
        own.tabs = {}
        for i, name in p.tabs do
            local tab
            tab = Ui.button(row, {text = name, size = "label", look = "plate", onPress = function() own.tab(i) end})
            tab.item.Position, tab.item.Size = UDim2.new((i - 0.5) / #p.tabs, 0, 0.5, 0), UDim2.new(1 / #p.tabs, -6, 1, 0)
            own.tabs[i] = tab
        end
        function own.tab(i)
            for j, tab in own.tabs do tab.set({look = if j == i then "hot" else "plate"}) end
            if p.onTab then p.onTab(i) end
        end
    end
    local body = Instance.new("ScrollingFrame")
    body.Name, body.BackgroundTransparency, body.BorderSizePixel = "Body", 1, 0
    body.Position, body.Size = UDim2.fromOffset(8, head), UDim2.new(1, -16, 1, -head - 8 - (p.foot or 0))
    body.CanvasSize, body.AutomaticCanvasSize = UDim2.new(), Enum.AutomaticSize.Y
    body.ScrollBarThickness, body.ScrollBarImageColor3 = 8, theme.hot
    body.ScrollingDirection = Enum.ScrollingDirection.Y
    body.Parent = inner
    local pad = Instance.new("UIPadding")
    pad.PaddingTop, pad.PaddingBottom, pad.PaddingLeft, pad.PaddingRight = UDim.new(0, 6), UDim.new(0, 8), UDim.new(0, 5), UDim.new(0, 12)
    pad.Parent = body
    own.body = body
    if p.foot then
        own.foot = empty(inner)
        own.foot.Name, own.foot.Position, own.foot.Size = "Foot", UDim2.new(0, 12, 1, -p.foot - 6), UDim2.new(1, -24, 0, p.foot)
    end
    -- As large as asked for and never larger than the space inside the safe area.
    local function fit()
        local space = Ui.space(gui)
        -- Roblox's own buttons stand in the top corners, so a window that reaches up there stays between them.
        local side = if roots[gui] and roots[gui].full and space.Y < (p.tall or 400) + 120 then 210 else 24
        item.Size = UDim2.fromOffset(math.min(p.wide or 560, space.X - side), math.min(p.tall or 400, space.Y - 22))
        item.Position = UDim2.new(0.5, 0, 0.5, 5)
    end
    if not p.placed then
        gui:GetPropertyChangedSignal("AbsoluteSize"):Connect(fit)
        fit()
    end
    function own.open()
        if open == own then return end
        if open then open.close(true) end
        open = own
        sound("open")
        Motion.pop(item)
    end
    function own.close(quiet)
        if open == own then open = nil end
        if not quiet then sound("close") end
        Motion.leave(item)
    end
    if p.tabs then own.tab(p.at or 1) end
    return own
end
function Ui.opened()
    return open
end
-- Cards in as many columns as fit, each at least wide pixels.
function Ui.grid(parent, wide, tall)
    local grid = Instance.new("UIGridLayout")
    grid.CellPadding = UDim2.fromOffset(10, 10)
    grid.SortOrder = Enum.SortOrder.LayoutOrder
    local function fit()
        local root = parent:FindFirstAncestor("Root")
        local window = parent:FindFirstAncestorWhichIsA("Frame")
        while window and window.Parent ~= root do window = window.Parent end
        local pop = window and window:FindFirstChild("Motion")
        local space = parent.AbsoluteSize.X / (if roots[root] then roots[root].scale.Scale else 1) / (if pop then pop.Scale else 1) - 18
        if space <= 0 then return end
        local columns = math.max(1, math.floor((space + 10) / (wide + 10)))
        grid.CellSize = UDim2.fromOffset(math.floor((space - 10 * (columns - 1)) / columns), tall)
    end
    parent:GetPropertyChangedSignal("AbsoluteSize"):Connect(fit)
    grid.Parent = parent
    fit()
    return grid
end
function Ui.list(parent, gap)
    local list = Instance.new("UIListLayout")
    list.Padding = UDim.new(0, gap or 8)
    list.SortOrder = Enum.SortOrder.LayoutOrder
    list.HorizontalAlignment = Enum.HorizontalAlignment.Center
    list.Parent = parent
    return list
end
-- LADDER. Every step of one kind of upgrade in one window, from the first to the last, with its price. One kind, one
-- window. steps is a list of {name, look, price}. money is the icon of the money, and onBuy gets the number of the step.
-- set takes one {state, value} for each step. draw(i) gives the window for a step's model, and the player sees the step
-- to buy next without scrolling.
function Ui.ladder(gui, p)
    local own = Ui.window(gui, p)
    Ui.list(own.body, 8)
    local rows, at = {}, nil
    for i, step in p.steps do
        rows[i] = Ui.card(own.body, {name = step.name, look = step.look or p.look, wide = true, art = step.art or false, money = p.money, price = step.price,
            state = "later", onPress = function() p.onBuy(i) end})
        rows[i].item.Size, rows[i].item.LayoutOrder = UDim2.new(1, 0, 0, 66), i
    end
    own.rows = rows
    function own.show(i)
        own.body.CanvasPosition = Vector2.new(0, math.max(0, (i - 1) * 74 - 26) * (if roots[gui] then roots[gui].scale.Scale else 1))
    end
    -- list holds a {state, value} for each step, and next is the step to show.
    function own.steps(list, next, key)
        for i, new in list do
            rows[i].set({state = new.state, value = new.value, picked = i == next and new.state == "buy"})
            rows[i].price.set({key = if i == next and key then key else false})
        end
        if next ~= at then
            at = next
            if next then own.show(next) end
        end
    end
    return own
end
-- ROWS for settings. A switch says what it is once and shows its state by place, colour and picture.
function Ui.row(parent, text, icon)
    local item = Ui.frame(parent, "well", 12, 0.25)
    item.Name, item.Size = text, UDim2.new(1, 0, 0, 52)
    local picture = Ui.icon(item, icon)
    picture.Position, picture.Size = UDim2.fromOffset(10, 9), UDim2.fromOffset(34, 34)
    local name = Ui.text(item, "label", text)
    name.Position, name.Size = UDim2.fromOffset(if Ui.has(icon) then 54 else 14, 8), UDim2.new(0.55, -54, 1, -16)
    name.TextXAlignment = Enum.TextXAlignment.Left
    return item
end
function Ui.switch(parent, p)
    local row = Ui.row(parent, p.text, p.icon)
    local track = Instance.new("TextButton")
    track.Text, track.AutoButtonColor, track.BorderSizePixel = "", false, 0
    track.AnchorPoint, track.Position, track.Size = Vector2.new(1, 0.5), UDim2.new(1, -12, 0.5, 0), UDim2.fromOffset(76, 34)
    Ui.round(track, 17)
    Ui.line(track, 3)
    track.Parent = row
    local knob = Ui.frame(track, WHITE, 14)
    knob.Size = UDim2.fromOffset(28, 28)
    Ui.line(knob, 3)
    Ui.shade(knob, 0.82)
    local say = Ui.text(track, "small", "")
    local own = {item = row, track = track}
    function own.set(on)
        own.on = on
        track.BackgroundColor3 = if on then theme.go else theme.off
        say.Text = if on then "ON" else "OFF"
        say.Position, say.Size = UDim2.fromOffset(if on then 8 else 34, 4), UDim2.fromOffset(34, 26)
        Motion.move(knob, UDim2.fromOffset(if on then 45 else 3, 3), "quick")
    end
    own.set(p.on == true)
    if p.onChange then
        track.Activated:Connect(function()
            own.set(not own.on)
            sound("press")
            p.onChange(own.on)
        end)
    end
    return own
end
-- OPTION. A setting as one cell that moves to its next state with every press. For many settings on a low screen.
function Ui.option(parent, p)
    local item = Instance.new("TextButton")
    item.Name, item.Text, item.AutoButtonColor, item.Active = p.name or p.text, "", false, true
    item.AnchorPoint = Vector2.new(0.5, 0.5)
    item.BackgroundColor3, item.BorderSizePixel = theme.ink, 0
    Ui.round(item, 12)
    local edge = Ui.line(item, 4, WHITE)
    edge.Enabled = false
    local top = Ui.frame(item, "well", 10)
    top.Position, top.Size = UDim2.fromOffset(2, 2), UDim2.new(1, -4, 1, -5)
    local picture = Ui.icon(top, p.icon)
    picture.AnchorPoint, picture.Position, picture.Size = Vector2.new(0, 0.5), UDim2.new(0, 5, 0.5, 0), UDim2.fromOffset(32, 32)
    local say = Ui.text(top, "small", p.text)
    say.Position, say.Size, say.TextXAlignment = UDim2.fromOffset(43, 3), UDim2.new(1, -47, 0.5, -3), Enum.TextXAlignment.Left
    local pill = Ui.frame(top, "off", 8)
    pill.Position, pill.Size = UDim2.new(0, 43, 0.5, 1), UDim2.new(0, 52, 0.5, -5)
    local state = Ui.text(pill, 13, "")
    state.Position, state.Size = UDim2.fromOffset(3, 0), UDim2.new(1, -6, 1, 0)
    item.Parent = parent
    return {item = item, top = top, say = say, edge = edge, set = function(new)
        put(state, "Text", new)
        put(pill, "BackgroundColor3", if new == "ON" then theme.go elseif new == "OFF" or new == "0%" then theme.off else theme.pick)
    end}
end
-- Five steps are easier to hit with a thumb than a slider.
function Ui.steps(parent, p)
    local row = Ui.row(parent, p.text, p.icon)
    local own, bars = {item = row}, {}
    for i = 1, 5 do
        local bar = Instance.new("TextButton")
        bar.Text, bar.AutoButtonColor, bar.BorderSizePixel = "", false, 0
        bar.AnchorPoint, bar.Position = Vector2.new(0.5, 1), UDim2.new(1, -150 + i * 24, 1, -9)
        bar.Size = UDim2.fromOffset(17, 9 + i * 5)
        Ui.round(bar, 5)
        Ui.line(bar, 2.5)
        bar.Parent = row
        bars[i] = bar
        if p.onChange then
            local hit = Instance.new("TextButton")
            hit.Text, hit.BackgroundTransparency = "", 1
            hit.AnchorPoint, hit.Position, hit.Size = Vector2.new(0.5, 0.5), UDim2.new(1, -150 + i * 24, 0.5, 0), UDim2.fromOffset(24, 50)
            hit.ZIndex, hit.Parent = 4, row
            hit.Activated:Connect(function()
                own.set(if own.value == i and i == 1 then 0 else i)
                sound("press")
                p.onChange(own.value)
            end)
        end
    end
    function own.set(value)
        own.value = value
        for i, bar in bars do bar.BackgroundColor3 = if i <= value then theme.go else theme.off end
    end
    own.set(p.value or 5)
    return own
end

-- TOAST. News that needs no answer: one line, one picture, gone by itself. The same news twice adds up instead of stacking.
local toasts = {}
function Ui.toast(gui, p)
    local key = p.key or p.text
    for _, other in toasts do
        if other.key == key then
            other.times += 1
            other.till = os.clock() + Motion.time.toast
            other.say.Text = if p.again then p.again(other.times) else p.text .. " x" .. other.times
            Motion.bump(other.item)
            return
        end
    end
    if #toasts >= 3 then
        toasts[1].item:Destroy()
        table.remove(toasts, 1)
    end
    local item = Ui.frame(gui, p.look or "main", 14)
    item.Name, item.AnchorPoint, item.ZIndex = "Toast", Vector2.new(0.5, 0), 30
    local side = if p.icon then 34 else 0
    item.Size = UDim2.fromOffset(math.min(Ui.space(gui).X - 40, 40 + side + 11 * utf8.len(p.text)), 40)
    Ui.line(item, 3)
    Ui.shade(item, 0.82)
    local picture = Ui.icon(item, p.icon)
    picture.Position, picture.Size, picture.ZIndex = UDim2.fromOffset(4, -6), UDim2.fromOffset(50, 50), 2
    local say = Ui.text(item, "label", p.text)
    say.Position, say.Size = UDim2.fromOffset(side + 14, 4), UDim2.new(1, -side - 28, 1, -8)
    local own = {key = key, item = item, say = say, times = 1, till = os.clock() + Motion.time.toast}
    table.insert(toasts, own)
    local function stack()
        for i, other in toasts do other.item.Position = UDim2.new(0.5, 0, 0, (p.from or 84) + (i - 1) * 48) end
    end
    stack()
    Motion.pop(item)
    task.spawn(function()
        while item.Parent and os.clock() < own.till do task.wait(0.1) end
        local at = table.find(toasts, own)
        if not at then return end
        Motion.leave(item, function()
            table.remove(toasts, table.find(toasts, own) or 1)
            item:Destroy()
            stack()
        end)
    end)
end
-- Darkens everything behind a reward, up to the edges of the glass on a phone with a notch.
local function dim(gui, shade, see)
    if gui:IsA("ScreenGui") then gui.ClipToDeviceSafeArea = false end
    shade.BackgroundColor3, shade.BackgroundTransparency, shade.BorderSizePixel, shade.ZIndex = theme.ink, see, 0, 40
    shade.AnchorPoint, shade.Position, shade.Size = Vector2.new(0.5, 0.5), UDim2.fromScale(0.5, 0.5), UDim2.new(1, 600, 1, 600)
    shade.Parent = gui
end
-- PRIZE. The picture fills the screen, rays turn behind it, and one button takes it.
function Ui.prize(gui, p)
    local shade = Instance.new("TextButton")
    shade.Name, shade.Text, shade.AutoButtonColor = "Prize", "", false
    dim(gui, shade, 0.35)
    local hold = empty(shade)
    hold.AnchorPoint, hold.Position, hold.Size = Vector2.new(0.5, 0.5), UDim2.fromScale(0.5, 0.5), UDim2.fromOffset(340, 300)
    local rays = Ui.icon(hold, "rays")
    rays.AnchorPoint, rays.Position, rays.Size = Vector2.new(0.5, 0.5), UDim2.new(0.5, 0, 0.5, -20), UDim2.fromOffset(460, 460)
    rays.ImageColor3, rays.ImageTransparency = Ui.colour(p.look or "gold"), 0.45
    Motion.turn(rays)
    local art = if p.art == false then Instance.new("ViewportFrame") else Ui.icon(hold, p.art)
    art.BackgroundTransparency, art.AnchorPoint, art.Parent = 1, Vector2.new(0.5, 0.5), hold
    art.Position, art.Size, art.ZIndex = UDim2.new(0.5, 0, 0.5, -20), UDim2.fromOffset(150, 150), 2
    local title = Ui.text(hold, "title", p.title, p.look or "gold")
    title.Position, title.Size, title.ZIndex = UDim2.fromOffset(0, 6), UDim2.new(1, 0, 0, 36), 3
    local value = Ui.text(hold, "button", p.value)
    value.Position, value.Size, value.ZIndex = UDim2.new(0, 0, 0.5, 58), UDim2.new(1, 0, 0, 30), 3
    local own = {item = shade, art = art}
    local take = Ui.button(hold, {text = p.button or "CLAIM", look = "go", heard = "press", onPress = function()
        Motion.leave(hold, function() shade:Destroy() end)
        if p.onPress then p.onPress() end
    end})
    take.item.Position, take.item.Size, take.item.ZIndex = UDim2.new(0.5, 0, 1, -26), UDim2.fromOffset(190, 56), 3
    own.take = take
    sound("prize")
    Motion.pop(hold)
    return own
end
-- REVEAL. What came out of an egg, a chest or a wheel. The box rattles, then its contents pop out over the rays. It
-- needs no button: it leaves by itself, or at the next click or tap. The game can be played on behind it.
-- p has from (the icon of the box), title, value, look and shown, which runs when the contents appear. Returns the
-- window for the contents. Draw the model in it, or set p.art to an icon instead.
local revealed = nil
-- True while a reveal covers the screen. A game that reads taps itself has to ignore them then.
function Ui.revealing()
    return revealed ~= nil
end
function Ui.reveal(gui, p)
    if revealed then revealed() end
    local shade = Instance.new("Frame")
    shade.Name = "Reveal"
    dim(gui, shade, 0.22)
    local hold = empty(shade)
    hold.AnchorPoint, hold.Position, hold.Size = Vector2.new(0.5, 0.5), UDim2.fromScale(0.5, 0.5), UDim2.fromOffset(420, 270)
    local rays = Ui.icon(hold, "rays")
    rays.AnchorPoint, rays.Position, rays.Size = Vector2.new(0.5, 0.5), UDim2.new(0.5, 0, 0, 90), UDim2.fromOffset(440, 440)
    rays.ImageColor3, rays.ImageTransparency = Ui.colour(p.look or "gold"), 0.35
    local art = if p.art then Ui.icon(hold, p.art) else Instance.new("ViewportFrame")
    art.Name, art.BackgroundTransparency, art.AnchorPoint, art.Parent = "Art", 1, Vector2.new(0.5, 0.5), hold
    art.Position, art.Size, art.ZIndex = UDim2.new(0.5, 0, 0, 90), UDim2.fromOffset(180, 180), 2
    local title, value = Ui.text(hold, "title", p.title), Ui.text(hold, "button", p.value, "gold")
    title.Position, title.Size, title.ZIndex = UDim2.fromOffset(0, 184), UDim2.new(1, 0, 0, 40), 3
    value.Position, value.Size, value.ZIndex = UDim2.fromOffset(0, 226), UDim2.new(1, 0, 0, 30), 3
    local box = Ui.icon(hold, p.from)
    box.AnchorPoint, box.Position, box.Size, box.ZIndex = art.AnchorPoint, art.Position, UDim2.fromOffset(150, 150), 2
    for _, piece in {rays, art, title, value} do piece.Visible = false end
    local out, taps = false, nil
    local function close()
        if taps then taps:Disconnect() end
        taps = nil
        shade:Destroy()
        -- A moment later, so that the tap that closed it does not also press what was behind it.
        task.delay(0.05, function()
            if revealed == close then revealed = nil end
        end)
    end
    local function leave()
        if taps then taps:Disconnect() end
        taps = nil
        if shade.Parent then Motion.leave(hold, close) end
    end
    revealed = close
    Motion.pop(box)
    Motion.rattle(box, 0.6, function()
        box:Destroy()
        rays.Visible, out = true, true
        Motion.turn(rays)
        for _, piece in {art, title, value} do Motion.pop(piece) end
        if p.shown then p.shown() end
        task.delay(p.stay or 2, leave)
    end)
    taps = game:GetService("UserInputService").InputBegan:Connect(function(input)
        local kind = input.UserInputType
        if out and (kind == Enum.UserInputType.Touch or kind == Enum.UserInputType.MouseButton1) then leave() end
    end)
    return art
end
-- ASK. Only before something that cannot be undone. The question is the title, and the buttons say what they do.
function Ui.ask(gui, p)
    local own
    own = Ui.window(gui, {name = "Ask", title = p.title, icon = p.icon, look = p.look or "stop", wide = 380, tall = 210, onClose = function()
        own.done()
    end})
    own.body.ScrollingEnabled = false
    local say = Ui.text(own.body, "label", p.text)
    say.Position, say.Size = UDim2.fromScale(0.04, 0), UDim2.new(0.92, 0, 1, -62)
    function own.done()
        own.close()
        task.delay(0.3, function() own.item:Destroy() end)
    end
    local no = Ui.button(own.body, {text = p.no or "KEEP IT", look = "off", size = "label", onPress = own.done})
    local yes = Ui.button(own.body, {text = p.yes, look = p.yesLook or "stop", size = "label", onPress = function()
        own.done()
        if p.onYes then p.onYes() end
    end})
    no.set({look = "plate"})
    no.item.Position, no.item.Size = UDim2.new(0.25, 0, 1, -30), UDim2.new(0.5, -10, 0, 50)
    yes.item.Position, yes.item.Size = UDim2.new(0.75, 0, 1, -30), UDim2.new(0.5, -10, 0, 50)
    own.open()
    return own
end
-- PROMPT. What a key or a tap does here: a verb, the thing, and the price if it has one.
-- parent can be a BillboardGui over the thing. part from 0 to 1 fills while the key is held.
function Ui.prompt(parent, p)
    local item = Ui.frame(parent, "ink", 14, 0.25)
    item.Name, item.AnchorPoint = "Prompt", Vector2.new(0.5, 0.5)
    local wide = 66 + 11 * math.max(utf8.len(p.text), utf8.len(p.note or ""))
    item.Size = UDim2.fromOffset(wide, 48)
    local cap = Ui.button(item, {name = "Key", text = p.key or "", icon = p.key and "" or "tap", look = "hot"})
    cap.item.Position, cap.item.Size = UDim2.fromOffset(25, 24), UDim2.fromOffset(38, 40)
    local hold = Ui.frame(item, "go", 3)
    hold.Position, hold.Size = UDim2.new(0, 50, 1, -7), UDim2.new(0, 0, 0, 5)
    local say = Ui.text(item, "label", p.text)
    say.Position, say.Size = UDim2.fromOffset(50, 4), UDim2.new(1, -58, if p.note then 0.52 else 1, if p.note then 0 else -8)
    say.TextXAlignment = Enum.TextXAlignment.Left
    if p.note then
        local note = Ui.text(item, "small", p.note, "note")
        note.Position, note.Size, note.TextXAlignment = UDim2.new(0, 50, 0.52, 0), UDim2.new(1, -58, 0.4, 0), Enum.TextXAlignment.Left
    end
    Motion.pop(item)
    return {item = item, say = say, down = cap.down, set = function(part)
        hold.Size = UDim2.new(0, (wide - 60) * math.clamp(part, 0, 1), 0, 5)
    end}
end
-- HINT. One short line that says what to do next, with an arrow at the thing itself.
function Ui.hint(parent, words)
    local own = Ui.button(parent, {name = "Hint", text = words, look = "main", size = "label"})
    return own
end
-- GOAL. What to do, how far, and what for.
function Ui.goal(parent, p)
    local item = Ui.frame(parent, "ink", 12, 0.35)
    item.Name, item.Size = "Goal", UDim2.fromOffset(220, 52)
    local picture = Ui.icon(item, p.icon)
    picture.Position, picture.Size = UDim2.fromOffset(4, 6), UDim2.fromOffset(40, 40)
    local say = Ui.text(item, "small", p.text)
    say.Position, say.Size, say.TextXAlignment = UDim2.fromOffset(50, 4), UDim2.new(1, -58, 0, 20), Enum.TextXAlignment.Left
    local meter = Ui.meter(item, {part = p.part, text = p.count})
    meter.item.Position, meter.item.Size = UDim2.fromOffset(50, 28), UDim2.new(1, -60, 0, 16)
    return {item = item, set = function(new)
        if new.text then say.Text = new.text end
        meter.set({part = new.part, text = new.count})
        if new.part and new.part >= 1 then Motion.bump(item, 1.1) end
    end}
end
return Ui
