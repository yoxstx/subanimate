-- SUBANIMATIONS · Roblox Studio plugin
--
-- Two ways to make a short:
--   1. Film it  · the SUBANIMATIONS server writes the story, voices every line,
--      scores it and renders the finished vertical MP4.
--   2. Studio 3D · builds a real 3D set, rigged cast, camera angles and
--      subtitles inside Roblox Studio, records the viewport with
--      StudioCaptureService, then sends the frames to SUBANIMATIONS to add the
--      narration, music and captions.
--
-- Install: download SubAnimations.rbxmx and put it in your Roblox Plugins
-- folder (or right-click it and choose "Save to Roblox"). Then open
-- Plugins → SUBANIMATIONS.
--
-- The plugin needs HTTP requests: Game Settings → Security → Allow HTTP Requests.
-- Recording 3D video also asks Studio for screenshot permission the first time.

local HttpService = game:GetService("HttpService")
local Lighting = game:GetService("Lighting")
local StarterGui = game:GetService("StarterGui")

local BASE_DEFAULT = "https://subanimate.lilbroontheflow.workers.dev"
local LOCAL_FALLBACK = "http://127.0.0.1:4173"

local toolbar = plugin:CreateToolbar("SUBANIMATIONS")
local openButton = toolbar:CreateButton("SUBANIMATIONS", "Open SUBANIMATIONS", "")
openButton.ClickableWhenViewportHidden = true

local widgetInfo = DockWidgetPluginGuiInfo.new(
	Enum.InitialDockState.Right,
	false,
	false,
	360,
	640,
	320,
	480
)
local widget = plugin:CreateDockWidgetPluginGui("SubAnimations", widgetInfo)
widget.Title = "SUBANIMATIONS"
widget.Name = "SUBANIMATIONS"

local C = {
	bg = Color3.fromRGB(15, 14, 18),
	panel = Color3.fromRGB(26, 25, 31),
	panel2 = Color3.fromRGB(36, 35, 42),
	text = Color3.fromRGB(246, 243, 238),
	muted = Color3.fromRGB(168, 164, 174),
	fire = Color3.fromRGB(255, 90, 31),
	fire2 = Color3.fromRGB(255, 138, 30),
	good = Color3.fromRGB(80, 200, 130),
	bad = Color3.fromRGB(255, 110, 100),
	line = Color3.fromRGB(58, 56, 66),
}

local token = plugin:GetSetting("subanimations_token") or plugin:GetSetting("roshot_token") or ""
local baseOverride = plugin:GetSetting("subanimations_base") or plugin:GetSetting("roshot_base")
local base = baseOverride or BASE_DEFAULT
local voices = {}
local voiceIndex = 1
local storyId = nil
local storyTitle = ""
local lastStory = nil
local lastCode = nil
local busy = false
local freeMode = true

-- Studio 3D state (see the "Studio 3D animation studio" section below)
local STUDIO_FOLDER = "SubAnimationsStudio"
local scene = nil
local sceneToken = 0
local studioRunning = false
local studioCancel = false
local studioSession = nil
local savedLighting = nil

local function make(class, props, parent)
	local inst = Instance.new(class)
	for k, v in pairs(props or {}) do
		inst[k] = v
	end
	if parent then
		inst.Parent = parent
	end
	return inst
end

local function corner(parent, radius)
	make("UICorner", { CornerRadius = UDim.new(0, radius or 8) }, parent)
end

local function padding(parent, px)
	make("UIPadding", {
		PaddingLeft = UDim.new(0, px),
		PaddingRight = UDim.new(0, px),
		PaddingTop = UDim.new(0, px),
		PaddingBottom = UDim.new(0, px),
	}, parent)
end

-- layout -------------------------------------------------------------------
local root = make("Frame", {
	Size = UDim2.fromScale(1, 1),
	BackgroundColor3 = C.bg,
	BorderSizePixel = 0,
}, widget)

local scroll = make("ScrollingFrame", {
	Size = UDim2.new(1, 0, 1, 0),
	BackgroundTransparency = 1,
	BorderSizePixel = 0,
	ScrollBarThickness = 4,
	ScrollBarImageColor3 = C.line,
	CanvasSize = UDim2.new(0, 0, 0, 0),
	AutomaticCanvasSize = Enum.AutomaticSize.Y,
}, root)

local list = make("Frame", {
	Size = UDim2.new(1, 0, 0, 0),
	AutomaticSize = Enum.AutomaticSize.Y,
	BackgroundTransparency = 1,
}, scroll)
make("UIListLayout", {
	Padding = UDim.new(0, 8),
	SortOrder = Enum.SortOrder.LayoutOrder,
}, list)
padding(list, 12)

local function label(text, size, color, bold, order, parent)
	local lbl = make("TextLabel", {
		Size = UDim2.new(1, 0, 0, 0),
		AutomaticSize = Enum.AutomaticSize.Y,
		BackgroundTransparency = 1,
		Font = bold and Enum.Font.GothamBold or Enum.Font.Gotham,
		Text = text,
		TextColor3 = color or C.text,
		TextSize = size or 13,
		TextWrapped = true,
		TextXAlignment = Enum.TextXAlignment.Left,
		LayoutOrder = order or 0,
	}, parent or list)
	return lbl
end

-- header -------------------------------------------------------------------
local header = make("Frame", {
	Size = UDim2.new(1, 0, 0, 46),
	BackgroundColor3 = C.panel,
	BorderSizePixel = 0,
	LayoutOrder = 0,
}, list)
corner(header, 10)
padding(header, 10)
make("TextLabel", {
	Size = UDim2.new(1, 0, 0, 18),
	BackgroundTransparency = 1,
	Font = Enum.Font.GothamBold,
	Text = "SUBANIMATIONS",
	TextColor3 = C.text,
	TextSize = 15,
	TextXAlignment = Enum.TextXAlignment.Left,
}, header)
local whoLabel = make("TextLabel", {
	Position = UDim2.new(0, 0, 0, 19),
	Size = UDim2.new(1, 0, 0, 14),
	BackgroundTransparency = 1,
	Font = Enum.Font.Gotham,
	Text = "Not linked",
	TextColor3 = C.muted,
	TextSize = 11,
	TextXAlignment = Enum.TextXAlignment.Left,
}, header)

-- link row -----------------------------------------------------------------
local linkRow = make("Frame", {
	Size = UDim2.new(1, 0, 0, 32),
	BackgroundTransparency = 1,
	LayoutOrder = 1,
}, list)
make("UIListLayout", {
	FillDirection = Enum.FillDirection.Horizontal,
	Padding = UDim.new(0, 6),
	SortOrder = Enum.SortOrder.LayoutOrder,
	VerticalAlignment = Enum.VerticalAlignment.Center,
}, linkRow)

local linkBox = make("TextBox", {
	Size = UDim2.new(1, -96, 1, 0),
	BackgroundColor3 = C.panel,
	BorderSizePixel = 0,
	Font = Enum.Font.Gotham,
	PlaceholderText = "Link code from the site",
	PlaceholderColor3 = C.muted,
	Text = "",
	TextColor3 = C.text,
	TextSize = 12,
	ClearTextOnFocus = false,
	LayoutOrder = 0,
}, linkRow)
corner(linkBox, 8)
padding(linkBox, 6)

local linkBtn = make("TextButton", {
	Size = UDim2.new(0, 88, 1, 0),
	BackgroundColor3 = C.fire,
	BorderSizePixel = 0,
	Font = Enum.Font.GothamBold,
	Text = "Link",
	TextColor3 = Color3.new(1, 1, 1),
	TextSize = 12,
	AutoButtonColor = true,
	LayoutOrder = 1,
}, linkRow)
corner(linkBtn, 8)

-- prompt -------------------------------------------------------------------
label("What are we filming?", 12, C.muted, true, 2)

local promptBox = make("TextBox", {
	Size = UDim2.new(1, 0, 0, 74),
	BackgroundColor3 = C.panel,
	BorderSizePixel = 0,
	Font = Enum.Font.Gotham,
	PlaceholderText = "One line is enough. Example: a town where every wish costs a memory",
	PlaceholderColor3 = C.muted,
	Text = "",
	TextColor3 = C.text,
	TextSize = 12,
	TextWrapped = true,
	TextXAlignment = Enum.TextXAlignment.Left,
	TextYAlignment = Enum.TextYAlignment.Top,
	MultiLine = true,
	ClearTextOnFocus = false,
	LayoutOrder = 3,
}, list)
corner(promptBox, 8)
padding(promptBox, 8)

-- style --------------------------------------------------------------------
local styles = {
	{ id = "", name = "Auto" },
	{ id = "mystery", name = "Mystery" },
	{ id = "horror", name = "Horror" },
	{ id = "heartfelt", name = "Heartfelt" },
	{ id = "comedy", name = "Comedy" },
	{ id = "epic", name = "Epic" },
}
local styleIndex = 1

local styleBtn = make("TextButton", {
	Size = UDim2.new(1, 0, 0, 30),
	BackgroundColor3 = C.panel2,
	BorderSizePixel = 0,
	Font = Enum.Font.Gotham,
	Text = "Style: Auto",
	TextColor3 = C.text,
	TextSize = 11,
	TextXAlignment = Enum.TextXAlignment.Left,
	AutoButtonColor = true,
	LayoutOrder = 4,
}, list)
corner(styleBtn, 8)
padding(styleBtn, 8)

local castBox = make("TextBox", {
	Size = UDim2.new(1, 0, 0, 30),
	BackgroundColor3 = C.panel,
	BorderSizePixel = 0,
	Font = Enum.Font.Gotham,
	PlaceholderText = "Cast (optional): Emma, Noah",
	PlaceholderColor3 = C.muted,
	Text = "",
	TextColor3 = C.text,
	TextSize = 11,
	ClearTextOnFocus = false,
	LayoutOrder = 5,
}, list)
corner(castBox, 8)
padding(castBox, 8)

-- voice + mode -------------------------------------------------------------
local options = make("Frame", {
	Size = UDim2.new(1, 0, 0, 30),
	BackgroundTransparency = 1,
	LayoutOrder = 6,
}, list)
make("UIListLayout", {
	FillDirection = Enum.FillDirection.Horizontal,
	Padding = UDim.new(0, 6),
	SortOrder = Enum.SortOrder.LayoutOrder,
	VerticalAlignment = Enum.VerticalAlignment.Center,
}, options)

local voiceBtn = make("TextButton", {
	Size = UDim2.new(1, -92, 1, 0),
	BackgroundColor3 = C.panel2,
	BorderSizePixel = 0,
	Font = Enum.Font.Gotham,
	Text = "Voice: loading…",
	TextColor3 = C.text,
	TextSize = 11,
	TextXAlignment = Enum.TextXAlignment.Left,
	AutoButtonColor = true,
	LayoutOrder = 0,
}, options)
corner(voiceBtn, 8)
padding(voiceBtn, 8)

local modeBtn = make("TextButton", {
	Size = UDim2.new(0, 86, 1, 0),
	BackgroundColor3 = C.panel2,
	BorderSizePixel = 0,
	Font = Enum.Font.GothamBold,
	Text = "AI writes",
	TextColor3 = C.text,
	TextSize = 11,
	AutoButtonColor = true,
	LayoutOrder = 1,
}, options)
corner(modeBtn, 8)

-- actions ------------------------------------------------------------------
local actions = make("Frame", {
	Size = UDim2.new(1, 0, 0, 34),
	BackgroundTransparency = 1,
	LayoutOrder = 7,
}, list)
make("UIListLayout", {
	FillDirection = Enum.FillDirection.Horizontal,
	Padding = UDim.new(0, 6),
	SortOrder = Enum.SortOrder.LayoutOrder,
	VerticalAlignment = Enum.VerticalAlignment.Center,
}, actions)

local writeBtn = make("TextButton", {
	Size = UDim2.new(0.5, -3, 1, 0),
	BackgroundColor3 = C.panel2,
	BorderSizePixel = 0,
	Font = Enum.Font.GothamBold,
	Text = "Write story",
	TextColor3 = C.text,
	TextSize = 12,
	AutoButtonColor = true,
	LayoutOrder = 0,
}, actions)
corner(writeBtn, 8)

local filmBtn = make("TextButton", {
	Size = UDim2.new(0.5, -3, 1, 0),
	BackgroundColor3 = C.fire,
	BorderSizePixel = 0,
	Font = Enum.Font.GothamBold,
	Text = "Film it",
	TextColor3 = Color3.new(1, 1, 1),
	TextSize = 12,
	AutoButtonColor = true,
	LayoutOrder = 1,
}, actions)
corner(filmBtn, 8)

-- studio 3D controls -------------------------------------------------------
label("Studio · 3D animation studio", 12, C.muted, true, 8)

local studioRow = make("Frame", {
	Size = UDim2.new(1, 0, 0, 32),
	BackgroundTransparency = 1,
	LayoutOrder = 9,
}, list)
make("UIListLayout", {
	FillDirection = Enum.FillDirection.Horizontal,
	Padding = UDim.new(0, 5),
	SortOrder = Enum.SortOrder.LayoutOrder,
	VerticalAlignment = Enum.VerticalAlignment.Center,
}, studioRow)

local buildBtn = make("TextButton", {
	Size = UDim2.new(0.32, -3, 1, 0),
	BackgroundColor3 = C.panel2,
	BorderSizePixel = 0,
	Font = Enum.Font.GothamBold,
	Text = "Build set",
	TextColor3 = C.text,
	TextSize = 11,
	AutoButtonColor = true,
	LayoutOrder = 0,
}, studioRow)
corner(buildBtn, 8)

local recordBtn = make("TextButton", {
	Size = UDim2.new(0.43, -3, 1, 0),
	BackgroundColor3 = C.fire2,
	BorderSizePixel = 0,
	Font = Enum.Font.GothamBold,
	Text = "Record 3D",
	TextColor3 = Color3.new(1, 1, 1),
	TextSize = 11,
	AutoButtonColor = true,
	LayoutOrder = 1,
}, studioRow)
corner(recordBtn, 8)

local stopBtn = make("TextButton", {
	Size = UDim2.new(0.25, -4, 1, 0),
	BackgroundColor3 = C.panel,
	BorderSizePixel = 0,
	Font = Enum.Font.Gotham,
	Text = "Stop",
	TextColor3 = C.muted,
	TextSize = 11,
	AutoButtonColor = true,
	LayoutOrder = 2,
}, studioRow)
corner(stopBtn, 8)

local studioHint = label(
	"Build set turns your story into a 3D scene (set, rigged cast, camera angles, subtitles). Record 3D films it live in Studio.",
	10, C.muted, false, 10)
studioHint.TextWrapped = true

-- status -------------------------------------------------------------------
local statusCard = make("Frame", {
	Size = UDim2.new(1, 0, 0, 70),
	BackgroundColor3 = C.panel,
	BorderSizePixel = 0,
	LayoutOrder = 11,
	Visible = false,
}, list)
corner(statusCard, 8)
padding(statusCard, 8)

local statusLabel = make("TextLabel", {
	Size = UDim2.new(1, 0, 0, 15),
	BackgroundTransparency = 1,
	Font = Enum.Font.GothamBold,
	Text = "Ready",
	TextColor3 = C.text,
	TextSize = 11,
	TextXAlignment = Enum.TextXAlignment.Left,
	TextTruncate = Enum.TextTruncate.AtEnd,
}, statusCard)

local noteLabel = make("TextLabel", {
	Position = UDim2.new(0, 0, 0, 16),
	Size = UDim2.new(1, 0, 0, 14),
	BackgroundTransparency = 1,
	Font = Enum.Font.Gotham,
	Text = "",
	TextColor3 = C.muted,
	TextSize = 10,
	TextXAlignment = Enum.TextXAlignment.Left,
	TextTruncate = Enum.TextTruncate.AtEnd,
	TextTransparency = 1,
}, statusCard)

local barBg = make("Frame", {
	Position = UDim2.new(0, 0, 0, 38),
	Size = UDim2.new(1, 0, 0, 6),
	BackgroundColor3 = C.panel2,
	BorderSizePixel = 0,
}, statusCard)
corner(barBg, 3)
local bar = make("Frame", {
	Size = UDim2.new(0, 0, 1, 0),
	BackgroundColor3 = C.fire,
	BorderSizePixel = 0,
}, barBg)
corner(bar, 3)
local stagePct = make("TextLabel", {
	Position = UDim2.new(1, -42, 0, 0),
	Size = UDim2.new(0, 42, 0, 15),
	BackgroundTransparency = 1,
	Font = Enum.Font.Gotham,
	Text = "",
	TextColor3 = C.muted,
	TextSize = 10,
	TextXAlignment = Enum.TextXAlignment.Right,
}, statusCard)

-- story preview ------------------------------------------------------------
local storyBox = make("TextBox", {
	Size = UDim2.new(1, 0, 0, 132),
	BackgroundColor3 = C.panel,
	BorderSizePixel = 0,
	Font = Enum.Font.Gotham,
	Text = "",
	TextColor3 = C.text,
	TextSize = 11,
	TextWrapped = true,
	TextXAlignment = Enum.TextXAlignment.Left,
	TextYAlignment = Enum.TextYAlignment.Top,
	MultiLine = true,
	TextEditable = false,
	ClearTextOnFocus = false,
	LayoutOrder = 12,
	Visible = false,
}, list)
corner(storyBox, 8)
padding(storyBox, 8)

-- result -------------------------------------------------------------------
local resultCard = make("Frame", {
	Size = UDim2.new(1, 0, 0, 78),
	BackgroundColor3 = C.panel,
	BorderSizePixel = 0,
	LayoutOrder = 13,
	Visible = false,
}, list)
corner(resultCard, 10)
padding(resultCard, 10)

local resultTitle = make("TextLabel", {
	Size = UDim2.new(1, 0, 0, 16),
	BackgroundTransparency = 1,
	Font = Enum.Font.GothamBold,
	Text = "Your short is ready",
	TextColor3 = C.good,
	TextSize = 12,
	TextXAlignment = Enum.TextXAlignment.Left,
}, resultCard)

local codeLabel = make("TextLabel", {
	Position = UDim2.new(0, 0, 0, 18),
	Size = UDim2.new(1, 0, 0, 16),
	BackgroundTransparency = 1,
	Font = Enum.Font.GothamBold,
	Text = "",
	TextColor3 = C.text,
	TextSize = 14,
	TextXAlignment = Enum.TextXAlignment.Left,
}, resultCard)

local openBtn = make("TextButton", {
	Position = UDim2.new(0, 0, 0, 40),
	Size = UDim2.new(1, 0, 0, 26),
	BackgroundColor3 = C.fire2,
	BorderSizePixel = 0,
	Font = Enum.Font.GothamBold,
	Text = "Open and download",
	TextColor3 = Color3.new(1, 1, 1),
	TextSize = 11,
	AutoButtonColor = true,
}, resultCard)
corner(openBtn, 7)

-- footer -------------------------------------------------------------------
local footer = make("Frame", {
	Size = UDim2.new(1, 0, 0, 28),
	BackgroundTransparency = 1,
	LayoutOrder = 14,
}, list)
make("UIListLayout", {
	FillDirection = Enum.FillDirection.Horizontal,
	Padding = UDim.new(0, 6),
	SortOrder = Enum.SortOrder.LayoutOrder,
	VerticalAlignment = Enum.VerticalAlignment.Center,
}, footer)

local creditsBtn = make("TextButton", {
	Size = UDim2.new(0.62, -3, 1, 0),
	BackgroundColor3 = C.panel,
	BorderSizePixel = 0,
	Font = Enum.Font.Gotham,
	Text = "Free beta · unlimited",
	TextColor3 = C.good,
	TextSize = 11,
	AutoButtonColor = true,
	LayoutOrder = 0,
}, footer)
corner(creditsBtn, 7)

local baseBtn = make("TextButton", {
	Size = UDim2.new(0.38, -3, 1, 0),
	BackgroundColor3 = C.panel,
	BorderSizePixel = 0,
	Font = Enum.Font.Gotham,
	Text = "Website",
	TextColor3 = C.muted,
	TextSize = 11,
	AutoButtonColor = true,
	LayoutOrder = 1,
}, footer)
corner(baseBtn, 7)

-- status helpers -----------------------------------------------------------
local noteToken = 0

-- A short detail line under the stage name that softly fades away, the same
-- idea as the step text on the website.
local function fadeNote(text, hold)
	noteToken = noteToken + 1
	local mine = noteToken
	noteLabel.Text = text or ""
	if not text or text == "" then
		noteLabel.TextTransparency = 1
		return
	end
	noteLabel.TextTransparency = 0
	task.spawn(function()
		task.wait(hold or 1.9)
		for i = 1, 16 do
			if noteToken ~= mine then
				return
			end
			noteLabel.TextTransparency = i / 16
			task.wait(0.05)
		end
		if noteToken == mine then
			noteLabel.Text = ""
		end
	end)
end

local function setStatus(text, isError)
	statusCard.Visible = true
	statusLabel.Text = text
	statusLabel.TextColor3 = isError and C.bad or C.text
end

local function setProgress(pct, text, note, isError)
	statusCard.Visible = true
	local p = math.clamp(pct or 0, 0, 1)
	bar.Size = UDim2.new(p, 0, 1, 0)
	stagePct.Text = p > 0.005 and string.format("%d%%", math.floor(p * 100 + 0.5)) or ""
	if text then
		statusLabel.Text = text
		statusLabel.TextColor3 = isError and C.bad or C.text
	end
	if note ~= nil then
		fadeNote(note)
	end
end

-- One-line explanation shown (and faded) under the stage name while the
-- server renders, so the progress text keeps moving through real steps.
local function stageNote(stage)
	local s = string.lower(tostring(stage or ""))
	if string.find(s, "camera", 1, true) or string.find(s, "angle", 1, true) then
		return "Blocking the shots and picking the camera angles"
	elseif string.find(s, "narration", 1, true) or string.find(s, "retry", 1, true) then
		return "Giving every speaker their own voice — one line at a time"
	elseif string.find(s, "audio", 1, true) or string.find(s, "music", 1, true) or string.find(s, "mix", 1, true) or string.find(s, "soundtrack", 1, true) then
		return "Composing the score and ducking it under the voiceover"
	elseif string.find(s, "scene", 1, true) or string.find(s, "building", 1, true) then
		return "Building the set, the cast and the subtitles"
	elseif string.find(s, "film", 1, true) or string.find(s, "studio", 1, true) or string.find(s, "shot", 1, true) then
		return "Filming shot by shot at 1080 × 1920"
	elseif string.find(s, "subtitle", 1, true) or string.find(s, "caption", 1, true) then
		return "Adding subtitles, word by word"
	elseif string.find(s, "final", 1, true) or string.find(s, "encoding", 1, true) or string.find(s, "picture", 1, true) or string.find(s, "cut", 1, true) then
		return "Rendering the final cut and packaging your files"
	elseif string.find(s, "queued", 1, true) or string.find(s, "start", 1, true) then
		return "Warming up the render engine"
	end
	return "Working on the next step"
end

-- api ----------------------------------------------------------------------
local function requestAt(target, path, method, body)
	local opts = {
		Url = target .. path,
		Method = method or "GET",
		Headers = { ["Content-Type"] = "application/json" },
	}
	if token ~= "" then
		opts.Headers["X-SUBANIMATIONS-Token"] = token
	end
	if body then
		opts.Body = HttpService:JSONEncode(body)
	end
	local ok, res = pcall(function()
		return HttpService:RequestAsync(opts)
	end)
	if not ok then
		return nil, "Could not reach SUBANIMATIONS. In Studio open Game Settings → Security and turn on Allow HTTP Requests. (" .. tostring(res) .. ")", false
	end
	local data = {}
	pcall(function()
		data = HttpService:JSONDecode(res.Body)
	end)
	if res.Success then
		return data, nil, true
	end
	if res.StatusCode == 404 and (res.Body == nil or res.Body == "") then
		-- A static-only site answers /api/* with an empty 404. Try the other
		-- default address (public site vs. local server) before giving up.
		return nil, "The SUBANIMATIONS API is not connected at " .. target, false
	end
	local msg = type(data) == "table" and data.error or ("HTTP " .. tostring(res.StatusCode))
	return nil, msg, true
end

local function api(path, method, body)
	local targets = { base }
	if not baseOverride then
		if base ~= BASE_DEFAULT then
			targets[#targets + 1] = BASE_DEFAULT
		elseif base ~= LOCAL_FALLBACK then
			targets[#targets + 1] = LOCAL_FALLBACK
		end
	end
	local lastErr = nil
	for _, target in ipairs(targets) do
		local data, err, definitive = requestAt(target, path, method, body)
		if definitive then
			base = target
			if data == nil then
				return nil, err
			end
			return data
		end
		lastErr = err
	end
	return nil, lastErr or "Could not reach SUBANIMATIONS."
end

-- voices, account, linking -------------------------------------------------
local function currentVoice()
	return voices[voiceIndex] or { id = "adam-deeper", name = "Adam · Deeper" }
end

local function currentStyle()
	return styles[styleIndex] or styles[1]
end

local function refreshStyle()
	styleBtn.Text = "Style: " .. currentStyle().name
end

local function refreshVoice()
	local v = currentVoice()
	voiceBtn.Text = "Voice: " .. v.name
end

local function loadVoices()
	local res = api("/api/voices")
	if res and res.voices then
		voices = res.voices
		for i, v in ipairs(voices) do
			if v.id == (plugin:GetSetting("subanimations_voice") or plugin:GetSetting("roshot_voice") or "adam-deeper") then
				voiceIndex = i
			end
		end
		refreshVoice()
	end
end

local function refreshMe()
	if token == "" then
		whoLabel.Text = "Not linked · link once to film"
		return
	end
	local res, err = api("/api/plugin/me")
	if not res then
		if err and string.find(err, "Not linked") then
			token = ""
			plugin:SetSetting("subanimations_token", "")
			whoLabel.Text = "Not linked"
		else
			whoLabel.Text = err or "Offline"
		end
		return
	end
	local u = res.user
	freeMode = res.freeMode ~= false
	if freeMode then
		whoLabel.Text = string.format("%s · Free beta · unlimited", u.name)
	else
		whoLabel.Text = string.format("%s · %d credits · %s plan", u.name, u.credits, u.plan)
	end
	if res.videos and #res.videos > 0 then
		lastCode = res.videos[1].code
	end
end

local function showResult(code, duration)
	codeLabel.Text = string.format("Code %s · %.0fs", code, duration or 0)
	resultCard.Visible = true
	resultTitle.Text = "Your short is ready"
end

-----------------------------------------------------------------------------
-- PLACEHOLDER_STUDIO_ENGINE
-----------------------------------------------------------------------------

-- ===========================================================================
-- Studio 3D animation studio
-- ===========================================================================
-- Builds a real Roblox scene from the story: one 3D set per location, rigged
-- R6-style characters for every cast member (Motor6D joints, Humanoid, face
-- with blinking eyes and a moving mouth), procedural props, per-shot camera
-- angles, on-screen captions, mood lighting, then records the viewport with
-- StudioCaptureService and uploads the frames to SUBANIMATIONS.

local TAU = math.pi * 2

local function clamp01(v)
	if v < 0 then
		return 0
	elseif v > 1 then
		return 1
	end
	return v
end

local function lerp(a, b, t)
	return a + (b - a) * t
end

local function smooth(t)
	t = clamp01(t)
	return t * t * (3 - 2 * t)
end

local function hexColor(hex, fallback)
	local h = tostring(hex or ""):gsub("#", "")
	if #h == 3 then
		h = h:sub(1, 1) .. h:sub(1, 1) .. h:sub(2, 2) .. h:sub(2, 2) .. h:sub(3, 3) .. h:sub(3, 3)
	end
	if #h ~= 6 then
		return fallback or Color3.fromRGB(200, 200, 200)
	end
	local ok, c = pcall(function()
		return Color3.fromRGB(tonumber(h:sub(1, 2), 16), tonumber(h:sub(3, 4), 16), tonumber(h:sub(5, 6), 16))
	end)
	if ok and c then
		return c
	end
	return fallback or Color3.fromRGB(200, 200, 200)
end

local function mixColor(a, b, t)
	return Color3.new(a.R + (b.R - a.R) * t, a.G + (b.G - a.G) * t, a.B + (b.B - a.B) * t)
end

-- A plain anchored, non-colliding part. Everything the studio builds uses
-- this so the scene never interferes with the rest of the place.
local function block(parent, size, cf, color, material, shape, extra)
	local p = Instance.new("Part")
	p.Anchored = true
	p.CanCollide = false
	p.CanQuery = false
	p.CanTouch = false
	p.TopSurface = Enum.SurfaceType.Smooth
	p.BottomSurface = Enum.SurfaceType.Smooth
	p.Size = size
	p.CFrame = cf
	p.Color = color or Color3.fromRGB(200, 200, 200)
	p.Material = material or Enum.Material.SmoothPlastic
	if shape then
		p.Shape = shape
	end
	if extra then
		for k, v in pairs(extra) do
			p[k] = v
		end
	end
	p.Parent = parent
	return p
end

local COL = {
	asphalt = Color3.fromRGB(46, 48, 56),
	concrete = Color3.fromRGB(124, 126, 132),
	concreteDark = Color3.fromRGB(74, 76, 86),
	wood = Color3.fromRGB(122, 84, 52),
	woodDark = Color3.fromRGB(74, 50, 32),
	woodLight = Color3.fromRGB(170, 122, 78),
	brick = Color3.fromRGB(110, 62, 54),
	plaster = Color3.fromRGB(196, 188, 172),
	grass = Color3.fromRGB(64, 122, 72),
	grassDark = Color3.fromRGB(42, 84, 54),
	sand = Color3.fromRGB(214, 190, 138),
	stone = Color3.fromRGB(118, 118, 124),
	stoneDark = Color3.fromRGB(78, 78, 86),
	tile = Color3.fromRGB(206, 214, 214),
	metal = Color3.fromRGB(128, 132, 142),
	metalDark = Color3.fromRGB(72, 76, 86),
	black = Color3.fromRGB(18, 18, 22),
	white = Color3.fromRGB(238, 236, 230),
	leaf = Color3.fromRGB(46, 104, 62),
	leaf2 = Color3.fromRGB(60, 126, 74),
	bark = Color3.fromRGB(92, 64, 44),
	water = Color3.fromRGB(48, 118, 160),
	red = Color3.fromRGB(178, 58, 52),
	blue = Color3.fromRGB(52, 92, 168),
	yellow = Color3.fromRGB(238, 196, 74),
	gold = Color3.fromRGB(236, 190, 72),
	neon = Color3.fromRGB(90, 220, 255),
	cream = Color3.fromRGB(240, 232, 212),
	creamDark = Color3.fromRGB(222, 208, 180),
}

-- moods ---------------------------------------------------------------------
local MOODS = {
	horror = {
		clock = 0.5, brightness = 0.9, exposure = -0.25,
		ambient = Color3.fromRGB(28, 24, 40), outdoor = Color3.fromRGB(36, 30, 56),
		fog = Color3.fromRGB(12, 10, 22), fogStart = 6, fogEnd = 68,
		accent = Color3.fromRGB(255, 72, 64), energy = 0.55,
	},
	mystery = {
		clock = 19.2, brightness = 1.2, exposure = -0.1,
		ambient = Color3.fromRGB(40, 50, 74), outdoor = Color3.fromRGB(58, 72, 104),
		fog = Color3.fromRGB(38, 52, 84), fogStart = 10, fogEnd = 90,
		accent = Color3.fromRGB(86, 200, 255), energy = 0.9,
	},
	heartfelt = {
		clock = 17.4, brightness = 2.0, exposure = 0.05,
		ambient = Color3.fromRGB(96, 72, 58), outdoor = Color3.fromRGB(120, 90, 70),
		fog = Color3.fromRGB(240, 172, 122), fogStart = 14, fogEnd = 120,
		accent = Color3.fromRGB(255, 172, 94), energy = 0.8,
	},
	comedy = {
		clock = 13.5, brightness = 2.6, exposure = 0.1,
		ambient = Color3.fromRGB(120, 120, 140), outdoor = Color3.fromRGB(140, 146, 166),
		fog = Color3.fromRGB(176, 214, 246), fogStart = 24, fogEnd = 170,
		accent = Color3.fromRGB(255, 208, 64), energy = 1.35,
	},
	epic = {
		clock = 18.2, brightness = 1.6, exposure = 0.0,
		ambient = Color3.fromRGB(62, 42, 70), outdoor = Color3.fromRGB(86, 60, 96),
		fog = Color3.fromRGB(130, 76, 118), fogStart = 14, fogEnd = 120,
		accent = Color3.fromRGB(255, 150, 44), energy = 1.25,
	},
}

local function moodDef(key)
	return MOODS[key] or MOODS.mystery
end

local LIGHT_PROPS = {
	"ClockTime", "Brightness", "Ambient", "OutdoorAmbient", "FogColor", "FogStart", "FogEnd",
	"GlobalShadows", "EnvironmentDiffuseScale", "EnvironmentSpecularScale",
	"ExposureCompensation", "ShadowSoftness",
}

local function restoreLighting()
	if not savedLighting then
		return
	end
	for k, v in pairs(savedLighting) do
		pcall(function()
			Lighting[k] = v
		end)
	end
	savedLighting = nil
end

local function applyMoodLighting(moodKey)
	local md = moodDef(moodKey)
	if not savedLighting then
		savedLighting = {}
		for _, k in ipairs(LIGHT_PROPS) do
			local ok, v = pcall(function()
				return Lighting[k]
			end)
			if ok then
				savedLighting[k] = v
			end
		end
	end
	pcall(function()
		Lighting.ClockTime = md.clock
		Lighting.Brightness = md.brightness
		Lighting.Ambient = md.ambient
		Lighting.OutdoorAmbient = md.outdoor
		Lighting.FogColor = md.fog
		Lighting.FogStart = md.fogStart
		Lighting.FogEnd = md.fogEnd
		Lighting.GlobalShadows = true
		Lighting.EnvironmentDiffuseScale = 0.35
		Lighting.EnvironmentSpecularScale = 0.45
		Lighting.ExposureCompensation = md.exposure
		Lighting.ShadowSoftness = 0.35
	end)
end

-- set-building helpers --------------------------------------------------------
-- ctx = { m = zone Model, o = zone origin Vector3, accent = mood accent, mood = key }
local function S(ctx, sx, sy, sz, x, y, z, color, material, rot, maybeRot)
	rot = rot or maybeRot
	local cf = CFrame.new(ctx.o.X + (x or 0), ctx.o.Y + (y or 0), ctx.o.Z + (z or 0))
	if rot then
		cf = cf * rot
	end
	return block(ctx.m, Vector3.new(sx, sy, sz), cf, color, material)
end

-- Vertical cylinder: diameter across, height up.
local function Scyl(ctx, diameter, height, x, y, z, color, material)
	local cf = CFrame.new(ctx.o.X + (x or 0), ctx.o.Y + (y or 0), ctx.o.Z + (z or 0)) * CFrame.Angles(0, 0, math.pi / 2)
	return block(ctx.m, Vector3.new(height, diameter, diameter), cf, color, material, Enum.PartType.Cylinder)
end

local function Sball(ctx, d, x, y, z, color, material)
	local cf = CFrame.new(ctx.o.X + (x or 0), ctx.o.Y + (y or 0), ctx.o.Z + (z or 0))
	return block(ctx.m, Vector3.new(d, d, d), cf, color, material, Enum.PartType.Ball)
end

-- A small glowing bulb with a PointLight. Returns the light.
local function Slight(ctx, x, y, z, color, brightness, range)
	local bulb = S(ctx, 0.3, 0.3, 0.3, x, y, z, color, Enum.Material.Neon)
	return make("PointLight", { Color = color, Brightness = brightness or 1.5, Range = range or 22, Shadows = false }, bulb)
end

local function Swindows(ctx, x, y, z, cols, rows, w, h, gapX, gapY, color)
	for r = 0, rows - 1 do
		for c = 0, cols - 1 do
			S(ctx, w, h, 0.12,
				x + (c - (cols - 1) / 2) * (w + gapX),
				y + (r - (rows - 1) / 2) * (h + gapY),
				z, color or Color3.fromRGB(255, 214, 130), Enum.Material.Neon)
		end
	end
end

-- Floor, back wall and side walls shared by interior sets.
local function room(ctx, floorColor, floorMat, wallColor, wallMat, opts)
	opts = opts or {}
	local h = opts.h or 16
	local d = opts.d or -11
	S(ctx, 70, 1, 46, 0, -0.5, 0, floorColor, floorMat)
	S(ctx, 70, h + 14, 1, 0, (h + 14) / 2 - 0.5, d, wallColor, wallMat)
	if opts.sides ~= false then
		S(ctx, 1, h + 14, 46, -20, (h + 14) / 2 - 0.5, 0, opts.sideColor or wallColor, wallMat)
		S(ctx, 1, h + 14, 46, 20, (h + 14) / 2 - 0.5, 0, opts.sideColor or wallColor, wallMat)
	end
	if opts.ceiling then
		S(ctx, 40, 1, 46, 0, h, 0, opts.ceilColor or wallColor, wallMat)
	end
end

-- characters ------------------------------------------------------------------
local ROLE_SCALE = {
	kid = 0.82, boy = 0.82, girl = 0.8, teen = 0.93, woman = 1.0, man = 1.0,
	["old-man"] = 0.97, ["old-woman"] = 0.93, creature = 1.1, robot = 1.02, cat = 0.56, dog = 0.62,
}
local ROLE_ENERGY = {
	kid = 1.15, boy = 1.15, girl = 1.2, teen = 1.0, woman = 0.95, man = 0.9,
	["old-man"] = 0.75, ["old-woman"] = 0.75, creature = 0.8, robot = 0.7, cat = 1.3, dog = 1.3,
}
local SKIN_FALLBACK = {
	Color3.fromRGB(242, 198, 160), Color3.fromRGB(224, 172, 126), Color3.fromRGB(198, 139, 89),
	Color3.fromRGB(169, 113, 75), Color3.fromRGB(122, 74, 43),
}
local SHIRT_FALLBACK = {
	Color3.fromRGB(62, 107, 181), Color3.fromRGB(181, 73, 62), Color3.fromRGB(78, 154, 107),
	Color3.fromRGB(138, 91, 181), Color3.fromRGB(201, 123, 46), Color3.fromRGB(60, 143, 168),
}
local HAIR_COLORS = {
	Color3.fromRGB(43, 27, 18), Color3.fromRGB(90, 58, 30), Color3.fromRGB(199, 154, 75),
	Color3.fromRGB(23, 23, 31), Color3.fromRGB(122, 46, 46), Color3.fromRGB(217, 211, 199),
}

-- Joint offsets are built from the base positions so the limb rotates around
-- its shoulder / hip / neck no matter the character's scale:
--   Part1.CFrame = Part0.CFrame * C0 * Transform * C1:Inverse()
local function makeJoint(parent, name, part0, part1, p0, p1, j)
	return make("Motor6D", {
		Name = name,
		Part0 = part0,
		Part1 = part1,
		C0 = CFrame.new(j - p0),
		C1 = CFrame.new(j - p1),
	}, parent)
end

local function buildRig(member, index, parent)
	local role = string.lower(tostring(member.role or "kid"))
	local name = tostring(member.name or ("Star " .. index))
	local s = ROLE_SCALE[role] or 0.9
	local skin = hexColor(member.skin, SKIN_FALLBACK[(index - 1) % #SKIN_FALLBACK + 1])
	local shirt = hexColor(member.shirt, SHIRT_FALLBACK[(index - 1) % #SHIRT_FALLBACK + 1])
	local hairColor = hexColor(member.hair, HAIR_COLORS[(index * 2 + 1) % #HAIR_COLORS + 1])
	local accent = hexColor(member.accent, C.fire)
	local isCreature = role == "creature" or role == "dog"
	local isRobot = role == "robot"
	local isCat = role == "cat"
	local isOld = role == "old-man" or role == "old-woman"
	local hairStyle = string.lower(tostring(member.hairStyle or ""))
	if hairStyle == "" or hairStyle == "none" then
		if isRobot or isCreature or isCat then
			hairStyle = "none"
		elseif isOld then
			hairStyle = "curls"
		elseif role == "girl" or role == "woman" then
			hairStyle = "long"
		elseif role == "teen" then
			hairStyle = (index % 2 == 0) and "cap" or "spiky"
		elseif role == "boy" or role == "kid" then
			hairStyle = (index % 2 == 0) and "spiky" or "bowl"
		else
			hairStyle = "buzz"
		end
	end
	if isOld then
		hairColor = Color3.fromRGB(214, 210, 204)
	end
	if isCreature then
		skin = mixColor(skin, Color3.fromRGB(54, 44, 78), 0.55)
		shirt = mixColor(shirt, Color3.fromRGB(32, 26, 44), 0.55)
		hairColor = Color3.fromRGB(22, 20, 30)
	elseif isRobot then
		skin = Color3.fromRGB(176, 186, 198)
		shirt = mixColor(shirt, Color3.fromRGB(110, 124, 148), 0.6)
		hairColor = Color3.fromRGB(70, 78, 92)
	end
	local bodyMat = isRobot and Enum.Material.Metal or Enum.Material.SmoothPlastic
	local pants = mixColor(shirt, Color3.fromRGB(38, 42, 60), 0.65)
	if isCreature then
		pants = Color3.fromRGB(30, 26, 40)
	elseif isRobot then
		pants = Color3.fromRGB(84, 92, 106)
	end

	local model = make("Model", { Name = "Char_" .. name }, parent)
	local torsoPos = Vector3.new(0, 3 * s, 0)
	local headPos = Vector3.new(0, 4.5 * s, 0)
	local lArmPos = Vector3.new(-1.5 * s, 3 * s, 0)
	local rArmPos = Vector3.new(1.5 * s, 3 * s, 0)
	local lLegPos = Vector3.new(-0.5 * s, 1 * s, 0)
	local rLegPos = Vector3.new(0.5 * s, 1 * s, 0)

	local root = block(model, Vector3.new(2 * s, 2 * s, 1 * s), CFrame.new(torsoPos), skin, bodyMat, nil, { Transparency = 1 })
	root.Name = "HumanoidRootPart"
	local torso = block(model, Vector3.new(2 * s, 2 * s, 1 * s), CFrame.new(torsoPos), shirt, bodyMat)
	torso.Name = "Torso"
	local headSize = Vector3.new(2 * s, 1 * s, 1 * s)
	if isCreature then
		headSize = Vector3.new(2.12 * s, 1.14 * s, 1.1 * s)
	end
	local head = block(model, headSize, CFrame.new(headPos), skin, bodyMat)
	head.Name = "Head"
	local lArm = block(model, Vector3.new(1 * s, 2 * s, 1 * s), CFrame.new(lArmPos), shirt, bodyMat)
	lArm.Name = "Left Arm"
	local rArm = block(model, Vector3.new(1 * s, 2 * s, 1 * s), CFrame.new(rArmPos), shirt, bodyMat)
	rArm.Name = "Right Arm"
	local lLeg = block(model, Vector3.new(1 * s, 2 * s, 1 * s), CFrame.new(lLegPos), pants, bodyMat)
	lLeg.Name = "Left Leg"
	local rLeg = block(model, Vector3.new(1 * s, 2 * s, 1 * s), CFrame.new(rLegPos), pants, bodyMat)
	rLeg.Name = "Right Leg"

	-- Every part stays anchored. Plugins run in Studio edit mode where physics
	-- joints are not simulated, so poseCharacter() moves each body part and
	-- welded accessory to its posed CFrame directly. Motor6D joints + Humanoid
	-- are still created so the model is a proper R6 rig if played or exported.
	local accList = {}
	local joints = {
		root = makeJoint(torso, "RootJoint", root, torso, torsoPos, torsoPos, torsoPos),
		neck = makeJoint(torso, "Neck", torso, head, torsoPos, headPos, Vector3.new(0, 4 * s, 0)),
		lShoulder = makeJoint(torso, "Left Shoulder", torso, lArm, torsoPos, lArmPos, Vector3.new(-1 * s, 3.5 * s, 0)),
		rShoulder = makeJoint(torso, "Right Shoulder", torso, rArm, torsoPos, rArmPos, Vector3.new(1 * s, 3.5 * s, 0)),
		lHip = makeJoint(torso, "Left Hip", torso, lLeg, torsoPos, lLegPos, Vector3.new(-0.5 * s, 2 * s, 0)),
		rHip = makeJoint(torso, "Right Hip", torso, rLeg, torsoPos, rLegPos, Vector3.new(0.5 * s, 2 * s, 0)),
	}

	model.PrimaryPart = root
	make("Humanoid", {
		RigType = Enum.HumanoidRigType.R6,
		DisplayDistanceType = Enum.HumanoidDisplayDistanceType.None,
		EvaluateStateMachine = false,
	}, model)
	make("StringValue", { Name = "Role", Value = role }, model)

	-- Face: a SurfaceGui on the front (−Z) of the head so it follows every
	-- head turn and never needs re-welding.
	local face = make("SurfaceGui", {
		Name = "Face",
		Face = Enum.NormalId.Front,
		SizingMode = Enum.SurfaceGuiSizingMode.PixelsPerStud,
		PixelsPerStud = 72,
		ZOffset = 0.015,
		LightInfluence = 0,
	}, head)
	local eyeColor = Color3.fromRGB(26, 22, 26)
	local mouthColor = Color3.fromRGB(34, 20, 24)
	local eyeY, eyeW, eyeH = 0.30, 0.14, 0.20
	if isRobot then
		eyeColor = Color3.fromRGB(80, 230, 255)
		mouthColor = Color3.fromRGB(80, 230, 255)
		eyeY, eyeW, eyeH = 0.34, 0.18, 0.11
	elseif isCreature then
		eyeColor = Color3.fromRGB(255, 84, 60)
		mouthColor = Color3.fromRGB(255, 120, 80)
		eyeY, eyeW, eyeH = 0.32, 0.2, 0.12
	end
	local function faceFrame(px, py, sw, sh, color)
		local f = make("Frame", {
			Position = UDim2.fromScale(px, py),
			Size = UDim2.fromScale(sw, sh),
			BackgroundColor3 = color,
			BorderSizePixel = 0,
		}, face)
		corner(f, 99)
		return f
	end
	local eyeL = faceFrame(0.25, eyeY, eyeW, eyeH, eyeColor)
	local eyeR = faceFrame(0.61, eyeY, eyeW, eyeH, eyeColor)
	faceFrame(0.21, 0.2, 0.2, 0.035, eyeColor)
	faceFrame(0.59, 0.2, 0.2, 0.035, eyeColor)
	local mouth = faceFrame(0.36, 0.64, 0.28, 0.07, mouthColor)

	-- Hair / hats / extras are ordinary Parts welded to the head or torso.
	local function acc(size, pos, color, material, base, rot)
		local cf = CFrame.new(pos.X, pos.Y, pos.Z)
		if rot then
			cf = cf * rot
		end
		local p = block(model, size, cf, color, material)
		make("WeldConstraint", { Part0 = base or head, Part1 = p }, p)
		accList[#accList + 1] = { p = p, base = base or head, cf = cf }
		return p
	end
	local function accBall(d, pos, color, material, base)
		local cf = CFrame.new(pos.X, pos.Y, pos.Z)
		local p = block(model, Vector3.new(d, d, d), cf, color, material or Enum.Material.SmoothPlastic, Enum.PartType.Ball)
		make("WeldConstraint", { Part0 = base or head, Part1 = p }, p)
		accList[#accList + 1] = { p = p, base = base or head, cf = cf }
		return p
	end

	if hairStyle == "bowl" then
		acc(Vector3.new(2.14 * s, 0.4 * s, 1.14 * s), Vector3.new(0, 5.06 * s, 0.02 * s), hairColor)
		acc(Vector3.new(2.16 * s, 0.24 * s, 0.16 * s), Vector3.new(0, 4.86 * s, -0.52 * s), hairColor)
	elseif hairStyle == "spiky" then
		acc(Vector3.new(2.1 * s, 0.3 * s, 1.1 * s), Vector3.new(0, 5.05 * s, 0), hairColor)
		for i = -2, 2 do
			acc(Vector3.new(0.42 * s, 0.62 * s, 0.5 * s), Vector3.new(i * 0.42 * s, 5.34 * s, -0.05 * s), hairColor, nil, head, CFrame.Angles(0, 0, -i * 0.18))
		end
	elseif hairStyle == "long" then
		acc(Vector3.new(2.14 * s, 0.38 * s, 1.14 * s), Vector3.new(0, 5.06 * s, 0.02 * s), hairColor)
		acc(Vector3.new(2.16 * s, 0.26 * s, 0.16 * s), Vector3.new(0, 4.86 * s, -0.52 * s), hairColor)
		acc(Vector3.new(2.16 * s, 2.5 * s, 0.36 * s), Vector3.new(0, 3.95 * s, 0.62 * s), hairColor)
		acc(Vector3.new(0.3 * s, 2.0 * s, 1.06 * s), Vector3.new(-1.02 * s, 4.05 * s, 0.06 * s), hairColor)
		acc(Vector3.new(0.3 * s, 2.0 * s, 1.06 * s), Vector3.new(1.02 * s, 4.05 * s, 0.06 * s), hairColor)
	elseif hairStyle == "buzz" then
		acc(Vector3.new(2.06 * s, 0.16 * s, 1.06 * s), Vector3.new(0, 5.07 * s, 0.01 * s), hairColor)
	elseif hairStyle == "curls" then
		acc(Vector3.new(2.08 * s, 0.24 * s, 1.08 * s), Vector3.new(0, 5.08 * s, 0), hairColor)
		accBall(0.66 * s, Vector3.new(-0.66 * s, 5.18 * s, -0.28 * s), hairColor)
		accBall(0.66 * s, Vector3.new(0.66 * s, 5.18 * s, -0.28 * s), hairColor)
		accBall(0.7 * s, Vector3.new(0, 5.28 * s, 0.05 * s), hairColor)
		accBall(0.62 * s, Vector3.new(-0.6 * s, 5.14 * s, 0.34 * s), hairColor)
		accBall(0.62 * s, Vector3.new(0.6 * s, 5.14 * s, 0.34 * s), hairColor)
	elseif hairStyle == "cap" then
		acc(Vector3.new(2.12 * s, 0.36 * s, 1.12 * s), Vector3.new(0, 5.08 * s, 0), accent)
		acc(Vector3.new(1.7 * s, 0.12 * s, 0.86 * s), Vector3.new(0, 4.96 * s, -0.86 * s), accent)
		acc(Vector3.new(2.14 * s, 1.3 * s, 0.28 * s), Vector3.new(0, 4.4 * s, 0.56 * s), hairColor)
	elseif hairStyle == "hood" then
		local hoodColor = mixColor(shirt, Color3.fromRGB(20, 20, 28), 0.4)
		acc(Vector3.new(2.36 * s, 0.4 * s, 1.36 * s), Vector3.new(0, 5.1 * s, 0.05 * s), hoodColor)
		acc(Vector3.new(2.36 * s, 1.7 * s, 0.36 * s), Vector3.new(0, 4.3 * s, 0.6 * s), hoodColor)
		acc(Vector3.new(0.36 * s, 1.6 * s, 1.2 * s), Vector3.new(-1.12 * s, 4.3 * s, 0.05 * s), hoodColor)
		acc(Vector3.new(0.36 * s, 1.6 * s, 1.2 * s), Vector3.new(1.12 * s, 4.3 * s, 0.05 * s), hoodColor)
	elseif hairStyle == "beanie" then
		acc(Vector3.new(2.12 * s, 0.52 * s, 1.12 * s), Vector3.new(0, 5.18 * s, 0), accent)
		acc(Vector3.new(2.18 * s, 0.26 * s, 1.18 * s), Vector3.new(0, 4.86 * s, 0), mixColor(accent, Color3.fromRGB(240, 240, 240), 0.5))
		accBall(0.5 * s, Vector3.new(0, 5.6 * s, 0), Color3.fromRGB(240, 236, 228))
	end

	if isOld and role == "old-man" then
		acc(Vector3.new(0.72 * s, 0.15 * s, 0.13 * s), Vector3.new(0, 4.36 * s, -0.53 * s), hairColor)
		acc(Vector3.new(0.86 * s, 0.46 * s, 0.14 * s), Vector3.new(0, 4.17 * s, -0.5 * s), hairColor)
	end
	if isCreature then
		acc(Vector3.new(0.3 * s, 0.8 * s, 0.3 * s), Vector3.new(-0.72 * s, 5.32 * s, 0), Color3.fromRGB(230, 220, 206), Enum.Material.SmoothPlastic, head, CFrame.Angles(0, 0, 0.32))
		acc(Vector3.new(0.3 * s, 0.8 * s, 0.3 * s), Vector3.new(0.72 * s, 5.32 * s, 0), Color3.fromRGB(230, 220, 206), Enum.Material.SmoothPlastic, head, CFrame.Angles(0, 0, -0.32))
	end
	if isRobot then
		acc(Vector3.new(0.08 * s, 0.52 * s, 0.08 * s), Vector3.new(0, 5.3 * s, 0), COL.metal, Enum.Material.Metal)
		accBall(0.24 * s, Vector3.new(0, 5.62 * s, 0), Color3.fromRGB(80, 230, 255), Enum.Material.Neon)
		acc(Vector3.new(0.56 * s, 0.56 * s, 0.08 * s), Vector3.new(0, 3.25 * s, -0.52 * s), Color3.fromRGB(80, 230, 255), Enum.Material.Neon, torso)
		acc(Vector3.new(0.9 * s, 0.22 * s, 1.06 * s), Vector3.new(-1.5 * s, 3.86 * s, 0), COL.metal, Enum.Material.Metal, lArm)
		acc(Vector3.new(0.9 * s, 0.22 * s, 1.06 * s), Vector3.new(1.5 * s, 3.86 * s, 0), COL.metal, Enum.Material.Metal, rArm)
	end
	if isCat then
		acc(Vector3.new(0.5 * s, 0.62 * s, 0.3 * s), Vector3.new(-0.7 * s, 5.26 * s, 0), hairColor, nil, head, CFrame.Angles(0, 0, 0.24))
		acc(Vector3.new(0.5 * s, 0.62 * s, 0.3 * s), Vector3.new(0.7 * s, 5.26 * s, 0), hairColor, nil, head, CFrame.Angles(0, 0, -0.24))
		acc(Vector3.new(0.24 * s, 1.5 * s, 0.24 * s), Vector3.new(0, 2.5 * s, 0.74 * s), hairColor, nil, torso, CFrame.Angles(0.55, 0, 0))
		accBall(0.3 * s, Vector3.new(0, 3.2 * s, -0.56 * s), Color3.fromRGB(230, 120, 130))
	end
	if role == "woman" or role == "girl" or role == "old-woman" then
		accBall(0.42 * s, Vector3.new(1.0 * s, 5.0 * s, 0.35 * s), accent)
	end

	return {
		model = model, name = name, role = role, scale = s, index = index,
		root = root, torso = torso, head = head, lArm = lArm, rArm = rArm, lLeg = lLeg, rLeg = rLeg,
		joints = joints, eyeL = eyeL, eyeR = eyeR, mouth = mouth,
		eyeW = eyeW, eyeH = eyeH, mouthH = 0.07,
		rest = {
			[root] = CFrame.new(torsoPos),
			[torso] = CFrame.new(torsoPos),
			[head] = CFrame.new(headPos),
			[lArm] = CFrame.new(lArmPos),
			[rArm] = CFrame.new(rArmPos),
			[lLeg] = CFrame.new(lLegPos),
			[rLeg] = CFrame.new(rLegPos),
		},
		accs = accList,
		pivots = {
			neck = Vector3.new(0, 4 * s, 0),
			lShoulder = Vector3.new(-1 * s, 3.5 * s, 0),
			rShoulder = Vector3.new(1 * s, 3.5 * s, 0),
		},
		energy = ROLE_ENERGY[role] or 1, accent = accent,
		phase = (index * 1.73) % TAU, hunch = isCreature,
	}
end

-- Procedural acting: idle breathing and sway, blinking eyes, and a talking
-- performance (mouth + hand gestures + head bobs) for the character whose
-- line is playing. Only one speaker talks at a time, just like the audio.
-- Moves the whole rig (all anchored parts + welded hair/hats) to `baseCF`
-- (feet on the ground, facing along the rig's -Z) and applies the acting pose.
-- Because every part is placed explicitly this works in Studio edit mode,
-- where Motor6D physics is not simulated.
local function poseCharacter(ch, baseCF, bodyT, talking, energy)
	local s = ch.scale
	local ph = ch.phase
	local e = (energy or 1) * (ch.energy or 1)
	local breath = math.sin(bodyT * 1.7 + ph)
	local rootT = CFrame.new(0, breath * 0.02 * s, 0)
		* CFrame.Angles(0, math.sin(bodyT * 0.8 + ph) * 0.02, math.sin(bodyT * 1.1 + ph) * 0.012)
	local neckT = CFrame.Angles(math.sin(bodyT * 0.9 + ph) * 0.03, math.sin(bodyT * 0.6 + ph) * 0.07, 0)
	local lArmT = CFrame.Angles(math.sin(bodyT * 1.3 + ph) * 0.04, 0, -0.07 - math.abs(math.sin(bodyT * 1.6 + ph)) * 0.02)
	local rArmT = CFrame.Angles(-math.sin(bodyT * 1.3 + ph) * 0.04, 0, 0.07 + math.abs(math.sin(bodyT * 1.5 + ph)) * 0.02)
	if talking then
		local beat = math.sin(bodyT * 2.7 + ph)
		local flap = math.abs(math.sin(bodyT * 10.5 + ph))
		local talk = math.sin(bodyT * 5.4 + ph)
		neckT = CFrame.Angles(-0.04 + talk * 0.05 * e, math.sin(bodyT * 1.4 + ph) * 0.14, math.sin(bodyT * 2.2 + ph) * 0.04)
		rArmT = CFrame.Angles(0.3 + beat * 0.28 * e, 0, 0.16 + flap * 0.26 * e)
		lArmT = CFrame.Angles(0.12 + math.sin(bodyT * 2.1 + ph + 1) * 0.18 * e, 0, -(0.1 + flap * 0.1 * e))
		rootT = CFrame.new(0, breath * 0.02 * s, 0)
			* CFrame.Angles(0, math.sin(bodyT * 1.9 + ph) * 0.035, math.sin(bodyT * 2.4 + ph) * 0.018)
	end
	if ch.hunch then
		neckT = CFrame.Angles(-0.24, 0, 0) * neckT
		lArmT = CFrame.Angles(0.2, 0, 0) * lArmT
		rArmT = CFrame.Angles(0.2, 0, 0) * rArmT
	end

	local swing = (baseCF or CFrame.new()) * rootT
	local rest = ch.rest
	local newCF = {}
	newCF[ch.root] = swing * rest[ch.root]
	newCF[ch.torso] = swing * rest[ch.torso]
	local np = ch.pivots.neck
	newCF[ch.head] = swing * (CFrame.new(np) * neckT * CFrame.new(-np)) * rest[ch.head]
	local lp = ch.pivots.lShoulder
	newCF[ch.lArm] = swing * (CFrame.new(lp) * lArmT * CFrame.new(-lp)) * rest[ch.lArm]
	local rp = ch.pivots.rShoulder
	newCF[ch.rArm] = swing * (CFrame.new(rp) * rArmT * CFrame.new(-rp)) * rest[ch.rArm]
	newCF[ch.lLeg] = swing * rest[ch.lLeg]
	newCF[ch.rLeg] = swing * rest[ch.rLeg]
	for _, acc in ipairs(ch.accs) do
		local baseNew = newCF[acc.base]
		local baseRest = rest[acc.base]
		if baseNew and baseRest then
			newCF[acc.p] = baseNew * (baseRest:Inverse() * acc.cf)
		end
	end
	for part, cf in pairs(newCF) do
		part.CFrame = cf
	end

	local blinking = ((bodyT + ph * 0.41) % 3.6) < 0.11
	local eyeH = blinking and 0.025 or ch.eyeH
	ch.eyeL.Size = UDim2.fromScale(ch.eyeW, eyeH)
	ch.eyeR.Size = UDim2.fromScale(ch.eyeW, eyeH)
	local mh = ch.mouthH
	if talking then
		mh = 0.05 + math.abs(math.sin(bodyT * 11.5 + ph)) * 0.22 + math.abs(math.sin(bodyT * 3.1 + ph)) * 0.05
	end
	ch.mouth.Size = UDim2.fromScale(0.28, mh)
end

-----------------------------------------------------------------------------
-- PLACEHOLDER_PROPS
-----------------------------------------------------------------------------

-- props ----------------------------------------------------------------------
-- Every prop is built at the origin with its base at y = 0 and its front
-- facing +Z (the camera side). An invisible root at the origin is the primary
-- part, so Model:PivotTo places the base exactly where we ask.

local PC = {
	gold = Color3.fromRGB(236, 190, 72),
	paper = Color3.fromRGB(240, 232, 210),
	cardboard = Color3.fromRGB(178, 136, 88),
	red = Color3.fromRGB(196, 62, 58),
	blue = Color3.fromRGB(64, 112, 190),
	green = Color3.fromRGB(70, 150, 96),
	dark = Color3.fromRGB(34, 34, 42),
	grey = Color3.fromRGB(128, 132, 142),
	cream = Color3.fromRGB(244, 236, 220),
	pink = Color3.fromRGB(232, 150, 168),
	orange = Color3.fromRGB(236, 140, 48),
	glass = Color3.fromRGB(190, 226, 244),
	glow = Color3.fromRGB(120, 226, 255),
	fire = Color3.fromRGB(255, 132, 44),
}

local PROP_BUILDERS_B = {}

local function buildProp(key, parent)
	key = string.lower(tostring(key or ""))
	local model = make("Model", { Name = "Prop_" .. key }, parent)
	local root = block(model, Vector3.new(0.2, 0.2, 0.2), CFrame.new(0, 0, 0), PC.dark)
	root.Transparency = 1
	root.Name = "PropRoot"
	model.PrimaryPart = root
	local K = PC

	local function P(sx, sy, sz, x, y, z, color, material, shape, rx, ry, rz)
		local cf = CFrame.new(x or 0, y or 0, z or 0)
		if rx or ry or rz then
			cf = cf * CFrame.Angles(rx or 0, ry or 0, rz or 0)
		end
		return block(model, Vector3.new(sx, sy, sz), cf, color, material or Enum.Material.SmoothPlastic, shape)
	end
	local function Ball(d, x, y, z, color, material)
		return P(d, d, d, x, y, z, color, material, Enum.PartType.Ball)
	end
	-- Vertical cylinder (diameter d, height h).
	local function CylY(d, h, x, y, z, color, material)
		return P(h, d, d, x, y, z, color, material, Enum.PartType.Cylinder, 0, 0, math.pi / 2)
	end
	-- Cylinder whose flat face points at the camera (axis along Z).
	local function CylZ(d, h, x, y, z, color, material)
		return P(h, d, d, x, y, z, color, material, Enum.PartType.Cylinder, 0, math.pi / 2, 0)
	end

	if key == "key" then
		P(1.0, 0.28, 0.28, -0.55, 1.5, 0, K.gold, Enum.Material.Metal)
		CylZ(1.25, 0.3, 0.25, 1.5, 0, K.gold, Enum.Material.Metal)
		CylZ(0.62, 0.34, 0.25, 1.5, 0, K.dark, Enum.Material.SmoothPlastic)
		P(0.28, 0.62, 0.26, -1.02, 1.18, 0, K.gold, Enum.Material.Metal)
		P(0.24, 0.46, 0.26, -0.68, 1.2, 0, K.gold, Enum.Material.Metal)
		Ball(0.5, 0.25, 1.5, 0, K.glow, Enum.Material.Neon)
	elseif key == "mirror" then
		CylY(0.5, 2.6, 0, 1.3, 0, K.gold, Enum.Material.Metal)
		CylY(0.9, 0.28, 0, 0.14, 0, K.gold, Enum.Material.Metal)
		CylZ(3.4, 0.34, 0, 3.5, 0, K.gold, Enum.Material.Metal)
		CylZ(2.86, 0.4, 0, 3.5, 0.02, K.glass, Enum.Material.Glass)
		CylZ(2.86, 0.42, 0, 3.5, 0.02, K.glow, Enum.Material.Neon, 0).Transparency = 0.72
		Ball(0.42, -0.7, 4.0, 0.26, Color3.new(1, 1, 1), Enum.Material.Neon)
	elseif key == "phone" then
		P(1.55, 2.85, 0.24, 0, 1.55, 0, K.dark, Enum.Material.SmoothPlastic, nil, -0.12, 0, 0)
		P(1.36, 2.45, 0.06, 0, 1.6, 0.17, Color3.fromRGB(20, 60, 110), Enum.Material.SmoothPlastic, nil, -0.12, 0, 0)
		P(0.9, 0.16, 0.08, 0, 2.4, 0.28, K.glow, Enum.Material.Neon, nil, -0.12, 0, 0)
		P(0.62, 0.14, 0.08, -0.12, 1.8, 0.23, K.glow, Enum.Material.Neon, nil, -0.12, 0, 0)
		P(0.62, 0.14, 0.08, -0.12, 1.45, 0.15, K.glow, Enum.Material.Neon, nil, -0.12, 0, 0)
		Ball(0.34, 0, 0.42, 0.14, K.grey)
	elseif key == "doll" then
		P(1.7, 1.5, 0.9, 0, 0.95, 0, K.red, Enum.Material.Fabric)
		P(1.1, 0.5, 0.7, 0, 1.85, 0, K.cream, Enum.Material.Fabric)
		Ball(1.35, 0, 2.55, 0, Color3.fromRGB(244, 204, 168))
		Ball(1.42, 0, 2.72, 0.05, Color3.fromRGB(150, 92, 48))
		P(1.1, 0.55, 0.5, 0, 2.35, 0.3, Color3.fromRGB(244, 204, 168))
		Ball(0.24, -0.32, 2.62, 0.64, K.dark)
		Ball(0.24, 0.32, 2.62, 0.64, K.dark)
		P(0.34, 0.1, 0.1, 0, 2.34, 0.66, K.red)
		Ball(0.5, -0.98, 1.25, 0.2, Color3.fromRGB(244, 204, 168))
		Ball(0.5, 0.98, 1.25, 0.2, Color3.fromRGB(244, 204, 168))
		P(0.52, 0.62, 0.7, -0.5, 0.3, 0.25, K.cream)
		P(0.52, 0.62, 0.7, 0.5, 0.3, 0.25, K.cream)
	elseif key == "letter" then
		P(2.5, 1.65, 0.12, 0, 1.1, 0, K.paper, Enum.Material.SmoothPlastic, nil, 0.16, 0, 0)
		P(2.56, 0.14, 0.16, 0, 1.86, 0, K.cream, nil, nil, 0.16, 0, 0)
		for i = 0, 4 do
			P(1.7, 0.08, 0.16, -0.12, 1.5 - i * 0.28, 0.05, K.grey, nil, nil, 0.16, 0, 0).Transparency = 0.35
		end
		CylZ(0.58, 0.2, 0.78, 0.86, 0.16, K.red)
		P(2.65, 2.0, 0.1, 0, 1.05, -0.25, Color3.fromRGB(214, 196, 166))
		P(1.3, 0.1, 0.12, 0, 2.02, -0.26, K.grey)
		P(1.3, 0.1, 0.12, 0, 0.1, -0.26, K.grey)
	elseif key == "clock" then
		CylY(1.1, 0.4, 0, 0.22, 0, K.gold, Enum.Material.Metal)
		CylZ(3.0, 0.62, 0, 3.4, 0, Color3.fromRGB(60, 38, 26), Enum.Material.Wood)
		CylZ(2.44, 0.7, 0, 3.4, 0.05, K.cream)
		for i = 0, 11 do
			local a = i / 12 * TAU
			Ball(i % 3 == 0 and 0.22 or 0.12, math.sin(a) * 1.02, 3.4 + math.cos(a) * 1.02, 0.42, K.dark)
		end
		P(0.14, 0.95, 0.12, 0.28, 3.85, 0.45, K.dark, nil, nil, 0, 0, -0.45)
		P(0.1, 1.3, 0.12, -0.3, 3.25, 0.48, K.dark, nil, nil, 0, 0, 2.1)
		Ball(0.3, 0, 3.4, 0.5, K.red)
		Ball(0.8, -0.9, 5.0, 0, K.gold, Enum.Material.Metal)
		Ball(0.8, 0.9, 5.0, 0, K.gold, Enum.Material.Metal)
	elseif key == "camera" then
		P(2.6, 1.6, 1.1, 0, 1.15, 0, K.dark)
		P(2.64, 0.24, 1.14, 0, 2.04, 0, K.grey, Enum.Material.Metal)
		CylZ(1.2, 0.75, 0.15, 1.15, 0.86, K.grey, Enum.Material.Metal)
		CylZ(0.86, 0.2, 0.15, 1.15, 1.3, Color3.fromRGB(28, 42, 70), Enum.Material.Glass)
		CylZ(0.34, 0.24, 0.15, 1.15, 1.38, K.glow, Enum.Material.Neon)
		P(0.8, 0.34, 0.7, -0.75, 2.28, -0.05, K.grey, Enum.Material.Metal)
		P(0.42, 0.22, 0.42, 0.8, 2.24, -0.2, K.red)
		P(0.4, 0.2, 0.3, -0.9, 1.98, 0.4, K.glow, Enum.Material.Neon)
		P(2.2, 0.16, 0.2, 0, 0.05, -0.3, K.grey, Enum.Material.Metal)
	elseif key == "teddy" then
		Ball(1.9, 0, 1.05, 0, Color3.fromRGB(150, 100, 62), Enum.Material.Fabric)
		Ball(1.55, 0, 2.55, 0, Color3.fromRGB(150, 100, 62), Enum.Material.Fabric)
		Ball(0.62, -0.62, 3.32, 0, Color3.fromRGB(150, 100, 62), Enum.Material.Fabric)
		Ball(0.62, 0.62, 3.32, 0, Color3.fromRGB(150, 100, 62), Enum.Material.Fabric)
		Ball(0.82, 0, 2.32, 0.42, Color3.fromRGB(224, 188, 144), Enum.Material.Fabric)
		Ball(0.22, 0, 2.5, 0.86, K.dark)
		Ball(0.22, -0.46, 2.75, 0.74, K.dark)
		Ball(0.22, 0.46, 2.75, 0.74, K.dark)
		Ball(1.08, -1.02, 1.25, 0.2, Color3.fromRGB(150, 100, 62), Enum.Material.Fabric)
		Ball(1.08, 1.02, 1.25, 0.2, Color3.fromRGB(150, 100, 62), Enum.Material.Fabric)
		Ball(0.82, -0.58, 0.36, 0.5, Color3.fromRGB(150, 100, 62), Enum.Material.Fabric)
		Ball(0.82, 0.58, 0.36, 0.5, Color3.fromRGB(150, 100, 62), Enum.Material.Fabric)
		P(1.0, 0.5, 0.3, 0, 0.58, 0.92, K.red, Enum.Material.Fabric)
	elseif key == "book" then
		P(2.1, 2.8, 0.55, 0, 1.42, 0, Color3.fromRGB(110, 42, 46))
		P(1.86, 2.5, 0.42, 0.1, 1.42, 0.08, K.paper)
		P(0.22, 2.84, 0.62, -0.96, 1.42, 0, Color3.fromRGB(78, 28, 32))
		P(1.1, 0.3, 0.6, -0.25, 2.05, 0, K.gold, Enum.Material.Metal)
		P(1.1, 0.12, 0.6, -0.25, 1.68, 0, K.gold, Enum.Material.Metal)
		Ball(0.6, -0.25, 1.22, 0.14, K.gold, Enum.Material.Metal)
		P(1.8, 0.16, 0.72, 0.05, 0.08, 0, Color3.fromRGB(78, 28, 32))
	elseif key == "door" then
		P(0.45, 4.1, 0.7, -1.55, 2.05, 0, K.cream)
		P(0.45, 4.1, 0.7, 1.55, 2.05, 0, K.cream)
		P(3.6, 0.45, 0.7, 0, 4.12, 0, K.cream)
		P(2.66, 3.85, 0.4, 0, 1.94, 0, Color3.fromRGB(106, 66, 40))
		P(0.98, 1.0, 0.14, 0, 3.12, 0.25, Color3.fromRGB(128, 84, 52))
		P(0.98, 1.0, 0.14, 0, 1.45, 0.25, Color3.fromRGB(128, 84, 52))
		P(0.74, 0.3, 0.2, 0, 2.28, 0.3, Color3.fromRGB(172, 120, 74))
		Ball(0.34, 0.95, 2.1, 0.34, K.gold, Enum.Material.Metal)
		P(2.3, 0.2, 0.5, 0, 0.1, 0.3, K.grey)
	elseif key == "box" then
		P(2.5, 2.0, 2.0, 0, 1.0, 0, K.cardboard, Enum.Material.Cardboard)
		P(2.56, 0.2, 2.06, 0, 1.32, 0, Color3.fromRGB(214, 178, 118))
		P(0.46, 2.06, 2.08, 0, 1.0, 0, Color3.fromRGB(214, 178, 118))
		P(2.44, 0.7, 2.1, 0, 2.2, -0.16, Color3.fromRGB(196, 154, 102), nil, nil, 0.5, 0, 0)
		P(2.44, 0.7, 2.1, 0, 2.2, 0.16, Color3.fromRGB(196, 154, 102), nil, nil, -0.5, 0, 0)
		P(0.7, 0.5, 0.12, 0.6, 0.86, 1.06, K.paper)
		P(0.34, 0.12, 0.14, 0.6, 0.86, 1.1, K.red)
	elseif key == "coin" then
		CylY(2.6, 0.36, 0, 1.35, 0, K.gold, Enum.Material.Metal)
		CylY(2.2, 0.4, 0, 1.35, 0, Color3.fromRGB(250, 214, 100), Enum.Material.Metal)
		CylY(1.7, 0.44, 0, 1.35, 0, K.gold, Enum.Material.Metal)
		P(0.3, 1.0, 0.46, 0, 1.35, 0, Color3.fromRGB(214, 164, 48), Enum.Material.Metal)
		P(0.72, 0.3, 0.46, 0, 1.35, 0, Color3.fromRGB(214, 164, 48), Enum.Material.Metal)
		for i = 0, 7 do
			local a = i / 8 * TAU
			Ball(0.24, math.cos(a) * 1.86, 1.35 + math.sin(a) * 1.86, 0.3, K.gold, Enum.Material.Metal)
		end
	elseif key == "watch" then
		CylY(2.1, 0.42, 0, 0.26, 0, K.grey, Enum.Material.Metal)
		P(1.2, 1.9, 0.26, 0, 1.3, -0.1, K.dark, Enum.Material.Fabric)
		P(1.2, 1.9, 0.26, 0, 3.1, -0.1, K.dark, Enum.Material.Fabric)
		CylZ(2.3, 0.5, 0, 2.2, 0.12, K.gold, Enum.Material.Metal)
		CylZ(1.86, 0.56, 0, 2.2, 0.2, K.cream)
		P(0.12, 0.7, 0.12, 0.2, 2.48, 0.5, K.dark, nil, nil, 0, 0, -0.5)
		P(0.1, 0.9, 0.12, -0.28, 2.2, 0.5, K.dark, nil, nil, 0, 0, 1.57)
		Ball(0.24, 0, 2.2, 0.52, K.red)
		Ball(0.3, 1.2, 2.2, 0.12, K.gold, Enum.Material.Metal)
		for i = 0, 5 do
			local a = i / 6 * TAU
			Ball(0.16, math.sin(a) * 0.76, 2.2 + math.cos(a) * 0.76, 0.5, K.dark)
		end
	elseif key == "radio" then
		P(2.7, 1.75, 1.0, 0, 1.1, 0, Color3.fromRGB(72, 54, 42), Enum.Material.Wood)
		P(2.74, 0.22, 1.04, 0, 2.0, 0, K.gold, Enum.Material.Metal)
		CylZ(1.15, 0.16, -0.62, 1.12, 0.54, K.grey, Enum.Material.Metal)
		CylZ(0.92, 0.2, -0.62, 1.12, 0.56, K.dark, Enum.Material.Fabric)
		P(0.72, 0.5, 0.2, 0.72, 1.45, 0.54, K.cream)
		P(0.72, 0.14, 0.24, 0.72, 0.88, 0.54, K.dark)
		Ball(0.26, 0.5, 1.45, 0.6, K.gold, Enum.Material.Metal)
		P(0.1, 1.9, 0.1, 1.0, 2.9, -0.1, K.grey, Enum.Material.Metal, nil, 0, 0, -0.3)
		Ball(0.2, 0.72, 3.82, -0.1, K.red, Enum.Material.Neon)
		P(2.2, 0.16, 0.2, 0, 0.06, -0.2, K.gold, Enum.Material.Metal)
	elseif key == "mask" then
		Ball(2.5, 0, 3.2, 0, K.cream)
		P(2.1, 2.6, 0.7, 0, 3.15, -0.32, K.cream)
		Ball(2.5, 0, 3.25, 0, Color3.fromRGB(236, 224, 202))
		Ball(0.46, -0.48, 3.5, 0.98, K.dark)
		Ball(0.46, 0.48, 3.5, 0.98, K.dark)
		P(1.15, 0.22, 0.3, 0, 2.62, 1.02, K.red, nil, nil, 0, 0, 0.12)
		P(0.3, 0.3, 0.3, -0.52, 2.11, 1.06, K.gold, Enum.Material.Metal)
		P(0.3, 0.3, 0.3, 0.52, 2.11, 1.06, K.gold, Enum.Material.Metal)
		CylY(0.16, 2.0, -1.3, 2.2, 0, K.red)
		CylY(0.16, 2.0, 1.3, 2.2, 0, K.red)
	elseif PROP_BUILDERS_B[key] then
		PROP_BUILDERS_B[key](P, Ball, CylY, CylZ, K, model)
	else
		-- Unknown object: a small glowing mystery crate so insert shots still read.
		P(2.0, 1.8, 2.0, 0, 0.95, 0, K.blue)
		P(2.06, 0.22, 2.06, 0, 1.85, 0, K.glow, Enum.Material.Neon)
		Ball(0.8, 0, 1.0, 1.02, K.glow, Enum.Material.Neon)
	end
	return model
end

-- props, second half (added inside buildProp through a second dispatcher) -----
-- To keep each prop easy to read, buildProp checks this table when the key is
-- not one of the first fifteen objects.

PROP_BUILDERS_B.backpack = function(P, Ball, CylY, CylZ, K, model)
	P(2.3, 2.7, 1.2, 0, 1.35, 0, K.blue, Enum.Material.Fabric)
	P(2.0, 0.9, 1.3, 0, 2.55, 0, Color3.fromRGB(48, 86, 156), Enum.Material.Fabric)
	P(1.5, 1.0, 0.36, 0, 1.05, 0.68, Color3.fromRGB(48, 86, 156), Enum.Material.Fabric)
	P(1.5, 0.18, 0.42, 0, 1.55, 0.7, K.gold, Enum.Material.Metal)
	P(0.34, 2.3, 0.34, -0.82, 1.55, -0.7, K.dark, Enum.Material.Fabric)
	P(0.34, 2.3, 0.34, 0.82, 1.55, -0.7, K.dark, Enum.Material.Fabric)
	P(1.08, 0.32, 0.3, 0, 2.86, -0.1, K.dark, Enum.Material.Fabric)
	P(0.36, 0.3, 0.3, -0.42, 1.72, 0.72, K.grey, Enum.Material.Metal)
	P(0.36, 0.3, 0.3, 0.42, 1.72, 0.72, K.grey, Enum.Material.Metal)
	P(1.4, 0.24, 0.42, 0, 1.8, -0.2, K.gold, Enum.Material.Metal)
end

PROP_BUILDERS_B.lunchbox = function(P, Ball, CylY, CylZ, K, model)
	P(2.6, 1.5, 1.35, 0, 0.95, 0, K.red)
	P(2.66, 0.24, 1.42, 0, 1.74, 0, Color3.fromRGB(230, 228, 220), Enum.Material.Metal)
	P(2.62, 0.26, 1.38, 0, 0.42, 0, Color3.fromRGB(154, 42, 42))
	P(0.5, 0.26, 0.22, 0, 1.95, 0.5, K.gold, Enum.Material.Metal)
	P(0.5, 0.26, 0.22, 0, 1.95, -0.5, K.gold, Enum.Material.Metal)
	Ball(0.36, 0, 2.15, 0.5, K.gold, Enum.Material.Metal)
	Ball(0.36, 0, 2.15, -0.5, K.gold, Enum.Material.Metal)
	P(1.0, 0.1, 0.2, 0, 2.34, 0, K.gold, Enum.Material.Metal)
	P(0.9, 0.9, 0.1, 0, 0.98, 0.7, K.cream)
	P(0.2, 0.2, 0.14, 0, 1.15, 0.76, K.blue)
end

PROP_BUILDERS_B.photo = function(P, Ball, CylY, CylZ, K, model)
	P(2.7, 2.2, 0.36, 0, 1.35, 0, Color3.fromRGB(150, 108, 62), Enum.Material.Wood)
	P(2.36, 1.86, 0.4, 0, 1.35, 0.04, K.cream)
	P(2.1, 1.56, 0.44, 0, 1.35, 0.08, Color3.fromRGB(110, 170, 210))
	P(2.1, 0.6, 0.46, 0, 0.87, 0.1, Color3.fromRGB(84, 148, 86))
	Ball(0.5, 0.62, 1.88, 0.2, Color3.fromRGB(255, 222, 110), Enum.Material.Neon)
	Ball(0.44, -0.5, 1.28, 0.3, Color3.fromRGB(244, 204, 168))
	P(0.7, 0.8, 0.2, -0.5, 0.8, 0.3, K.blue)
	Ball(0.38, 0.28, 1.18, 0.3, Color3.fromRGB(244, 204, 168))
	P(0.58, 0.7, 0.2, 0.28, 0.76, 0.3, K.red)
	P(2.9, 2.4, 0.14, 0, 1.3, -0.25, Color3.fromRGB(106, 72, 40), Enum.Material.Wood, nil, 0.16, 0, 0)
end

PROP_BUILDERS_B.crown = function(P, Ball, CylY, CylZ, K, model)
	CylY(2.3, 0.55, 0, 0.62, 0, K.gold, Enum.Material.Metal)
	CylY(2.42, 0.24, 0, 0.9, 0, Color3.fromRGB(250, 214, 100), Enum.Material.Metal)
	for i = 0, 5 do
		local a = i / 6 * TAU
		local x = math.sin(a) * 0.98
		local z = math.cos(a) * 0.98
		P(0.46, 0.9, 0.34, x, 1.55, z, K.gold, Enum.Material.Metal, nil, 0, a, 0)
		Ball(0.36, x, 2.08, z, i % 2 == 0 and K.red or K.glow, i % 2 == 0 and Enum.Material.SmoothPlastic or Enum.Material.Neon)
	end
	Ball(0.42, 0, 1.05, 1.14, K.red)
	Ball(0.42, 0, 1.05, -1.14, K.blue)
	Ball(0.42, 1.14, 1.05, 0, K.green)
	Ball(0.42, -1.14, 1.05, 0, K.green)
	P(2.5, 0.3, 0.5, 0, 0.15, -0.7, K.red, Enum.Material.Fabric)
	P(2.1, 0.34, 0.5, 0.3, 0.12, 0.75, K.red, Enum.Material.Fabric)
end

PROP_BUILDERS_B.map = function(P, Ball, CylY, CylZ, K, model)
	P(3.0, 2.2, 0.1, 0, 1.2, 0, Color3.fromRGB(232, 214, 168))
	P(0.12, 2.2, 0.14, -0.74, 1.2, 0, Color3.fromRGB(190, 168, 116))
	P(0.12, 2.2, 0.14, 0.74, 1.2, 0, Color3.fromRGB(190, 168, 116))
	P(2.2, 0.3, 0.14, -0.5, 0.55, 0.02, Color3.fromRGB(112, 164, 116), nil, nil, 0, 0, 0.25)
	P(1.8, 0.3, 0.14, 0.5, 0.8, 0.02, Color3.fromRGB(112, 164, 116), nil, nil, 0, 0, -0.18)
	for i = 0, 4 do
		Ball(0.24, -1.06 + i * 0.38, 0.86 + math.sin(i * 1.3) * 0.34, 0.14, K.red)
	end
	P(0.14, 0.7, 0.14, 0.98, 1.72, 0.06, K.red, nil, nil, 0, 0, 0.78)
	P(0.14, 0.7, 0.14, 0.98, 1.72, 0.06, K.red, nil, nil, 0, 0, -0.78)
	Ball(0.34, -0.72, 1.78, 0.12, K.blue)
	P(1.1, 0.26, 0.14, 0.1, 1.65, 0.06, Color3.fromRGB(96, 130, 170), nil, nil, 0, 0, 0.5)
	CylY(0.3, 1.8, -1.7, 2.35, 0, Color3.fromRGB(120, 84, 52))
	CylY(0.9, 0.2, -1.7, 3.3, 0, Color3.fromRGB(122, 184, 134))
end

PROP_BUILDERS_B.dog = function(P, Ball, CylY, CylZ, K, model)
	local fur = Color3.fromRGB(164, 114, 68)
	Ball(1.7, 0, 1.2, 0, fur, Enum.Material.Fabric)
	P(1.3, 0.3, 0.5, 0, 2.02, 0, Color3.fromRGB(112, 76, 44), Enum.Material.Fabric)
	Ball(1.35, 0, 2.4, 0.3, fur, Enum.Material.Fabric)
	Ball(0.86, 0, 2.18, 0.86, Color3.fromRGB(214, 180, 136), Enum.Material.Fabric)
	Ball(0.3, 0, 2.28, 1.26, K.dark)
	Ball(0.24, -0.42, 2.68, 0.84, K.dark)
	Ball(0.24, 0.42, 2.68, 0.84, K.dark)
	P(0.5, 1.1, 0.34, -0.68, 2.58, 0.14, Color3.fromRGB(112, 76, 44), Enum.Material.Fabric, nil, 0.2, 0, 0.25)
	P(0.5, 1.1, 0.34, 0.68, 2.58, 0.14, Color3.fromRGB(112, 76, 44), Enum.Material.Fabric, nil, 0.2, 0, -0.25)
	P(0.5, 1.2, 0.5, -0.56, 0.6, 0.5, fur, Enum.Material.Fabric)
	P(0.5, 1.2, 0.5, -0.56, 0.6, -0.5, fur, Enum.Material.Fabric)
	P(0.5, 1.2, 0.5, 0.56, 0.6, 0.5, fur, Enum.Material.Fabric)
	P(0.5, 1.2, 0.5, 0.56, 0.6, -0.5, fur, Enum.Material.Fabric)
	P(0.3, 0.8, 0.3, 0, 2.06, -0.84, fur, Enum.Material.Fabric, nil, -0.5, 0, 0)
	P(0.36, 0.5, 0.36, 0, 2.5, -1.02, Color3.fromRGB(112, 76, 44), Enum.Material.Fabric)
	P(0.9, 0.22, 0.4, 0, 1.85, 0.2, K.red, Enum.Material.Fabric)
	Ball(0.24, 0, 1.62, 0.7, K.gold, Enum.Material.Metal)
end

PROP_BUILDERS_B.cat = function(P, Ball, CylY, CylZ, K, model)
	local fur = Color3.fromRGB(82, 84, 96)
	Ball(1.45, 0, 1.05, 0, fur, Enum.Material.Fabric)
	Ball(1.25, 0, 2.2, 0.28, fur, Enum.Material.Fabric)
	Ball(0.46, -0.48, 2.95, 0.24, fur, Enum.Material.Fabric, nil)
	P(0.44, 0.72, 0.3, -0.5, 2.98, 0.26, fur, Enum.Material.Fabric, nil, 0, 0, 0.3)
	P(0.44, 0.72, 0.3, 0.5, 2.98, 0.26, fur, Enum.Material.Fabric, nil, 0, 0, -0.3)
	Ball(0.2, -0.36, 2.42, 0.84, K.green, Enum.Material.Neon)
	Ball(0.2, 0.36, 2.42, 0.84, K.green, Enum.Material.Neon)
	Ball(0.16, -0.36, 2.42, 0.94, K.dark)
	Ball(0.16, 0.36, 2.42, 0.94, K.dark)
	Ball(0.16, 0, 2.14, 0.94, K.pink)
	P(0.5, 1.05, 0.44, -0.44, 0.54, 0.36, fur, Enum.Material.Fabric)
	P(0.5, 1.05, 0.44, 0.44, 0.54, 0.36, fur, Enum.Material.Fabric)
	P(0.5, 1.05, 0.44, -0.44, 0.54, -0.36, fur, Enum.Material.Fabric)
	P(0.5, 1.05, 0.44, 0.44, 0.54, -0.36, fur, Enum.Material.Fabric)
	P(0.28, 1.9, 0.28, 0, 1.4, -0.92, fur, Enum.Material.Fabric, nil, -0.5, 0, 0)
	Ball(0.34, 0, 2.2, -1.34, fur, Enum.Material.Fabric)
	P(1.15, 0.16, 0.34, 0, 1.3, 0.12, K.red, Enum.Material.Fabric)
	Ball(0.3, 0, 1.05, 0.76, K.gold, Enum.Material.Metal)
end

PROP_BUILDERS_B.pizza = function(P, Ball, CylY, CylZ, K, model)
	CylY(2.9, 0.26, 0, 0.55, 0, Color3.fromRGB(198, 142, 80))
	CylY(2.5, 0.34, 0, 0.6, 0, Color3.fromRGB(244, 202, 92))
	CylY(2.34, 0.38, 0, 0.6, 0, Color3.fromRGB(236, 72, 60))
	for i = 0, 7 do
		local a = i / 8 * TAU
		local r = i % 2 == 0 and 0.62 or 0.36
		Ball(0.42, math.sin(a) * r, 0.82, math.cos(a) * r, Color3.fromRGB(158, 38, 38))
	end
	Ball(0.52, 0.08, 0.84, 0.94, K.gold, Enum.Material.Neon)
	P(2.6, 0.16, 0.5, 0, 0.3, 0, K.grey, Enum.Material.Metal)
	P(1.9, 0.1, 0.28, 0, 0.18, 0, K.dark, Enum.Material.Metal)
end

PROP_BUILDERS_B.bike = function(P, Ball, CylY, CylZ, K, model)
	local frame = Color3.fromRGB(196, 62, 58)
	CylZ(1.8, 0.26, -1.15, 0.95, 0, K.dark, Enum.Material.Rubber)
	CylZ(1.8, 0.26, 1.15, 0.95, 0, K.dark, Enum.Material.Rubber)
	CylZ(1.35, 0.3, -1.15, 0.95, 0, K.grey, Enum.Material.Metal)
	CylZ(1.35, 0.3, 1.15, 0.95, 0, K.grey, Enum.Material.Metal)
	CylZ(0.3, 0.42, -1.15, 0.95, 0, K.grey, Enum.Material.Metal)
	CylZ(0.3, 0.42, 1.15, 0.95, 0, K.grey, Enum.Material.Metal)
	P(0.2, 1.2, 0.2, -0.3, 1.25, 0, frame, nil, nil, 0, 0, 0.95)
	P(0.2, 1.25, 0.2, 0.15, 1.35, 0, frame, nil, nil, 0, 0, -0.9)
	P(0.2, 1.15, 0.2, 0.55, 1.2, 0, frame, nil, nil, 0, 0, 0.62)
	P(1.5, 0.2, 0.2, -0.08, 1.3, 0, frame)
	P(1.1, 0.2, 0.2, 0.7, 1.85, 0, frame, nil, nil, 0, 0, 0.38)
	P(0.8, 0.18, 0.55, -0.62, 2.08, 0, K.dark, Enum.Material.Fabric)
	P(0.16, 1.0, 0.16, 0.82, 2.25, 0, K.grey, Enum.Material.Metal, nil, 0, 0, -0.3)
	P(0.9, 0.16, 0.16, 0.66, 2.72, 0, K.grey, Enum.Material.Metal)
	P(0.16, 0.3, 0.16, -0.2, 1.0, 0.25, K.grey)
	P(0.7, 0.12, 0.4, -0.2, 0.76, 0.25, K.grey)
	Ball(0.3, 0.22, 2.3, 0.36, K.gold, Enum.Material.Metal)
end

PROP_BUILDERS_B.bus = function(P, Ball, CylY, CylZ, K, model)
	local yellow = Color3.fromRGB(244, 190, 48)
	P(4.4, 2.0, 2.0, 0, 1.5, 0, yellow)
	P(4.2, 0.3, 2.04, 0, 2.55, 0, K.cream)
	P(4.46, 0.26, 2.06, 0, 0.65, 0, K.dark)
	for i = -1, 1 do
		P(1.05, 0.7, 0.12, i * 1.32, 1.86, 1.02, Color3.fromRGB(130, 196, 228), Enum.Material.Glass)
		P(1.05, 0.7, 0.12, i * 1.32, 1.86, -1.02, Color3.fromRGB(130, 196, 228), Enum.Material.Glass)
	end
	P(4.0, 0.9, 2.06, 0, 3.0, 0, yellow)
	P(0.86, 0.86, 0.2, 0, 3.0, 0.9, K.cream)
	P(0.44, 0.2, 0.22, 0, 3.0, 1.0, K.red, Enum.Material.Neon)
	CylZ(0.8, 0.42, -1.35, 0.52, 1.0, K.dark, Enum.Material.Rubber)
	CylZ(0.8, 0.42, 1.35, 0.52, 1.0, K.dark, Enum.Material.Rubber)
	CylZ(0.8, 0.42, -1.35, 0.52, -1.0, K.dark, Enum.Material.Rubber)
	CylZ(0.8, 0.42, 1.35, 0.52, -1.0, K.dark, Enum.Material.Rubber)
	Ball(0.34, -1.78, 1.24, 1.06, K.cream, Enum.Material.Neon)
	Ball(0.34, 1.78, 1.24, 1.06, K.cream, Enum.Material.Neon)
	P(0.12, 0.5, 0.12, 0.9, 3.45, 0.4, K.grey)
	P(0.5, 0.2, 0.5, 0.9, 3.7, 0.4, K.red, nil, nil, 0, 0.6, 0)
end

PROP_BUILDERS_B.robot = function(P, Ball, CylY, CylZ, K, model)
	local body = Color3.fromRGB(104, 132, 168)
	local shine = Color3.fromRGB(184, 204, 224)
	P(1.8, 1.5, 1.2, 0, 1.4, 0, body, Enum.Material.Metal)
	P(1.86, 0.22, 1.26, 0, 1.85, 0, shine, Enum.Material.Metal)
	P(1.2, 0.8, 0.72, 0, 1.4, 0.3, K.dark, Enum.Material.Metal)
	Ball(0.26, -0.3, 1.56, 0.7, K.glow, Enum.Material.Neon)
	Ball(0.26, 0.3, 1.56, 0.7, K.glow, Enum.Material.Neon)
	P(0.9, 0.16, 0.2, 0, 1.18, 0.68, K.glow, Enum.Material.Neon)
	P(1.35, 1.05, 1.05, 0, 2.72, 0, body, Enum.Material.Metal)
	P(1.05, 0.32, 0.2, 0, 2.8, 0.55, K.dark)
	Ball(0.3, -0.3, 2.84, 0.66, K.glow, Enum.Material.Neon)
	Ball(0.3, 0.3, 2.84, 0.66, K.glow, Enum.Material.Neon)
	P(0.66, 0.14, 0.2, 0, 2.52, 0.58, K.grey)
	P(0.12, 0.5, 0.12, 0, 3.5, 0, K.grey, Enum.Material.Metal)
	Ball(0.3, 0, 3.82, 0, K.red, Enum.Material.Neon)
	P(0.46, 1.1, 0.46, -1.16, 1.45, 0.1, body, Enum.Material.Metal, nil, 0, 0, -0.28)
	P(0.46, 1.1, 0.46, 1.16, 1.45, 0.1, body, Enum.Material.Metal, nil, 0, 0, 0.28)
	Ball(0.5, -1.3, 0.88, 0.1, shine, Enum.Material.Metal)
	Ball(0.5, 1.3, 0.88, 0.1, shine, Enum.Material.Metal)
	P(0.56, 1.0, 0.6, -0.5, 0.5, 0, body, Enum.Material.Metal)
	P(0.56, 1.0, 0.6, 0.5, 0.5, 0, body, Enum.Material.Metal)
	P(0.86, 0.2, 0.86, -0.5, 0.1, 0.14, K.dark)
	P(0.86, 0.2, 0.86, 0.5, 0.1, 0.14, K.dark)
end

PROP_BUILDERS_B.ball = function(P, Ball, CylY, CylZ, K, model)
	Ball(2.6, 0, 1.5, 0, K.red)
	Ball(2.62, 0, 1.5, 0, Color3.fromRGB(236, 94, 84), Enum.Material.SmoothPlastic)
	P(2.7, 0.46, 2.72, 0, 1.5, 0, K.cream)
	P(0.46, 2.7, 2.72, 0, 1.5, 0, K.cream)
	Ball(0.62, 0, 2.5, 0.96, K.blue)
	Ball(0.3, 0.5, 0.86, 0.96, K.gold, Enum.Material.Metal)
end

PROP_BUILDERS_B.jar = function(P, Ball, CylY, CylZ, K, model)
	CylY(1.8, 2.1, 0, 1.25, 0, K.glass, Enum.Material.Glass)
	CylY(1.86, 0.16, 0, 2.34, 0, K.gold, Enum.Material.Metal)
	CylY(1.98, 0.34, 0, 2.52, 0, K.gold, Enum.Material.Metal)
	Ball(0.46, 0, 1.05, 0, K.fire, Enum.Material.Neon)
	Ball(0.34, -0.42, 1.72, 0.1, Color3.fromRGB(255, 220, 96), Enum.Material.Neon)
	Ball(0.28, 0.46, 2.02, -0.14, Color3.fromRGB(255, 236, 140), Enum.Material.Neon)
	Ball(0.26, 0.22, 1.38, 0.34, Color3.fromRGB(255, 220, 96), Enum.Material.Neon)
	P(0.5, 0.36, 0.1, 0, 1.25, 0.92, K.cream)
	P(0.34, 0.08, 0.14, 0, 1.3, 0.94, K.dark)
	P(0.34, 0.08, 0.14, 0, 1.16, 0.94, K.dark)
end

PROP_BUILDERS_B.cassette = function(P, Ball, CylY, CylZ, K, model)
	P(2.7, 1.75, 0.42, 0, 1.1, 0, Color3.fromRGB(52, 54, 66))
	P(2.4, 1.1, 0.46, 0, 1.2, 0.04, K.cream)
	P(2.44, 0.3, 0.48, 0, 1.85, 0.05, K.orange)
	P(1.0, 0.26, 0.48, 0, 0.7, 0.05, Color3.fromRGB(214, 200, 172))
	CylZ(0.74, 0.5, -0.6, 1.22, 0.08, K.dark)
	CylZ(0.74, 0.5, 0.6, 1.22, 0.08, K.dark)
	CylZ(0.3, 0.54, -0.6, 1.22, 0.1, K.cream)
	CylZ(0.3, 0.54, 0.6, 1.22, 0.1, K.cream)
	P(0.8, 0.5, 0.1, 0, 1.22, 0.3, K.dark)
	Ball(0.16, -0.3, 1.22, 0.36, K.gold, Enum.Material.Metal)
	Ball(0.16, 0.3, 1.22, 0.36, K.gold, Enum.Material.Metal)
	Ball(0.16, -0.3, 1.22, -0.26, K.gold, Enum.Material.Metal)
	Ball(0.16, 0.3, 1.22, -0.26, K.gold, Enum.Material.Metal)
end

PROP_BUILDERS_B.locket = function(P, Ball, CylY, CylZ, K, model)
	-- Heart-like locket: two lobes and a point in polished gold.
	Ball(1.5, -0.42, 2.1, 0, K.gold, Enum.Material.Metal)
	Ball(1.5, 0.42, 2.1, 0, K.gold, Enum.Material.Metal)
	P(1.5, 1.5, 0.66, 0, 1.55, 0, K.gold, Enum.Material.Metal, nil, 0, 0, math.pi / 4)
	CylZ(1.15, 0.72, 0, 2.0, 0.04, Color3.fromRGB(250, 218, 110), Enum.Material.Metal)
	Ball(0.44, -0.36, 2.25, 0.3, K.red, Enum.Material.Neon)
	Ball(0.44, 0.36, 2.25, 0.3, K.red, Enum.Material.Neon)
	Ball(0.36, 0, 1.72, 0.3, K.red, Enum.Material.Neon)
	P(0.24, 0.5, 0.3, 0, 3.22, 0, K.gold, Enum.Material.Metal)
	Ball(0.44, 0, 3.56, 0, K.gold, Enum.Material.Metal)
	for i = 0, 9 do
		local a = i / 10 * TAU
		local x = math.sin(a) * 2.0
		Ball(0.2, x * 0.8, 4.05 - math.abs(x) * 0.42, 0, K.gold, Enum.Material.Metal)
	end
end

-- sets ------------------------------------------------------------------------
-- A sign board whose text faces the camera (+Z). Used for school, diner, bus
-- destination boards and so on.
local function Stext(ctx, text, x, y, z, w, h, textColor, bgColor, size, bold)
	local board = S(ctx, w, h, 0.22, x, y, z, bgColor or COL.black, Enum.Material.SmoothPlastic)
	local gui = make("SurfaceGui", {
		Face = Enum.NormalId.Back,
		SizingMode = Enum.SurfaceGuiSizingMode.FixedSize,
		CanvasSize = Vector2.new(512, math.floor(512 * h / w)),
		LightInfluence = 0,
	}, board)
	make("TextLabel", {
		Size = UDim2.fromScale(0.96, 0.9),
		Position = UDim2.fromScale(0.02, 0.05),
		BackgroundTransparency = 1,
		Text = tostring(text or ""),
		TextScaled = true,
		Font = bold == false and Enum.Font.Gotham or Enum.Font.GothamBold,
		TextColor3 = textColor or COL.white,
		TextWrapped = true,
	}, gui)
	return board
end

local function Stree(ctx, x, z, scale, leafColor)
	local s = scale or 1
	Scyl(ctx, 1.0 * s, 7 * s, x, 3.5 * s, z, COL.bark, Enum.Material.Wood)
	Sball(ctx, 6.2 * s, x, 9.2 * s, z, leafColor or COL.leaf)
	Sball(ctx, 4.6 * s, x - 2.2 * s, 7.6 * s, z + 0.6 * s, leafColor or COL.leaf2)
	Sball(ctx, 4.6 * s, x + 2.3 * s, 7.9 * s, z - 0.4 * s, leafColor or COL.leaf)
	Sball(ctx, 4.4 * s, x + 0.3 * s, 11.6 * s, z, leafColor or COL.leaf2)
end

-- A disc whose flat face points at the camera (axis along Z).
local function Sdisc(ctx, diameter, depth, x, y, z, color, material)
	local cf = CFrame.new(ctx.o.X + (x or 0), ctx.o.Y + (y or 0), ctx.o.Z + (z or 0)) * CFrame.Angles(0, math.pi / 2, 0)
	return block(ctx.m, Vector3.new(depth, diameter, diameter), cf, color, material, Enum.PartType.Cylinder)
end

local SETS = {}

SETS.street = function(ctx)
	local lit = Color3.fromRGB(255, 214, 130)
	S(ctx, 120, 0.5, 110, 0, -0.25, 4, COL.asphalt)
	S(ctx, 74, 0.24, 12, 0, 0.12, 0, COL.concrete)
	S(ctx, 74, 0.3, 0.5, 0, 0.15, 6.05, COL.concreteDark)
	-- Road behind the sidewalk with dashes.
	S(ctx, 120, 0.08, 14, 0, 0.04, -17, COL.asphalt)
	for i = -5, 5 do
		S(ctx, 4.2, 0.1, 0.5, i * 9, 0.09, -17, COL.yellow)
	end
	-- Three houses across the back.
	local houses = {
		{ x = -17, w = 13, h = 15, wall = COL.brick, roof = COL.concreteDark, door = COL.woodDark, lit = true },
		{ x = 0, w = 14, h = 18, wall = COL.plaster, roof = COL.brick, door = COL.red, lit = true },
		{ x = 17.5, w = 12, h = 14, wall = Color3.fromRGB(92, 108, 128), roof = COL.metalDark, door = COL.woodDark, lit = false },
	}
	for _, hs in ipairs(houses) do
		local z = -22
		S(ctx, hs.w, hs.h, 9, hs.x, hs.h / 2, z, hs.wall)
		S(ctx, hs.w + 1.2, 0.7, 10.2, hs.x, hs.h + 0.35, z, hs.roof)
		S(ctx, hs.w * 0.7, 2.2, 7.4, hs.x, hs.h + 1.6, z, hs.roof)
		local front = z + 4.55
		Swindows(ctx, hs.x, hs.h * 0.66, front + 0.06, 2, 2, 1.9, 2.3, 2.4, 2.2, hs.lit and lit or Color3.fromRGB(38, 50, 72))
		S(ctx, 2.3, 4.3, 0.24, hs.x, 2.15, front + 0.08, hs.door)
		S(ctx, 2.9, 0.3, 1.5, hs.x, 0.15, front + 0.6, COL.concrete)
		Slight(ctx, hs.x, 4.9, front + 0.5, lit, 1.6, 13)
	end
	-- Street lamps.
	for _, lx in ipairs({ -8.5, 8.5 }) do
		local side = lx < 0 and 1 or -1
		S(ctx, 0.34, 9.2, 0.34, lx, 4.6, -3.5, COL.metalDark, Enum.Material.Metal)
		S(ctx, 0.26, 0.26, 2.2, lx, 9.1, -3.5 + 1.0 * side, COL.metalDark, Enum.Material.Metal)
		Slight(ctx, lx, 8.9, -3.5 + 2.0 * side, Color3.fromRGB(255, 196, 110), 2.2, 22)
	end
	-- A parked car silhouette and a mailbox to fill the mid-ground.
	S(ctx, 7.2, 1.8, 3.4, -16, 1.3, -11, Color3.fromRGB(170, 52, 48))
	S(ctx, 4.0, 1.5, 3.0, -16.2, 2.9, -11, Color3.fromRGB(40, 50, 70), Enum.Material.Glass)
	Scyl(ctx, 1.5, 0.5, -18.4, 0.72, -9.3, COL.black, Enum.Material.Rubber)
	Scyl(ctx, 1.5, 0.5, -13.7, 0.72, -9.3, COL.black, Enum.Material.Rubber)
	S(ctx, 1.0, 1.6, 1.0, 13.5, 0.8, 2, COL.blue)
	S(ctx, 0.2, 2.2, 0.2, 13.5, 1.1, 2, COL.metalDark, Enum.Material.Metal)
end

SETS.bus = function(ctx)
	local yellow = Color3.fromRGB(228, 186, 78)
	room(ctx, COL.metalDark, Enum.Material.Metal, yellow, Enum.Material.SmoothPlastic, { h = 13, d = -11, ceiling = true, ceilColor = COL.cream })
	-- Side window strips.
	for _, x in ipairs({ -19.45, 19.45 }) do
		for i = -2, 2 do
			S(ctx, 0.12, 2.8, 5.2, x, 7.6, i * 6.4, Color3.fromRGB(110, 168, 206), Enum.Material.Glass)
			S(ctx, 0.2, 3.3, 5.7, x, 7.6, i * 6.4 + 3.2, yellow)
		end
	end
	-- Wide windshield on the back wall with a destination board above it.
	S(ctx, 24, 5.2, 0.2, 0, 7.8, -10.4, Color3.fromRGB(110, 168, 206), Enum.Material.Glass)
	Stext(ctx, "SCHOOL BUS  ·  ROUTE 7", 0, 11.3, -10.25, 15, 1.6, Color3.fromRGB(255, 190, 60), COL.black)
	-- Dashboard and steering wheel.
	S(ctx, 38, 3.0, 2.6, 0, 1.5, -8.4, COL.black)
	S(ctx, 38, 0.3, 2.8, 0, 3.15, -8.4, COL.metalDark, Enum.Material.Metal)
	Scyl(ctx, 0.12, 1.4, 4.2, 3.8, -6.9, COL.metalDark, Enum.Material.Metal)
	Sdisc(ctx, 2.3, 0.3, 4.2, 4.85, -6.8, COL.black)
	Sdisc(ctx, 0.7, 0.4, 4.2, 4.85, -6.75, COL.metal, Enum.Material.Metal)
	-- Seats, rows of two.
	for row = 0, 3 do
		local z = 6.8 - row * 4.6
		for _, x in ipairs({ -12, 12 }) do
			S(ctx, 7.0, 0.7, 2.3, x, 2.1, z, Color3.fromRGB(60, 86, 142), Enum.Material.Fabric)
			S(ctx, 7.0, 3.0, 0.55, x, 3.8, z - 1.25, Color3.fromRGB(52, 74, 124), Enum.Material.Fabric)
			S(ctx, 0.4, 1.8, 1.8, x - 2.8, 1.0, z, COL.metalDark, Enum.Material.Metal)
			S(ctx, 0.4, 1.8, 1.8, x + 2.8, 1.0, z, COL.metalDark, Enum.Material.Metal)
		end
	end
	-- Aisle handrails and ceiling lights.
	for i = 0, 3 do
		S(ctx, 0.16, 4.4, 0.16, -3.3, 7.6, 5 - i * 4.6, COL.metal, Enum.Material.Metal)
		S(ctx, 0.16, 4.4, 0.16, 3.3, 7.6, 5 - i * 4.6, COL.metal, Enum.Material.Metal)
	end
	for _, z in ipairs({ -5, 2, 9 }) do
		S(ctx, 7.5, 0.16, 1.2, 0, 12.8, z, COL.cream, Enum.Material.Neon)
		Slight(ctx, 0, 11.8, z, Color3.fromRGB(255, 236, 190), 1.3, 22)
	end
	-- Stop sign arm on the left front.
	S(ctx, 0.3, 3.4, 0.3, -15.5, 6.2, -5.2, COL.red)
	Stext(ctx, "STOP", -15.5, 8.2, -5.0, 2.4, 2.4, COL.white, COL.red)
end

SETS.school = function(ctx)
	local lit = Color3.fromRGB(255, 224, 150)
	S(ctx, 130, 0.5, 110, 0, -0.25, 4, COL.grass)
	S(ctx, 12, 0.26, 46, 0, 0.12, 8, COL.concrete)
	S(ctx, 42, 19, 12, 0, 9.5, -22, COL.brick)
	S(ctx, 43, 0.9, 12.8, 0, 19.45, -22, COL.concrete)
	S(ctx, 13.5, 23, 13.5, 0, 11.5, -21.2, COL.cream)
	S(ctx, 14.8, 1.5, 14.8, 0, 23.6, -21.2, COL.brick)
	S(ctx, 15.6, 0.5, 15.6, 0, 24.5, -21.2, COL.concreteDark)
	-- Windows either wing, two storeys.
	for _, wx in ipairs({ -14.5, 14.5 }) do
		Swindows(ctx, wx, 13.2, -15.92, 3, 2, 1.9, 2.5, 1.9, 2.4, lit)
		Swindows(ctx, wx, 5.0, -15.92, 3, 1, 1.9, 2.5, 1.9, 2.4, lit)
	end
	-- Entrance: steps, double doors, columns, sign.
	for i = 0, 3 do
		S(ctx, 14 - i * 1.2, 0.34, 2.2, 0, 0.17 + (3 - i) * 0.34, -11.6 - i * 0.95, COL.concrete)
	end
	S(ctx, 1.4, 11, 1.4, -4.4, 6.4, -13.5, COL.cream)
	S(ctx, 1.4, 11, 1.4, 4.4, 6.4, -13.5, COL.cream)
	S(ctx, 2.3, 5.8, 0.34, -1.3, 4.3, -14.3, COL.woodDark)
	S(ctx, 2.3, 5.8, 0.34, 1.3, 4.3, -14.3, COL.woodDark)
	S(ctx, 4.8, 0.34, 0.44, 0, 7.3, -14.3, COL.stone)
	Ball(ctx, 0.34, -0.18, 4.1, -14.08, COL.gold, Enum.Material.Metal)
	Ball(ctx, 0.34, 0.18, 4.1, -14.08, COL.gold, Enum.Material.Metal)
	Stext(ctx, "SUBANIMATIONS SCHOOL", 0, 20.6, -14.36, 11, 2.4, COL.white, Color3.fromRGB(40, 62, 106))
	-- Yard details: flag pole, trees, lamp, bike rack.
	Scyl(ctx, 0.26, 11, -11.5, 5.5, -3.5, COL.metal, Enum.Material.Metal)
	S(ctx, 3.2, 1.9, 0.12, -9.8, 9.9, -3.5, COL.red)
	S(ctx, 3.2, 0.7, 0.14, -9.8, 10.5, -3.46, COL.red)
	Stree(ctx, -17, -7, 1.3, COL.leaf)
	Stree(ctx, 18, -6, 1.2, COL.leaf2)
	S(ctx, 0.3, 8, 0.3, 9.5, 4, -7, COL.metalDark, Enum.Material.Metal)
	Slight(ctx, 9.5, 8.2, -7, Color3.fromRGB(255, 224, 160), 1.8, 20)
	for i = 0, 3 do
		S(ctx, 0.2, 1.5, 0.9, 12.5 + i * 1.1, 0.85, -5.5, COL.metal, Enum.Material.Metal, nil, 0, 0.2, 0)
	end
	S(ctx, 5.2, 0.2, 0.2, 14.2, 0.5, -5.5, COL.metal, Enum.Material.Metal)
end

SETS.school_hall = function(ctx)
	room(ctx, COL.tile, Enum.Material.SmoothPlastic, COL.cream, Enum.Material.SmoothPlastic, { h = 16, d = -11, ceiling = true, ceilColor = COL.cream })
	-- Stripe down the polished floor.
	S(ctx, 4.0, 0.04, 46, 0, 0.03, 0, Color3.fromRGB(186, 76, 66))
	-- Row of lockers across the back wall.
	for i = 0, 10 do
		local x = -12.25 + i * 2.35
		local body = (i % 2 == 0) and Color3.fromRGB(48, 96, 150) or Color3.fromRGB(72, 128, 104)
		S(ctx, 2.15, 6.4, 1.05, x, 3.35, -10.25, body, Enum.Material.Metal)
		S(ctx, 2.22, 0.26, 1.12, x, 6.66, -10.25, COL.metal, Enum.Material.Metal)
		for v = 0, 2 do
			S(ctx, 1.3, 0.12, 0.1, x, 5.5 - v * 0.34, -9.68, COL.black)
		end
		S(ctx, 0.16, 0.7, 0.14, x + 0.78, 3.5, -9.66, COL.gold, Enum.Material.Metal)
		S(ctx, 1.2, 0.36, 0.1, x, 6.0, -9.67, COL.cream)
	end
	-- Double doors to the left of the lockers.
	S(ctx, 3.6, 6.6, 0.3, -16.4, 3.3, -10.3, COL.wood)
	S(ctx, 4.3, 7.2, 0.24, -16.4, 3.6, -10.42, COL.woodDark)
	S(ctx, 3.6, 6.3, 0.34, -16.4, 3.2, -10.24, COL.wood)
	S(ctx, 0.5, 1.0, 0.14, -15.3, 3.3, -10.02, Color3.fromRGB(120, 176, 220), Enum.Material.Glass)
	S(ctx, 0.5, 1.0, 0.14, -17.5, 3.3, -10.02, Color3.fromRGB(120, 176, 220), Enum.Material.Glass)
	-- Wall clock above the lockers.
	Sdisc(ctx, 2.5, 0.22, 0, 11.6, -10.4, COL.metalDark, Enum.Material.Metal)
	Sdisc(ctx, 2.05, 0.26, 0, 11.6, -10.36, COL.cream)
	S(ctx, 0.14, 0.72, 0.12, 0.2, 11.86, -10.2, COL.black, nil, nil, 0, 0, -0.5)
	S(ctx, 0.12, 1.0, 0.12, -0.25, 11.42, -10.18, COL.black, nil, nil, 0, 0, 1.57)
	-- Notice board on the left wall and trophy shelf on the right.
	S(ctx, 0.24, 4.6, 8.6, -19.4, 8.4, -1, COL.wood)
	S(ctx, 0.14, 4.0, 7.8, -19.24, 8.4, -1, Color3.fromRGB(206, 164, 110))
	for i = 0, 4 do
		S(ctx, 0.1, 1.5 + (i % 2) * 0.4, 1.25, -19.14, 8.3 + (i % 2) * 0.2, -3.8 + i * 1.45, i % 2 == 0 and COL.cream or Color3.fromRGB(255, 224, 150), nil, nil, 0, 0, (i % 3 - 1) * 0.07)
	end
	S(ctx, 0.6, 0.3, 8, 19.3, 5.2, 0, COL.woodDark)
	for i = 0, 3 do
		S(ctx, 0.8, 1.2, 0.8, 19.1, 6.0, -2.4 + i * 1.6, i % 2 == 0 and COL.gold or COL.metal, Enum.Material.Metal)
		Sball(ctx, 0.7, 19.1, 6.8, -2.4 + i * 1.6, COL.gold, Enum.Material.Metal)
	end
	S(ctx, 0.5, 0.3, 8, 19.3, 9.2, 0, COL.woodDark)
	for i = 0, 2 do
		S(ctx, 0.7, 1.6, 0.7, 19.2, 10.2, -2.6 + i * 2.6, i == 1 and COL.gold or COL.metal, Enum.Material.Metal)
		Sball(ctx, 0.7, 19.2, 11.25, -2.6 + i * 2.6, COL.gold, Enum.Material.Metal)
	end
	-- Bench, plant and ceiling lights.
	S(ctx, 7, 0.55, 2, 9, 2.0, 5.5, COL.woodLight, Enum.Material.Wood)
	S(ctx, 0.5, 1.8, 1.6, 6, 0.9, 5.5, COL.metalDark, Enum.Material.Metal)
	S(ctx, 0.5, 1.8, 1.6, 12, 0.9, 5.5, COL.metalDark, Enum.Material.Metal)
	for _, z in ipairs({ -5, 3, 11 }) do
		S(ctx, 9, 0.16, 1.2, -7, 15.8, z, COL.white, Enum.Material.Neon)
		S(ctx, 9, 0.16, 1.2, 7, 15.8, z, COL.white, Enum.Material.Neon)
		Slight(ctx, 0, 14.6, z, Color3.fromRGB(255, 244, 214), 1.4, 24)
	end
	CylY(ctx, 1.7, 2.2, -14, 1.1, 5, COL.brick)
	Sball(ctx, 3.4, -14, 3.6, 5, COL.leaf)
	Sball(ctx, 2.4, -14, 5.2, 5, COL.leaf2)
end

SETS.classroom = function(ctx)
	room(ctx, COL.tile, Enum.Material.SmoothPlastic, COL.cream, Enum.Material.SmoothPlastic, { h = 16, d = -11, ceiling = true, ceilColor = Color3.fromRGB(232, 228, 216) })
	S(ctx, 40, 2.4, 0.16, 0, 1.2, -10.42, Color3.fromRGB(86, 112, 96))
	-- Chalkboard.
	S(ctx, 15.5, 6.2, 0.24, -1, 8.6, -10.34, COL.woodDark, Enum.Material.Wood)
	S(ctx, 14.7, 5.4, 0.3, -1, 8.6, -10.28, Color3.fromRGB(38, 82, 62))
	S(ctx, 15.5, 0.3, 0.7, -1, 5.35, -10.2, COL.woodDark, Enum.Material.Wood)
	S(ctx, 2.6, 0.12, 0.14, -4.2, 6.45, -10.1, COL.white)
	S(ctx, 1.8, 0.12, 0.14, -3.4, 6.9, -10.1, Color3.fromRGB(250, 222, 150))
	S(ctx, 3.2, 0.12, 0.14, 0.8, 7.4, -10.1, COL.white)
	S(ctx, 2.0, 0.12, 0.14, 2.0, 8.2, -10.1, Color3.fromRGB(250, 222, 150))
	S(ctx, 4.6, 1.4, 0.12, -1.2, 9.35, -10.08, Color3.fromRGB(160, 210, 180))
	-- Clock and alphabet strip above the board.
	Sdisc(ctx, 2.1, 0.22, 12.8, 12.6, -10.4, COL.metalDark, Enum.Material.Metal)
	Sdisc(ctx, 1.72, 0.26, 12.8, 12.6, -10.36, COL.cream)
	S(ctx, 0.12, 0.6, 0.12, 12.95, 12.82, -10.2, COL.black, nil, nil, 0, 0, -0.5)
	S(ctx, 0.1, 0.8, 0.12, 12.55, 12.45, -10.18, COL.black, nil, nil, 0, 0, 1.57)
	Stext(ctx, "ROOM 7  ·  READ EVERY DAY", -1, 13.9, -10.34, 16, 1.5, COL.white, Color3.fromRGB(40, 62, 106))
	-- Teacher desk and chair.
	S(ctx, 8.5, 0.5, 2.8, -4, 3.2, -7.5, COL.woodLight, Enum.Material.Wood)
	S(ctx, 8.1, 3.0, 2.3, -4, 1.5, -7.5, COL.wood, Enum.Material.Wood)
	S(ctx, 2.2, 1.3, 2.0, -4, 4.1, -7.7, COL.woodDark, Enum.Material.Wood)
	S(ctx, 1.8, 0.18, 0.5, -5.2, 3.62, -6.7, COL.cream)
	S(ctx, 0.5, 1.1, 0.5, -1.4, 4.1, -7.2, COL.red)
	-- Student desks in two rows.
	for _, z in ipairs({ -1.5, 5.0 }) do
		for _, x in ipairs({ -10.5, -3.5, 3.5, 10.5 }) do
			S(ctx, 4.2, 0.28, 2.2, x, 2.85, z, COL.woodLight, Enum.Material.Wood)
			S(ctx, 3.8, 2.5, 2.0, x, 1.3, z + 0.2, COL.wood)
			S(ctx, 0.2, 2.7, 0.2, x - 1.7, 1.35, z - 0.8, COL.metalDark, Enum.Material.Metal)
			S(ctx, 0.2, 2.7, 0.2, x + 1.7, 1.35, z - 0.8, COL.metalDark, Enum.Material.Metal)
			S(ctx, 2.7, 0.26, 2.1, x, 1.55, z + 2.6, COL.woodLight, Enum.Material.Wood)
			S(ctx, 2.7, 2.2, 0.24, x, 2.65, z + 3.5, COL.woodLight, Enum.Material.Wood)
			S(ctx, 0.22, 1.55, 0.22, x - 1.0, 0.78, z + 3.2, COL.metalDark, Enum.Material.Metal)
			S(ctx, 0.22, 1.55, 0.22, x + 1.0, 0.78, z + 3.2, COL.metalDark, Enum.Material.Metal)
			if x == 3.5 and z == -1.5 then
				S(ctx, 1.2, 0.14, 0.9, x - 0.8, 3.06, z, COL.cream, nil, nil, 0, 0.2, 0)
				S(ctx, 0.7, 0.3, 0.5, x + 0.5, 3.14, z + 0.3, COL.red)
			elseif x == -10.5 and z == 5.0 then
				S(ctx, 1.3, 0.12, 0.9, x, 3.06, z, COL.blue, nil, nil, 0, -0.2, 0)
			end
		end
	end
	-- Side windows and ceiling lights.
	for _, x in ipairs({ -19.45, 19.45 }) do
		Swindows(ctx, x, 9.0, 1, 1, 3, 3.0, 5.0, 3.4, 0, Color3.fromRGB(184, 220, 246))
	end
	for _, x in ipairs({ -9, 9 }) do
		for _, z in ipairs({ -5, 4 }) do
			S(ctx, 7.5, 0.16, 1.2, x, 15.8, z, COL.cream, Enum.Material.Neon)
			Slight(ctx, x, 14.7, z, Color3.fromRGB(255, 244, 214), 1.3, 24)
		end
	end
end

SETS.bedroom = function(ctx)
	room(ctx, Color3.fromRGB(122, 88, 56), Enum.Material.WoodPlanks, Color3.fromRGB(72, 84, 112), Enum.Material.SmoothPlastic, { h = 15, d = -11, ceiling = true, ceilColor = Color3.fromRGB(46, 52, 70) })
	S(ctx, 40, 1.2, 0.12, 0, 0.6, -10.42, Color3.fromRGB(52, 62, 86))
	-- Night window with moon, stars and curtains.
	S(ctx, 9.0, 7.4, 0.24, 0, 9.0, -10.34, COL.cream)
	S(ctx, 7.8, 6.2, 0.3, 0, 9.0, -10.28, Color3.fromRGB(22, 32, 66), Enum.Material.SmoothPlastic)
	Sball(ctx, 3.2, 1.4, 10.4, -10.05, Color3.fromRGB(246, 236, 190), Enum.Material.Neon)
	for i = 0, 6 do
		Sball(ctx, 0.3 + (i % 3) * 0.08, -3.0 + (i * 2.3) % 6, 6.6 + (i * 1.7) % 5, -10.06, COL.white, Enum.Material.Neon)
	end
	S(ctx, 0.5, 7.2, 0.5, -4.4, 9.0, -10.12, COL.cream)
	S(ctx, 0.5, 7.2, 0.5, 4.4, 9.0, -10.12, COL.cream)
	S(ctx, 2.4, 8.0, 0.5, -5.4, 9.2, -10.02, Color3.fromRGB(138, 62, 78), Enum.Material.Fabric)
	S(ctx, 2.4, 8.0, 0.5, 5.4, 9.2, -10.02, Color3.fromRGB(138, 62, 78), Enum.Material.Fabric)
	S(ctx, 11, 0.4, 1.0, 0, 12.9, -10.05, COL.woodDark)
	-- Bed on the right.
	S(ctx, 10.5, 1.2, 5.8, 10.0, 1.1, -5.2, COL.woodDark, Enum.Material.Wood)
	S(ctx, 10.0, 1.3, 5.2, 10.0, 2.2, -5.2, COL.cream, Enum.Material.Fabric)
	S(ctx, 6.6, 0.5, 5.3, 11.6, 2.95, -5.2, Color3.fromRGB(74, 110, 172), Enum.Material.Fabric)
	S(ctx, 2.9, 0.62, 3.6, 6.6, 3.0, -5.2, COL.white, Enum.Material.Fabric)
	S(ctx, 10.8, 5.6, 0.58, 10.0, 3.6, -8.2, COL.woodDark, Enum.Material.Wood)
	S(ctx, 10.8, 3.6, 0.58, 10.0, 2.6, -2.2, COL.woodDark, Enum.Material.Wood)
	-- Teddy bear on the bed.
	local tx, ty, tz = 7.2, 3.65, -5.6
	Sball(ctx, 1.1, tx, ty, tz, Color3.fromRGB(150, 100, 62), Enum.Material.Fabric)
	Sball(ctx, 0.86, tx, ty + 0.8, tz, Color3.fromRGB(150, 100, 62), Enum.Material.Fabric)
	Sball(ctx, 0.34, tx - 0.34, ty + 1.2, tz, Color3.fromRGB(150, 100, 62), Enum.Material.Fabric)
	Sball(ctx, 0.34, tx + 0.34, ty + 1.2, tz, Color3.fromRGB(150, 100, 62), Enum.Material.Fabric)
	Sball(ctx, 0.42, tx, ty + 0.34, tz + 0.86, Color3.fromRGB(224, 188, 144), Enum.Material.Fabric)
	-- Desk and lamp on the left.
	S(ctx, 8.0, 0.45, 3.0, -11.5, 3.2, -6.5, COL.woodLight, Enum.Material.Wood)
	S(ctx, 0.4, 3.0, 2.7, -15.0, 1.5, -6.5, COL.wood)
	S(ctx, 0.4, 3.0, 2.7, -8.0, 1.5, -6.5, COL.wood)
	S(ctx, 3.4, 1.6, 2.6, -11.5, 4.2, -6.9, COL.blue, Enum.Material.Fabric)
	Scyl(ctx, 0.9, 0.3, -13.6, 3.6, -6.2, COL.metalDark, Enum.Material.Metal)
	Scyl(ctx, 0.22, 2.4, -13.6, 4.8, -6.2, COL.metalDark, Enum.Material.Metal)
	S(ctx, 1.9, 1.4, 1.9, -13.6, 6.1, -6.2, Color3.fromRGB(255, 208, 120), Enum.Material.Neon)
	Slight(ctx, -13.6, 6.0, -6.0, Color3.fromRGB(255, 196, 110), 2.0, 20)
	S(ctx, 1.8, 0.16, 2.2, -10.2, 3.5, -6.3, COL.cream)
	S(ctx, 1.4, 0.1, 1.8, -9.8, 3.66, -6.1, COL.red)
	-- Chair.
	S(ctx, 2.5, 0.34, 2.5, -11.5, 1.95, -3.0, COL.blue, Enum.Material.Fabric)
	S(ctx, 2.5, 2.9, 0.36, -11.5, 3.3, -1.85, COL.blue, Enum.Material.Fabric)
	Scyl(ctx, 0.24, 1.8, -12.6, 1.0, -3.0, COL.metalDark, Enum.Material.Metal)
	Scyl(ctx, 0.24, 1.8, -10.4, 1.0, -3.0, COL.metalDark, Enum.Material.Metal)
	Scyl(ctx, 0.24, 1.8, -11.5, 1.0, -2.0, COL.metalDark, Enum.Material.Metal)
	-- Rug, shelf and poster.
	S(ctx, 13, 0.1, 8.5, 0, 0.07, 1.5, Color3.fromRGB(150, 66, 74), Enum.Material.Fabric)
	S(ctx, 10.5, 0.12, 6.2, 0, 0.11, 1.5, Color3.fromRGB(212, 188, 150), Enum.Material.Fabric)
	S(ctx, 0.6, 9.5, 5.5, -19.4, 8.0, -5.5, COL.woodDark, Enum.Material.Wood)
	for i = 0, 3 do
		S(ctx, 0.5, 0.3, 5.0, -19.1, 4.2 + i * 2.3, -5.5, COL.wood)
		for b = 0, 3 do
			local h = 1.2 + ((i + b) % 3) * 0.35
			S(ctx, 0.7, h, 0.55, -19.05, 4.35 + i * 2.3 + h / 2, -7.3 + b * 1.1, ({ COL.red, COL.blue, COL.green, COL.yellow, COL.blue })[b + 1], nil, nil, 0, 0, (b % 2 == 0) and 0.08 or 0)
		end
	end
	Stext(ctx, "DREAM BIG", 13.5, 10.6, -10.36, 6.5, 3.0, Color3.fromRGB(255, 208, 120), Color3.fromRGB(44, 58, 96))
	S(ctx, 5.0, 0.4, 0.7, 13.5, 12.2, -10.2, COL.woodDark)
end

SETS.forest = function(ctx)
	S(ctx, 140, 0.6, 120, 0, -0.3, 4, COL.grassDark)
	for i = 0, 5 do
		S(ctx, 9.5, 0.14, 4.2, -28 + i * 11.5, 0.07, 2 + ((i % 2) * 1.2), COL.grass)
	end
	-- Winding trail.
	for i = 0, 6 do
		S(ctx, 4.6, 0.08, 5.6, math.sin(i * 0.8) * 4.2, 0.05 + i * 0.002, -11 + i * 4.0, Color3.fromRGB(122, 104, 76))
	end
	-- Big low moon and a hill silhouette.
	Sball(ctx, 18, 12, 24, -62, Color3.fromRGB(226, 228, 206), Enum.Material.Neon)
	Sball(ctx, 70, -25, 3, -56, Color3.fromRGB(30, 54, 44))
	Sball(ctx, 62, 24, 2, -54, Color3.fromRGB(28, 50, 42))
	-- Tree line at the back and sides.
	local trees = {
		{ -24, -17, 1.7 }, { -15, -21, 1.9 }, { -6, -19, 1.6 }, { 4, -22, 2.0 }, { 13, -18, 1.7 },
		{ 23, -21, 1.9 }, { -19, -7, 1.4 }, { 20, -6, 1.5 }, { -27, -2, 1.6 }, { 28, -3, 1.7 },
	}
	for i, t in ipairs(trees) do
		Stree(ctx, t[1], t[2], t[3], i % 2 == 0 and COL.leaf or COL.leaf2)
	end
	-- Undergrowth, rocks, mushrooms and a fallen log.
	for i = 0, 9 do
		local x = -22 + i * 4.9
		local z = -13 + (i % 3) * 3.8
		if math.abs(x) > 4.5 or z < -9 then
			Sball(ctx, 2.2 + (i % 3) * 0.6, x, 0.9, z, i % 2 == 0 and COL.leaf or COL.leaf2)
		end
	end
	Sball(ctx, 3.8, -10.5, 1.2, -3.5, COL.stone)
	Sball(ctx, 2.7, -8.6, 0.9, -4.4, COL.stone)
	Sball(ctx, 3.2, 11.5, 1.0, -4.5, COL.stoneDark)
	Scyl(ctx, 1.7, 7.5, 7.2, 0.85, 1.8, COL.bark, Enum.Material.Wood)
	Scyl(ctx, 1.4, 0.3, 7.2, 0.85, 5.55, Color3.fromRGB(176, 140, 96), Enum.Material.Wood)
	for i = 0, 4 do
		local mx = -5.5 + i * 1.3
		Scyl(ctx, 0.2, 0.7, mx, 0.36, 1.6 + (i % 2) * 0.5, COL.cream)
		Sball(ctx, 0.95, mx, 0.86, 1.6 + (i % 2) * 0.5, i % 2 == 0 and COL.red or COL.orange)
	end
	-- Fireflies.
	for i = 0, 8 do
		local fx = -14 + (i * 3.7) % 28
		local fz = -8 + (i * 2.9) % 12
		Slight(ctx, fx, 2.2 + (i % 4) * 1.1, fz, Color3.fromRGB(214, 255, 120), 1.6, 9)
	end
	-- Campfire off to one side.
	Scyl(ctx, 2.6, 0.3, -13.5, 0.2, 0.5, COL.stoneDark)
	for i = 0, 3 do
		local a = i / 4 * TAU + 0.4
		S(ctx, 0.36, 1.4, 0.36, -13.5 + math.cos(a) * 0.6, 0.8, 0.5 + math.sin(a) * 0.6, COL.bark, Enum.Material.Wood, nil, 0.4, a, 0)
	end
	Slight(ctx, -13.5, 1.6, 0.5, COL.fire, 2.6, 18)
	Sball(ctx, 0.9, -13.5, 1.45, 0.5, COL.fire, Enum.Material.Neon)
end

SETS.cabin = function(ctx)
	room(ctx, COL.wood, Enum.Material.WoodPlanks, Color3.fromRGB(96, 66, 44), Enum.Material.WoodPlanks, { h = 15, d = -11, ceiling = true, ceilColor = COL.woodDark })
	for i = -4, 4 do
		S(ctx, 0.22, 28, 0.2, i * 4.6, 13.5, -10.38, COL.woodDark, Enum.Material.Wood)
	end
	S(ctx, 40, 0.6, 0.6, 0, 14.1, -5, COL.woodDark, Enum.Material.Wood)
	-- Stone fireplace on the left.
	S(ctx, 9.5, 10.5, 3.6, -13.0, 5.25, -8.0, COL.stone)
	S(ctx, 10.6, 0.7, 4.2, -13.0, 10.75, -8.0, COL.woodDark, Enum.Material.Wood)
	S(ctx, 5.6, 5.2, 0.5, -13.0, 3.0, -6.15, COL.black)
	S(ctx, 4.6, 0.5, 0.8, -13.0, 0.6, -5.8, COL.stoneDark)
	for i = 0, 2 do
		S(ctx, 0.6, 2.6, 0.6, -14.2 + i * 1.2, 1.9, -5.8, COL.bark, Enum.Material.Wood, nil, 0.3, i, 0.5)
		Sball(ctx, 1.2 + (i % 2) * 0.5, -14.2 + i * 1.2, 3.4 + (i % 2) * 0.4, -5.8, i == 1 and COL.yellow or COL.fire, Enum.Material.Neon)
	end
	Slight(ctx, -13.0, 3.6, -5.0, Color3.fromRGB(255, 150, 70), 3.2, 26)
	-- Snowy window on the right.
	S(ctx, 7.6, 6.4, 0.26, 11.5, 9.0, -10.34, COL.woodDark, Enum.Material.Wood)
	S(ctx, 6.4, 5.2, 0.32, 11.5, 9.0, -10.28, Color3.fromRGB(150, 190, 224), Enum.Material.Glass)
	S(ctx, 0.3, 5.2, 0.4, 11.5, 9.0, -10.24, COL.woodDark)
	S(ctx, 6.4, 0.3, 0.4, 11.5, 9.0, -10.24, COL.woodDark)
	for i = 0, 5 do
		Sball(ctx, 0.34, 8.9 + (i * 1.3) % 5.2, 7.0 + (i * 1.9) % 3.8, -10.08, COL.white, Enum.Material.Neon)
	end
	-- Log sofa facing the fire, rug, coffee table.
	for i = 0, 1 do
		Scyl(ctx, 1.7, 9.0, 5.5, 1.25 + i * 0.2, 1.5 + i * 1.4, COL.woodLight, Enum.Material.Wood)
	end
	S(ctx, 8.6, 1.5, 1.8, 5.5, 3.3, 0.6, Color3.fromRGB(150, 58, 52), Enum.Material.Fabric)
	S(ctx, 8.6, 1.2, 1.4, 5.5, 3.1, 2.3, Color3.fromRGB(138, 50, 46), Enum.Material.Fabric)
	S(ctx, 12, 0.12, 8.5, 0, 0.08, 1.2, Color3.fromRGB(156, 92, 64), Enum.Material.Fabric)
	S(ctx, 8.2, 0.14, 5.2, 0, 0.12, 1.2, Color3.fromRGB(200, 148, 96), Enum.Material.Fabric)
	S(ctx, 4.6, 0.36, 2.8, -2.5, 2.1, 0.8, COL.woodLight, Enum.Material.Wood)
	for _, dx in ipairs({ -1.7, 1.7 }) do
		S(ctx, 0.3, 1.9, 0.3, -2.5 + dx, 1.0, 0.8 - 1.0, COL.woodDark, Enum.Material.Wood)
		S(ctx, 0.3, 1.9, 0.3, -2.5 + dx, 1.0, 0.8 + 1.0, COL.woodDark, Enum.Material.Wood)
	end
	Scyl(ctx, 0.9, 1.0, -3.2, 2.75, 0.8, COL.cream)
	Scyl(ctx, 1.5, 0.2, 2.3, 2.35, 1.0, COL.woodDark)
	-- Hanging lantern and doorway to the back.
	S(ctx, 0.14, 4.2, 0.14, 0, 12.9, 2.5, COL.metalDark, Enum.Material.Metal)
	S(ctx, 1.4, 1.8, 1.4, 0, 10.4, 2.5, Color3.fromRGB(255, 200, 110), Enum.Material.Neon)
	Slight(ctx, 0, 10.2, 2.5, Color3.fromRGB(255, 190, 100), 2.4, 26)
	S(ctx, 5.4, 8.4, 0.4, 14.5, 4.2, -10.3, COL.woodDark, Enum.Material.Wood)
	S(ctx, 4.6, 7.8, 0.34, 14.5, 4.0, -10.2, Color3.fromRGB(58, 40, 28), Enum.Material.Wood)
	Sball(ctx, 0.3, 16.4, 4.2, -9.98, COL.gold, Enum.Material.Metal)
end

SETS.hospital = function(ctx)
	room(ctx, Color3.fromRGB(196, 212, 208), Enum.Material.SmoothPlastic, Color3.fromRGB(206, 224, 216), Enum.Material.SmoothPlastic, { h = 15, d = -11, ceiling = true, ceilColor = Color3.fromRGB(236, 240, 238) })
	S(ctx, 40, 2.2, 0.14, 0, 1.1, -10.42, Color3.fromRGB(150, 186, 176))
	-- Hospital bed on the right.
	S(ctx, 7.8, 0.8, 11.5, 8.5, 2.0, -3.5, COL.metal, Enum.Material.Metal)
	S(ctx, 7.2, 1.0, 10.8, 8.5, 2.8, -3.5, COL.cream, Enum.Material.Fabric)
	S(ctx, 6.4, 0.5, 5.4, 8.9, 3.45, -0.8, Color3.fromRGB(136, 178, 206), Enum.Material.Fabric)
	S(ctx, 4.6, 0.7, 2.8, 8.4, 3.55, -7.2, COL.white, Enum.Material.Fabric)
	S(ctx, 8.2, 4.6, 0.5, 8.5, 3.8, -9.1, COL.metal, Enum.Material.Metal)
	S(ctx, 8.2, 3.6, 0.5, 8.5, 3.3, 2.1, COL.metal, Enum.Material.Metal)
	S(ctx, 0.18, 1.2, 9.0, 4.5, 4.2, -3.5, COL.metal, Enum.Material.Metal)
	S(ctx, 0.18, 1.2, 9.0, 12.5, 4.2, -3.5, COL.metal, Enum.Material.Metal)
	for _, z in ipairs({ -8.4, 1.4 }) do
		for _, x in ipairs({ 5.2, 11.8 }) do
			Sball(ctx, 0.9, x, 1.1, z, COL.black, Enum.Material.Rubber)
		end
	end
	-- IV stand with a glowing drip bag.
	Scyl(ctx, 0.22, 8.2, 2.4, 4.1, -6.6, COL.metal, Enum.Material.Metal)
	Scyl(ctx, 2.2, 0.3, 2.4, 0.15, -6.6, COL.metalDark, Enum.Material.Metal)
	S(ctx, 1.6, 0.16, 0.3, 2.4, 8.15, -6.6, COL.metal, Enum.Material.Metal)
	S(ctx, 1.1, 1.7, 0.5, 1.8, 7.1, -6.5, Color3.fromRGB(180, 226, 236), Enum.Material.Neon)
	Sball(ctx, 0.24, 1.8, 5.9, -6.5, COL.glow, Enum.Material.Neon)
	Slight(ctx, 1.8, 7.0, -6.4, Color3.fromRGB(150, 220, 230), 1.2, 12)
	-- Heart monitor on a cart by the left wall.
	S(ctx, 4.6, 3.4, 2.4, -12.5, 1.9, -5.5, COL.metalDark, Enum.Material.Metal)
	S(ctx, 4.8, 0.24, 2.6, -12.5, 3.7, -5.5, COL.metal, Enum.Material.Metal)
	S(ctx, 4.0, 2.8, 0.3, -12.5, 5.5, -6.6, COL.black)
	-- Heartbeat trace made of glowing blocks.
	for i = 0, 8 do
		local h = (i == 3 or i == 5) and 1.6 or ((i == 4) and 0.5 or 0.14)
		local y = 5.5 + ((i == 3 or i == 5) and 0.4 or 0)
		S(ctx, 0.34, h, 0.14, -14.0 + i * 0.42, y, -6.4, Color3.fromRGB(90, 240, 150), Enum.Material.Neon, nil, 0, 0, 0)
	end
	S(ctx, 3.6, 0.6, 0.16, -12.5, 4.4, -6.4, Color3.fromRGB(90, 240, 150), Enum.Material.Neon)
	-- Back wall: privacy curtain, red cross sign, door.
	for i = 0, 5 do
		S(ctx, 1.9, 8.6, 0.4, -2.6 + i * 1.7, 6.6, -10.2 + (i % 2) * 0.12, i % 2 == 0 and Color3.fromRGB(168, 206, 214) or Color3.fromRGB(190, 224, 228), Enum.Material.Fabric)
	end
	S(ctx, 11.2, 0.3, 0.34, 1.65, 11.0, -10.1, COL.metal, Enum.Material.Metal)
	S(ctx, 3.4, 1.0, 0.3, 12.5, 12.2, -10.34, COL.white)
	S(ctx, 1.0, 3.2, 0.34, 12.5, 12.2, -10.3, COL.red)
	S(ctx, 3.0, 3.4, 0.3, 15.5, 8.0, -10.34, COL.white)
	S(ctx, 2.4, 3.0, 0.36, 15.5, 7.8, -10.28, Color3.fromRGB(150, 190, 200), Enum.Material.Glass)
	S(ctx, 5.4, 8.0, 0.4, 15.3, 4.0, -10.34, COL.cream)
	S(ctx, 4.8, 7.4, 0.36, 15.3, 4.0, -10.26, Color3.fromRGB(140, 176, 172))
	Sball(ctx, 0.3, 14.0, 4.0, -10.06, COL.metal, Enum.Material.Metal)
	-- Cabinet, floor stripe, ceiling lights.
	S(ctx, 5.2, 6.4, 2.2, -16.0, 3.2, -8.6, COL.cream)
	S(ctx, 5.4, 0.3, 2.4, -16.0, 6.5, -8.6, COL.concrete)
	for i = 0, 2 do
		S(ctx, 4.6, 0.1, 0.12, -16.0, 2.2 + i * 1.7, -7.46, COL.concrete)
	end
	S(ctx, 6.5, 0.05, 46, 0, 0.04, 0, Color3.fromRGB(150, 200, 190))
	for _, z in ipairs({ -5, 3, 11 }) do
		S(ctx, 10, 0.16, 1.3, -6, 14.8, z, COL.white, Enum.Material.Neon)
		S(ctx, 10, 0.16, 1.3, 8, 14.8, z, COL.white, Enum.Material.Neon)
		Slight(ctx, 0, 13.6, z, Color3.fromRGB(220, 240, 238), 1.6, 26)
	end
end

SETS.diner = function(ctx)
	room(ctx, COL.creamDark, Enum.Material.SmoothPlastic, Color3.fromRGB(170, 62, 56), Enum.Material.SmoothPlastic, { h = 15, d = -11, ceiling = true, ceilColor = Color3.fromRGB(60, 46, 48) })
	-- Black and cream checkerboard floor.
	for ix = -4, 4 do
		for iz = -4, 5 do
			if (ix + iz) % 2 == 0 then
				S(ctx, 4.0, 0.04, 4.0, ix * 4.0 + 1, 0.03, iz * 4.0 - 0.5, Color3.fromRGB(44, 42, 48), Enum.Material.SmoothPlastic)
			end
		end
	end
	-- Back wall: big window to the night street, neon sign, menu board.
	S(ctx, 16, 8.4, 0.3, -4.5, 7.2, -10.34, COL.metalDark, Enum.Material.Metal)
	S(ctx, 7.4, 6.8, 0.34, -8.9, 7.2, -10.26, Color3.fromRGB(28, 40, 74), Enum.Material.SmoothPlastic)
	S(ctx, 7.4, 6.8, 0.34, -0.1, 7.2, -10.26, Color3.fromRGB(28, 40, 74), Enum.Material.SmoothPlastic)
	Sball(ctx, 1.4, -9.6, 9.2, -10.04, Color3.fromRGB(250, 238, 190), Enum.Material.Neon)
	for i = 0, 7 do
		Sball(ctx, 0.26, -11.2 + (i * 1.9) % 5.2, 5.2 + (i * 1.3) % 3.6, -10.05, COL.white, Enum.Material.Neon)
	end
	S(ctx, 0.4, 8.4, 0.44, -4.5, 7.2, -10.24, COL.metalDark)
	S(ctx, 16.4, 0.4, 0.44, -4.5, 4.6, -10.24, COL.metalDark)
	Stext(ctx, "DINER", 11, 11.6, -10.28, 12, 3.2, Color3.fromRGB(255, 96, 86), Color3.fromRGB(34, 26, 30))
	S(ctx, 13.4, 0.22, 0.4, 11, 13.4, -10.26, Color3.fromRGB(90, 220, 255), Enum.Material.Neon)
	S(ctx, 13.4, 0.22, 0.4, 11, 9.8, -10.26, Color3.fromRGB(90, 220, 255), Enum.Material.Neon)
	Stext(ctx, "BURGERS · SHAKES · PIE", 11, 7.2, -10.28, 12, 2.0, Color3.fromRGB(60, 40, 30), COL.cream)
	-- Counter along the right with stools.
	S(ctx, 5.2, 3.4, 26, 12.5, 1.7, -1.0, Color3.fromRGB(88, 54, 42), Enum.Material.Wood)
	S(ctx, 6.0, 0.42, 27, 12.2, 3.6, -1.0, COL.cream)
	S(ctx, 6.1, 0.26, 27.1, 12.2, 3.34, -1.0, Color3.fromRGB(230, 90, 80), Enum.Material.Neon)
	for i = 0, 4 do
		local z = -9.5 + i * 4.0
		Scyl(ctx, 1.8, 0.4, 6.6, 2.6, z, Color3.fromRGB(210, 60, 56), Enum.Material.SmoothPlastic)
		Scyl(ctx, 0.26, 2.5, 6.6, 1.3, z, COL.metal, Enum.Material.Metal)
		Scyl(ctx, 1.3, 0.2, 6.6, 0.1, z, COL.metalDark, Enum.Material.Metal)
	end
	-- Pie case and milkshake cups on the counter.
	S(ctx, 2.4, 3.0, 4.8, 11.6, 5.3, -7.8, Color3.fromRGB(160, 220, 240), Enum.Material.Glass)
	for i = 0, 2 do
		Scyl(ctx, 1.6, 0.5, 11.6, 4.1 + i * 0.85, -9.0 + i * 1.2, i == 1 and Color3.fromRGB(250, 206, 100) or Color3.fromRGB(190, 96, 70))
	end
	for i = 0, 3 do
		Scyl(ctx, 0.7, 1.0, 11.4, 4.35, 3.0 - i * 1.2, i % 2 == 0 and COL.pink or COL.glass)
		Scyl(ctx, 0.1, 0.9, 11.4, 5.2, 3.0 - i * 1.2, COL.red)
	end
	-- Booths along the left wall.
	for b = 0, 1 do
		local z = -6.0 + b * 9.5
		S(ctx, 8.4, 0.7, 2.4, -13.0, 2.3, z - 2.2, Color3.fromRGB(176, 56, 52), Enum.Material.Fabric)
		S(ctx, 8.4, 3.2, 0.6, -13.0, 4.1, z - 3.5, Color3.fromRGB(164, 48, 46), Enum.Material.Fabric)
		S(ctx, 8.4, 0.7, 2.4, -13.0, 2.3, z + 2.2, Color3.fromRGB(176, 56, 52), Enum.Material.Fabric)
		S(ctx, 8.4, 3.2, 0.6, -13.0, 4.1, z + 3.5, Color3.fromRGB(164, 48, 46), Enum.Material.Fabric)
		S(ctx, 8.8, 0.3, 3.4, -13.0, 3.35, z, COL.cream)
		Scyl(ctx, 0.36, 2.4, -13.0, 1.7, z, COL.metal, Enum.Material.Metal)
		Scyl(ctx, 1.6, 0.14, -13.0, 0.1, z, COL.metalDark, Enum.Material.Metal)
		Scyl(ctx, 0.5, 0.8, -14.0, 3.9, z, COL.red)
		Scyl(ctx, 0.16, 1.0, -14.0, 4.8, z, COL.cream)
	end
	-- Jukebox in the back-left corner.
	S(ctx, 3.2, 5.2, 2.2, 16.4, 2.6, 8.0, Color3.fromRGB(130, 74, 44), Enum.Material.Wood)
	Sball(ctx, 3.6, 16.4, 5.4, 8.0, Color3.fromRGB(255, 190, 90), Enum.Material.Neon)
	S(ctx, 1.6, 2.4, 0.4, 16.4, 3.0, 9.14, Color3.fromRGB(255, 96, 86), Enum.Material.Neon)
	-- Pendant lamps over the counter and center.
	for i = 0, 3 do
		local z = -8 + i * 5.5
		S(ctx, 0.12, 4.0, 0.12, 7.0, 13.0, z, COL.metalDark)
		Sball(ctx, 1.6, 7.0, 10.8, z, Color3.fromRGB(255, 206, 120), Enum.Material.Neon)
		Slight(ctx, 7.0, 10.2, z, Color3.fromRGB(255, 196, 110), 1.8, 20)
	end
	for _, z in ipairs({ -5, 4 }) do
		Sball(ctx, 1.5, -3.5, 11.6, z, Color3.fromRGB(255, 214, 150), Enum.Material.Neon)
		Slight(ctx, -3.5, 11.0, z, Color3.fromRGB(255, 204, 130), 1.8, 22)
	end
end

SETS.kitchen = function(ctx)
	room(ctx, Color3.fromRGB(222, 214, 196), Enum.Material.SmoothPlastic, Color3.fromRGB(236, 224, 190), Enum.Material.SmoothPlastic, { h = 15, d = -11, ceiling = true, ceilColor = COL.cream })
	-- Backsplash tiles.
	for i = 0, 9 do
		S(ctx, 3.9, 3.6, 0.12, -18 + i * 4.0, 5.4, -10.42, i % 2 == 0 and Color3.fromRGB(196, 224, 218) or Color3.fromRGB(222, 238, 232))
	end
	-- Lower cabinets and counter along the back wall.
	S(ctx, 36, 3.2, 3.0, 0, 1.6, -9.0, Color3.fromRGB(250, 244, 230))
	S(ctx, 37, 0.42, 3.6, 0, 3.4, -8.8, Color3.fromRGB(64, 66, 78), Enum.Material.Granite)
	for i = 0, 5 do
		local x = -15 + i * 6.0
		S(ctx, 5.4, 2.6, 0.14, x, 1.7, -7.42, i % 2 == 0 and Color3.fromRGB(232, 224, 206) or Color3.fromRGB(214, 204, 186))
		S(ctx, 0.16, 0.9, 0.2, x + (i % 2 == 0 and 2.2 or -2.2), 2.2, -7.3, COL.metal, Enum.Material.Metal)
	end
	-- Sink under a sunny window.
	S(ctx, 8.0, 6.0, 0.26, 0, 7.8, -10.36, COL.woodDark, Enum.Material.Wood)
	S(ctx, 6.8, 4.8, 0.32, 0, 7.8, -10.28, Color3.fromRGB(170, 214, 244), Enum.Material.Glass)
	S(ctx, 0.28, 4.8, 0.4, 0, 7.8, -10.24, COL.woodDark)
	S(ctx, 6.8, 0.28, 0.4, 0, 7.8, -10.24, COL.woodDark)
	Sball(ctx, 1.8, 1.6, 8.9, -10.02, Color3.fromRGB(255, 240, 180), Enum.Material.Neon)
	S(ctx, 5.6, 0.24, 2.0, 0, 3.52, -9.0, COL.metal, Enum.Material.Metal)
	S(ctx, 4.6, 0.6, 1.3, 0, 3.42, -9.0, COL.metalDark, Enum.Material.Metal)
	Scyl(ctx, 0.24, 1.8, 0, 4.2, -9.9, COL.metal, Enum.Material.Metal)
	S(ctx, 0.24, 0.24, 1.1, 0, 5.05, -9.5, COL.metal, Enum.Material.Metal)
	-- Stove and oven to the left; pots and kettle.
	S(ctx, 8.4, 3.3, 3.0, -10.5, 1.65, -9.0, COL.metalDark, Enum.Material.Metal)
	S(ctx, 8.6, 0.2, 3.2, -10.5, 3.5, -8.8, COL.black)
	S(ctx, 6.6, 2.1, 0.18, -10.5, 1.75, -7.42, Color3.fromRGB(40, 42, 50), Enum.Material.Glass)
	S(ctx, 7.2, 0.26, 0.3, -10.5, 3.0, -7.36, COL.metal, Enum.Material.Metal)
	for i = 0, 2 do
		Sball(ctx, 0.34, -13.2 + i * 2.7, 3.1, -7.36, COL.black)
	end
	for _, bx in ipairs({ -12.6, -8.4 }) do
		Scyl(ctx, 2.1, 1.1, bx, 4.15, -8.8, COL.metal, Enum.Material.Metal)
		Scyl(ctx, 2.24, 0.18, bx, 4.78, -8.8, COL.metalDark, Enum.Material.Metal)
		Sball(ctx, 0.44, bx, 5.0, -8.8, COL.black)
	end
	S(ctx, 4.4, 0.26, 0.26, -10.5, 5.2, -9.5, COL.metalDark, Enum.Material.Metal)
	for i = 0, 2 do
		Scyl(ctx, 1.5 + (i % 2) * 0.4, 0.2, -12.2 + i * 1.7, 4.1 - i * 0.15, -9.5, i == 1 and COL.red or COL.metal, Enum.Material.Metal)
	end
	-- Fridge on the right with magnets and notes.
	S(ctx, 6.4, 11.5, 3.4, 14.4, 5.75, -8.6, Color3.fromRGB(214, 222, 228), Enum.Material.Metal)
	S(ctx, 6.46, 0.2, 3.5, 14.4, 6.2, -8.6, COL.metalDark, Enum.Material.Metal)
	S(ctx, 0.24, 3.2, 0.3, 11.9, 8.5, -6.8, COL.metalDark, Enum.Material.Metal)
	S(ctx, 0.24, 1.8, 0.3, 11.9, 4.2, -6.8, COL.metalDark, Enum.Material.Metal)
	S(ctx, 1.5, 1.9, 0.1, 13.2, 8.2, -6.84, COL.cream)
	S(ctx, 1.2, 1.2, 0.1, 15.6, 7.2, -6.84, Color3.fromRGB(255, 214, 120))
	Sball(ctx, 0.4, 13.2, 9.15, -6.78, COL.red)
	Sball(ctx, 0.4, 15.6, 7.8, -6.78, COL.blue)
	-- Open shelves above the counter with jars and plates.
	for _, sy in ipairs({ 8.2, 11.0 }) do
		S(ctx, 15.0, 0.3, 1.8, 8.8, sy, -9.6, COL.woodLight, Enum.Material.Wood)
	end
	for i = 0, 5 do
		local x = 2.8 + i * 2.4
		Scyl(ctx, 1.1, 1.5, x, 9.15, -9.6, ({ COL.glass, COL.cream, Color3.fromRGB(230, 150, 90), COL.red })[i % 4 + 1])
		Scyl(ctx, 1.16, 0.16, x, 9.96, -9.6, COL.gold, Enum.Material.Metal)
	end
	for i = 0, 4 do
		Sdisc(ctx, 1.8, 0.2, 2.2 + i * 2.5, 11.3, -9.5, COL.cream)
	end
	-- Pendant lights, clock and center island.
	for _, x in ipairs({ -6, 6 }) do
		S(ctx, 0.12, 3.2, 0.12, x, 13.5, -1.5, COL.metalDark)
		Sball(ctx, 1.7, x, 11.6, -1.5, Color3.fromRGB(255, 214, 150), Enum.Material.Neon)
		Slight(ctx, x, 11.0, -1.5, Color3.fromRGB(255, 210, 150), 1.8, 22)
	end
	Sdisc(ctx, 2.3, 0.24, -14.4, 11.8, -10.36, COL.metalDark, Enum.Material.Metal)
	Sdisc(ctx, 1.9, 0.28, -14.4, 11.8, -10.3, COL.cream)
	S(ctx, 0.12, 0.66, 0.14, -14.15, 12.02, -10.16, COL.black, nil, nil, 0, 0, -0.5)
	S(ctx, 0.1, 0.9, 0.14, -14.62, 11.64, -10.16, COL.black, nil, nil, 0, 0, 1.57)
	S(ctx, 12.0, 0.46, 4.0, 6.0, 3.6, 4.2, COL.cream)
	S(ctx, 11.4, 3.4, 3.4, 6.0, 1.7, 4.2, Color3.fromRGB(84, 122, 142), Enum.Material.Wood)
	Sball(ctx, 1.5, 4.0, 4.35, 3.8, COL.orange)
	Scyl(ctx, 0.9, 1.5, 8.2, 4.6, 4.6, COL.cream)
end

SETS.space = function(ctx)
	-- Station deck: round metal platform on the observation deck.
	Scyl(ctx, 46, 1.4, 0, -0.7, 0, COL.metalDark, Enum.Material.Metal)
	Scyl(ctx, 30, 0.08, 0, 0.03, 0, Color3.fromRGB(48, 54, 72), Enum.Material.Metal)
	Scyl(ctx, 24, 0.1, 0, 0.05, 0, Color3.fromRGB(62, 72, 96), Enum.Material.DiamondPlate)
	for i = 0, 11 do
		local a = i / 12 * TAU
		Sdisc(ctx, 0.5, 0.12, math.cos(a) * 13.2, 0.1, math.sin(a) * 13.2, ctx.accent, Enum.Material.Neon)
	end
	-- Stars: lots of tiny glowing spheres far out.
	for i = 0, 44 do
		local x = -70 + (i * 37.3) % 140
		local y = 5 + (i * 13.7) % 46
		local z = -86 + (i * 7.1) % 26
		Sball(ctx, 0.42 + (i % 4) * 0.2, x, y, z, i % 5 == 0 and ctx.accent or Color3.fromRGB(236, 238, 255), Enum.Material.Neon)
	end
	-- Ringed planet and a smaller moon in the distance.
	Sball(ctx, 30, 22, 25, -78, Color3.fromRGB(196, 122, 86))
	Sball(ctx, 26, 23, 26, -77, Color3.fromRGB(226, 156, 108))
	Sdisc(ctx, 52, 0.5, 22, 25, -78, Color3.fromRGB(230, 202, 156), Enum.Material.Neon)
	Sball(ctx, 10, -26, 34, -80, Color3.fromRGB(136, 178, 214), Enum.Material.Neon)
	Sball(ctx, 3.0, -29, 37, -79, Color3.fromRGB(96, 132, 170))
	-- Viewport frame: pillars and top beam around the observation window.
	S(ctx, 2.2, 26, 2.2, -20, 13, -15, COL.metal, Enum.Material.Metal)
	S(ctx, 2.2, 26, 2.2, 20, 13, -15, COL.metal, Enum.Material.Metal)
	S(ctx, 43, 2.2, 2.2, 0, 26.5, -15, COL.metal, Enum.Material.Metal)
	S(ctx, 43, 0.6, 0.7, 0, 22.6, -14.6, ctx.accent, Enum.Material.Neon)
	for i = -2, 2 do
		S(ctx, 0.28, 24, 0.3, i * 6.5, 13.5, -15.0, COL.metalDark, Enum.Material.Metal)
	end
	-- Railing around the deck edge.
	for i = 0, 16 do
		local a = (i / 16) * math.pi + math.pi * 0.5
		local x = math.cos(a) * 16.5
		local z = math.sin(a) * 12 + 2.0
		if z > -7.5 then
			S(ctx, 0.26, 4.6, 0.26, x, 2.3, z, COL.metal, Enum.Material.Metal)
		end
	end
	-- Science consoles left, center and right.
	for _, cx in ipairs({ -11.5, 0, 11.5 }) do
		S(ctx, 6.4, 4.2, 2.8, cx, 2.1, -8.0, COL.metal, Enum.Material.Metal)
		S(ctx, 6.6, 0.4, 3.2, cx, 4.3, -7.8, COL.metalDark, Enum.Material.Metal)
		S(ctx, 5.4, 2.6, 0.3, cx, 6.0, -8.4, Color3.fromRGB(16, 28, 46), Enum.Material.SmoothPlastic)
		for r = 0, 2 do
			for c = 0, 5 do
				local col = (r + c + math.floor(cx)) % 4
				local color = col == 0 and ctx.accent or (col == 1 and Color3.fromRGB(255, 190, 70) or (col == 2 and Color3.fromRGB(110, 240, 160) or Color3.fromRGB(255, 92, 92)))
				S(ctx, 0.62, 0.3, 0.14, cx - 2.0 + c * 0.8, 6.75 - r * 0.62, -8.2, color, Enum.Material.Neon)
			end
		end
		S(ctx, 5.4, 0.7, 0.14, cx, 4.7, -8.2, ctx.accent, Enum.Material.Neon)
		Slight(ctx, cx, 5.6, -7.4, ctx.accent, 1.4, 15)
	end
	-- Rocket docked to the left and oxygen tanks on the right.
	Scyl(ctx, 3.4, 13, -25, 7.0, -5, COL.cream)
	Sball(ctx, 3.4, -25, 13.4, -5, COL.red)
	Sball(ctx, 3.4, -25, 0.9, -5, COL.fire, Enum.Material.Neon)
	S(ctx, 6.8, 0.6, 0.6, -25, 4.2, -5, COL.red)
	S(ctx, 0.8, 4.2, 4.2, -25, 5.2, -5, COL.red)
	for i = 0, 2 do
		CylY(ctx, 2.2, 5.4, 24.0 + (i % 2) * 2.8, 2.7, -7.0 + i * 1.6, i == 1 and COL.red or COL.metal, Enum.Material.Metal)
		Sball(ctx, 2.2, 24.0 + (i % 2) * 2.8, 5.4, -7.0 + i * 1.6, COL.metal, Enum.Material.Metal)
	end
	-- A glowing holo-table at one side (never in the acting spot).
	Scyl(ctx, 3.6, 2.6, -15, 1.3, 4.5, COL.metalDark, Enum.Material.Metal)
	Sdisc(ctx, 4.4, 0.3, -15, 2.7, 4.5, ctx.accent, Enum.Material.Neon)
	Slight(ctx, -15, 3.4, 4.5, ctx.accent, 2.0, 18)
end

SETS.beach = function(ctx)
	local sand = Color3.fromRGB(224, 202, 152)
	S(ctx, 170, 0.6, 90, 0, -0.3, -20, sand)
	for i = 0, 5 do
		S(ctx, 180, 0.06, 2.4, 0, 0.04, -19 - i * 0.5, Color3.fromRGB(236, 218, 176))
	end
	-- Sea with wave crests and a low sun.
	S(ctx, 190, 0.4, 42, 0, 0.05, -42, COL.water)
	for i = 0, 6 do
		local z = -23 - i * 5.2
		S(ctx, 110 - i * 8, 0.16, 1.0, (i % 2 == 0) and -8 or 8, 0.24, z, Color3.fromRGB(120, 194, 224), Enum.Material.SmoothPlastic)
		S(ctx, 60, 0.14, 0.8, ((i + 1) % 2 == 0) and 14 or -14, 0.26, z - 2.0, Color3.fromRGB(90, 166, 204), Enum.Material.SmoothPlastic)
	end
	Sball(ctx, 16, 20, 20, -72, Color3.fromRGB(255, 176, 96), Enum.Material.Neon)
	Sball(ctx, 22, 20, 21, -73, Color3.fromRGB(255, 150, 80), Enum.Material.Neon)
	for i = 0, 4 do
		Sball(ctx, 5.5 + (i % 2) * 2.0, -34 + i * 17, 24 + (i % 3) * 2.2, -68, Color3.fromRGB(252, 204, 196), Enum.Material.SmoothPlastic)
	end
	-- Palm trees left and right.
	local function palm(x, z, lean, s)
		for j = 0, 4 do
			Scyl(ctx, 1.2 * s - j * 0.08, 2.6 * s, x + lean * j * 0.42, 1.2 * s + j * 2.3 * s, z, j % 2 == 0 and COL.bark or Color3.fromRGB(104, 74, 50), Enum.Material.Wood)
		end
		local topx = x + lean * 4 * 0.42
		local topy = 1.2 * s + 4 * 2.3 * s
		for k = 0, 6 do
			local a = k / 7 * TAU
			local lx = topx + math.cos(a) * 3.1 * s
			local lz = z + math.sin(a) * 3.1 * s
			S(ctx, 5.8 * s, 0.26, 1.5 * s, (topx + lx) / 2, topy - 0.4 * s, (z + lz) / 2, k % 2 == 0 and COL.leaf or COL.leaf2, Enum.Material.SmoothPlastic, nil, CFrame.Angles(0, -a, 0.42))
		end
		Sball(ctx, 0.95 * s, topx + 0.4, topy - 0.6 * s, z + 0.2, Color3.fromRGB(96, 66, 40))
		Sball(ctx, 0.95 * s, topx - 0.4, topy - 0.6 * s, z - 0.2, Color3.fromRGB(96, 66, 40))
	end
	palm(-14.5, -6.0, 1, 1.2)
	palm(15.5, -7.5, -1, 1.3)
	palm(-21, -11, 0.6, 1.0)
	-- Umbrella, towel and cooler on the left.
	Scyl(ctx, 0.22, 8.2, -12.5, 4.1, 2.2, COL.cream)
	for k = 0, 7 do
		local a = k / 8 * TAU
		S(ctx, 3.8, 0.2, 1.6, -12.5 + math.cos(a) * 1.75, 7.4 - 0.28, 2.2 + math.sin(a) * 1.75, k % 2 == 0 and Color3.fromRGB(220, 74, 64) or COL.cream, nil, nil, CFrame.Angles(0, -a, 0.38))
	end
	S(ctx, 11, 0.1, 4.6, -9.2, 0.06, 3.4, Color3.fromRGB(70, 140, 190), Enum.Material.Fabric, nil, CFrame.Angles(0, 0.28, 0))
	S(ctx, 10.4, 0.12, 0.7, -9.2, 0.08, 3.4, COL.cream, Enum.Material.Fabric, nil, CFrame.Angles(0, 0.28, 0))
	S(ctx, 3.6, 2.4, 2.2, 9.0, 1.2, 3.4, Color3.fromRGB(64, 130, 196))
	S(ctx, 3.9, 0.4, 2.5, 9.0, 2.5, 3.4, COL.cream)
	S(ctx, 0.5, 0.5, 0.7, 7.4, 2.1, 4.4, COL.cream)
	-- Surfboard, starfish, shells and rocks.
	S(ctx, 2.1, 7.0, 0.36, 12.6, 3.5, -1.6, Color3.fromRGB(250, 214, 110), nil, nil, -0.16, 0.3, 0.12)
	S(ctx, 0.36, 6.2, 0.4, 12.6, 3.5, -1.56, Color3.fromRGB(226, 84, 72), nil, nil, -0.16, 0.3, 0.12)
	for k = 0, 4 do
		local a = k / 5 * TAU
		S(ctx, 1.5, 0.14, 0.42, 7.0 + math.cos(a) * 0.55, 0.14, 6.6 + math.sin(a) * 0.55, COL.orange, nil, nil, 0, -a, 0)
	end
	for i = 0, 5 do
		Sball(ctx, 1.3 + (i % 3) * 0.6, -17 - i * 2.2, 0.4, -10 - (i % 2) * 2, i % 2 == 0 and COL.stone or COL.stoneDark)
	end
	Sball(ctx, 0.8, -5.8, 0.2, 6.0, COL.cream)
	Sball(ctx, 0.56, 4.2, 0.16, 7.2, Color3.fromRGB(240, 176, 176))
	Sball(ctx, 0.46, -2.2, 0.14, 4.5, COL.cream)
	-- Pier in the distance on the right.
	for i = 0, 7 do
		S(ctx, 0.4, 4.6, 0.4, 19 + i * 1.6, 2.2, -22 - i * 1.2, COL.woodDark, Enum.Material.Wood)
	end
	S(ctx, 3.2, 0.3, 13, 24.6, 4.4, -26.2, COL.wood, Enum.Material.Wood, nil, CFrame.Angles(0, 0.64, 0))
end

SETS.basement = function(ctx)
	room(ctx, COL.concreteDark, Enum.Material.Concrete, Color3.fromRGB(66, 68, 80), Enum.Material.Concrete, { h = 15, d = -11, ceiling = true, ceilColor = COL.concreteDark })
	for i = 0, 7 do
		S(ctx, 0.16, 28, 0.16, -17 + i * 5, 13, -10.38, Color3.fromRGB(52, 54, 64))
	end
	-- Wooden posts and ceiling beams.
	for _, x in ipairs({ -12.5, 0.5, 13.0 }) do
		S(ctx, 0.9, 15.4, 0.9, x, 7.7, 2.5, COL.bark, Enum.Material.Wood)
		S(ctx, 1.4, 0.5, 1.4, x, 14.6, 2.5, COL.woodDark, Enum.Material.Wood)
		S(ctx, 1.4, 0.5, 1.4, x, 0.25, 2.5, COL.woodDark, Enum.Material.Wood)
	end
	S(ctx, 39, 0.7, 0.8, 0, 14.3, -5.5, COL.woodDark, Enum.Material.Wood)
	S(ctx, 39, 0.7, 0.8, 0, 14.3, 2.5, COL.woodDark, Enum.Material.Wood)
	-- Old furnace on the left with embers.
	S(ctx, 7.0, 8.2, 4.6, -13.5, 4.1, -6.5, COL.metalDark, Enum.Material.Metal)
	S(ctx, 7.4, 0.5, 5.0, -13.5, 8.3, -6.5, COL.metal, Enum.Material.Metal)
	S(ctx, 3.2, 2.8, 0.5, -13.5, 2.8, -4.1, COL.black)
	Sball(ctx, 1.0, -14.2, 2.2, -3.9, Color3.fromRGB(255, 110, 50), Enum.Material.Neon)
	Sball(ctx, 0.8, -12.9, 2.0, -3.9, Color3.fromRGB(255, 160, 60), Enum.Material.Neon)
	Slight(ctx, -13.5, 3.4, -3.0, Color3.fromRGB(255, 120, 56), 2.4, 20)
	Scyl(ctx, 1.3, 10, -15.5, 11.0, -7.4, COL.metalDark, Enum.Material.Metal)
	Scyl(ctx, 1.3, 10, -11.4, 11.0, -7.4, COL.metalDark, Enum.Material.Metal)
	-- Shelving with jars and boxes on the right.
	for _, sy in ipairs({ 3.2, 6.6, 10.0 }) do
		S(ctx, 9.6, 0.36, 2.4, 13.0, sy, -9.5, COL.wood, Enum.Material.Wood)
		S(ctx, 0.4, 12.0, 2.0, 8.3, 6.0, -9.5, COL.woodDark, Enum.Material.Wood)
		S(ctx, 0.4, 12.0, 2.0, 17.7, 6.0, -9.5, COL.woodDark, Enum.Material.Wood)
	end
	for i = 0, 7 do
		local x = 9.5 + (i % 4) * 2.3
		local sy = ({ 3.2, 6.6, 10.0 })[math.floor(i / 4) + 1]
		if i % 3 == 0 then
			S(ctx, 1.7, 1.5, 1.7, x, sy + 0.94, -9.5, Color3.fromRGB(170, 130, 86), Enum.Material.Cardboard)
		else
			CylY(ctx, 1.2, 1.7, x, sy + 1.05, -9.5, i % 2 == 0 and Color3.fromRGB(160, 190, 200) or Color3.fromRGB(190, 170, 130), Enum.Material.Glass)
			Sball(ctx, 0.5, x, sy + 1.2, -9.5, (i % 2 == 0) and Color3.fromRGB(214, 190, 120) or Color3.fromRGB(130, 190, 130))
		end
	end
	-- Wooden stairs climbing the back wall on the far right.
	for i = 0, 8 do
		S(ctx, 6.0, 0.55, 1.5, -10.5 + i * 0.9, 0.4 + i * 1.35, -9.8, COL.wood, Enum.Material.Wood)
		S(ctx, 0.26, 13.5, 0.26, -13.5 + i * 0.9, 6.0, -9.1, COL.woodDark, Enum.Material.Wood, nil, CFrame.Angles(0, 0, -0.96))
	end
	S(ctx, 5.6, 0.4, 3.0, -1.0, 12.6, -9.6, COL.woodDark, Enum.Material.Wood)
	-- Hanging bulb with a cone shade, swinging over the middle.
	S(ctx, 0.14, 4.6, 0.14, 2.2, 12.8, 0.5, COL.black)
	S(ctx, 3.0, 1.4, 3.0, 2.2, 10.6, 0.5, COL.metalDark, Enum.Material.Metal)
	Sball(ctx, 1.2, 2.2, 9.7, 0.5, Color3.fromRGB(255, 222, 150), Enum.Material.Neon)
	Slight(ctx, 2.2, 9.4, 0.5, Color3.fromRGB(255, 206, 130), 2.4, 30)
	-- Crates, trunk, pipes and a puddle.
	S(ctx, 4.2, 3.4, 3.4, 7.5, 1.7, 3.0, Color3.fromRGB(150, 110, 70), Enum.Material.Cardboard)
	S(ctx, 4.4, 0.3, 3.6, 7.5, 3.55, 3.0, Color3.fromRGB(190, 150, 96))
	S(ctx, 3.4, 2.8, 3.0, 10.8, 1.4, 1.4, Color3.fromRGB(128, 92, 58), Enum.Material.Cardboard)
	S(ctx, 5.2, 2.4, 3.0, -7.0, 1.2, 5.0, Color3.fromRGB(90, 60, 40), Enum.Material.Wood)
	for _, bx in ipairs({ -9.2, -4.8 }) do
		S(ctx, 0.5, 2.7, 3.2, bx, 1.35, 5.0, COL.gold, Enum.Material.Metal)
	end
	S(ctx, 0.8, 0.8, 0.3, -7.0, 2.0, 6.55, COL.gold, Enum.Material.Metal)
	for _, py in ipairs({ 13.4, 12.7 }) do
		Scyl(ctx, 0.5, 39, 0, py, -10.2, COL.metal, Enum.Material.Metal)
	end
	Sdisc(ctx, 9.5, 0.06, -3.5, 0.07, 3.5, Color3.fromRGB(50, 66, 86), Enum.Material.Glass)
end

SETS.attic = function(ctx)
	room(ctx, Color3.fromRGB(136, 100, 66), Enum.Material.WoodPlanks, Color3.fromRGB(120, 92, 68), Enum.Material.WoodPlanks, { h = 16, d = -11, ceiling = false })
	-- Gable back wall and sloped roof planes.
	for i = 0, 7 do
		S(ctx, 40 - i * 4.6, 1.8, 0.8, 0, 17.0 + i * 1.5, -10.9, i % 2 == 0 and Color3.fromRGB(120, 92, 68) or Color3.fromRGB(104, 78, 56), Enum.Material.WoodPlanks)
	end
	S(ctx, 42, 0.5, 34, 0, 20.5, -3.0, COL.woodDark, Enum.Material.Wood, nil, CFrame.Angles(0.62, 0, 0))
	S(ctx, 42, 0.5, 12, 0, 25.2, -9.0, COL.woodDark, Enum.Material.Wood, nil, CFrame.Angles(-0.5, 0, 0))
	for _, x in ipairs({ -15, -5, 5, 15 }) do
		S(ctx, 0.8, 0.9, 30, x, 21.0, -4.0, COL.woodDark, Enum.Material.Wood, nil, CFrame.Angles(0.62, 0, 0))
	end
	S(ctx, 0.9, 0.9, 34, 0, 24.2, -7.0, COL.woodDark, Enum.Material.Wood)
	-- Round window with a bright moon.
	Sdisc(ctx, 6.6, 0.4, 0, 12.4, -10.3, COL.woodDark, Enum.Material.Wood)
	Sdisc(ctx, 5.6, 0.46, 0, 12.4, -10.24, Color3.fromRGB(26, 36, 70))
	Sball(ctx, 2.4, 1.1, 13.4, -10.06, Color3.fromRGB(246, 238, 200), Enum.Material.Neon)
	S(ctx, 0.2, 5.6, 0.5, 0, 12.4, -10.2, COL.woodDark)
	S(ctx, 5.6, 0.2, 0.5, 0, 12.4, -10.2, COL.woodDark)
	for i = 0, 5 do
		Sball(ctx, 0.24, -1.6 + (i * 0.9) % 3.4, 10.6 + (i * 1.3) % 3.4, -10.05, COL.white, Enum.Material.Neon)
	end
	-- Dusty sheet-covered furniture, trunk, boxes, dresser.
	S(ctx, 10.5, 4.2, 5.4, -9.0, 2.1, -4.0, Color3.fromRGB(216, 210, 196), Enum.Material.Fabric)
	S(ctx, 11.0, 1.8, 5.8, -9.0, 4.9, -4.0, Color3.fromRGB(204, 198, 184), Enum.Material.Fabric)
	S(ctx, 3.2, 2.6, 3.6, -9.0, 5.9, -4.2, Color3.fromRGB(220, 214, 200), Enum.Material.Fabric)
	S(ctx, 6.0, 3.6, 0.9, -9.0, 5.4, -1.2, Color3.fromRGB(226, 220, 206), Enum.Material.Fabric)
	S(ctx, 6.6, 3.2, 3.6, 9.5, 1.6, -6.0, Color3.fromRGB(104, 70, 44), Enum.Material.Wood)
	S(ctx, 7.0, 0.4, 4.0, 9.5, 3.4, -6.0, COL.woodDark, Enum.Material.Wood)
	for _, bx in ipairs({ 7.3, 11.7 }) do
		S(ctx, 0.4, 2.8, 3.8, bx, 1.5, -6.0, COL.gold, Enum.Material.Metal)
	end
	S(ctx, 0.9, 0.8, 0.3, 9.5, 2.4, -4.1, COL.gold, Enum.Material.Metal)
	S(ctx, 4.2, 3.2, 3.6, 12.0, 1.6, 1.5, Color3.fromRGB(172, 132, 86), Enum.Material.Cardboard)
	S(ctx, 3.4, 2.6, 3.0, 8.2, 1.3, 3.6, Color3.fromRGB(156, 118, 76), Enum.Material.Cardboard)
	S(ctx, 4.6, 2.2, 3.0, -14.0, 1.1, 3.0, Color3.fromRGB(96, 64, 40), Enum.Material.Wood)
	-- Old dresser with mirror and a rocking chair shape.
	S(ctx, 7.0, 4.6, 2.8, -1.0, 2.3, -9.2, Color3.fromRGB(84, 58, 40), Enum.Material.Wood)
	for i = 0, 2 do
		S(ctx, 6.2, 1.1, 0.16, -1.0, 0.9 + i * 1.35, -7.74, Color3.fromRGB(104, 74, 50), Enum.Material.Wood)
		Sball(ctx, 0.3, -1.0, 0.9 + i * 1.35, -7.62, COL.gold, Enum.Material.Metal)
	end
	S(ctx, 2.4, 1.8, 1.3, -1.0, 5.6, -9.0, Color3.fromRGB(230, 224, 210), Enum.Material.Fabric)
	-- Hanging bulb, dust motes, old rug.
	S(ctx, 0.14, 5.2, 0.14, 2.8, 18.0, 0.5, COL.black)
	Sball(ctx, 1.1, 2.8, 15.3, 0.5, Color3.fromRGB(255, 220, 150), Enum.Material.Neon)
	Slight(ctx, 2.8, 14.8, 0.5, Color3.fromRGB(255, 206, 140), 2.4, 30)
	for i = 0, 12 do
		Sball(ctx, 0.16, -8 + (i * 3.1) % 17, 3.5 + (i * 1.7) % 9, -6 + (i * 2.3) % 12, Color3.fromRGB(255, 232, 190), Enum.Material.Neon)
	end
	S(ctx, 15, 0.1, 9.0, 0, 0.08, 2.5, Color3.fromRGB(138, 62, 66), Enum.Material.Fabric)
	S(ctx, 12.4, 0.12, 6.6, 0, 0.11, 2.5, Color3.fromRGB(202, 162, 116), Enum.Material.Fabric)
end

SETS.void = function(ctx)
	local accent = ctx.accent or COL.neon
	-- Floating stone dais.
	Scyl(ctx, 34, 1.6, 0, -0.8, 0, Color3.fromRGB(44, 42, 62))
	Scyl(ctx, 26, 0.2, 0, 0.06, 0, Color3.fromRGB(64, 60, 88), Enum.Material.Slate)
	Scyl(ctx, 17, 0.14, 0, 0.1, 0, Color3.fromRGB(82, 76, 110), Enum.Material.Slate)
	for i = 0, 13 do
		local a = i / 14 * TAU
		S(ctx, 0.34, 0.1, 2.6, math.cos(a) * 11.2, 0.14, math.sin(a) * 11.2, accent, Enum.Material.Neon, nil, 0, -a, 0)
	end
	-- Giant glowing portal ring behind the acting spot.
	for i = 0, 27 do
		local a = i / 28 * TAU
		Sball(ctx, 1.7, math.cos(a) * 7.4, 8.8 + math.sin(a) * 7.4, -13.5, accent, Enum.Material.Neon)
	end
	Sdisc(ctx, 13.2, 0.4, 0, 8.8, -13.8, Color3.fromRGB(14, 18, 40))
	Sdisc(ctx, 11.0, 0.44, 0, 8.8, -13.7, Color3.fromRGB(34, 44, 92), Enum.Material.Glass)
	Sdisc(ctx, 7.0, 0.48, 0, 8.8, -13.6, accent, Enum.Material.Neon).Transparency = 0.6
	Slight(ctx, 0, 8.8, -11.5, accent, 3.0, 40)
	-- Broken pillars framing the scene.
	for _, px in ipairs({ -13.5, 13.5 }) do
		S(ctx, 4.4, 0.8, 4.4, px, 0.5, -3.5, Color3.fromRGB(56, 52, 82), Enum.Material.Slate)
		S(ctx, 3.4, 7.0, 3.4, px, 4.4, -3.5, Color3.fromRGB(72, 68, 102), Enum.Material.Slate)
		S(ctx, 3.8, 0.7, 3.8, px, 8.1, -3.5, Color3.fromRGB(88, 82, 124), Enum.Material.Slate)
		if px < 0 then
			S(ctx, 3.4, 4.4, 3.4, px, 10.6, -3.5, Color3.fromRGB(72, 68, 102), Enum.Material.Slate)
			S(ctx, 3.9, 0.6, 3.9, px, 13.0, -3.5, Color3.fromRGB(88, 82, 124), Enum.Material.Slate)
			S(ctx, 0.24, 7.0, 0.3, px, 4.4, -1.76, accent, Enum.Material.Neon)
		else
			S(ctx, 3.42, 0.3, 3.42, px, 8.0, -3.5, accent, Enum.Material.Neon)
			S(ctx, 0.24, 4.0, 0.3, px, 2.8, -1.76, accent, Enum.Material.Neon)
		end
	end
	-- Floating shards and islands at different heights.
	local shards = {
		{ -21, 9, -9, 4.5 }, { 22, 12, -10, 5.5 }, { -17, 17, -16, 3.4 }, { 18, 20, -17, 4.2 },
		{ -26, 5, -3, 3.0 }, { 27, 7, -2, 3.6 }, { -6, 22, -22, 4.6 }, { 8, 25, -24, 3.8 },
	}
	for i, sh in ipairs(shards) do
		S(ctx, sh[4], sh[4] * 0.5, sh[4], sh[1], sh[2], sh[3], Color3.fromRGB(58, 54, 86), Enum.Material.Slate, nil, CFrame.Angles(0.3 * i, i * 0.7, 0.2 * i))
		S(ctx, sh[4] * 0.8, 0.2, sh[4] * 0.8, sh[1], sh[2] + sh[4] * 0.3, sh[3], accent, Enum.Material.Neon, nil, CFrame.Angles(0.3 * i, i * 0.7, 0.2 * i))
	end
	for i = 0, 30 do
		local x = -55 + (i * 29.3) % 110
		local y = 4 + (i * 11.7) % 42
		local z = -70 + (i * 5.3) % 34
		Sball(ctx, 0.36 + (i % 4) * 0.22, x, y, z, accent, Enum.Material.Neon)
	end
	for i = 0, 5 do
		Slight(ctx, -14 + i * 5.6, 2.0 + (i % 2) * 2.2, 4.5 - (i % 3) * 2.2, accent, 1.5, 16)
	end
end

-- scene builder + staging ------------------------------------------------------

local ZONE_GAP = 240

local function destroyScene()
	local old = workspace:FindFirstChild(STUDIO_FOLDER)
	if old then
		old:Destroy()
	end
	scene = nil
	sceneToken = sceneToken + 1
end

-- Builds the whole 3D production from a studio plan: one set zone per unique
-- location, a rig per cast member, one prop model per object the shoot needs,
-- and an optional caption preview in StarterGui. Returns the scene table.
local function buildScene(plan)
	destroyScene()
	local folder = make("Folder", { Name = STUDIO_FOLDER }, workspace)
	local scenes = { folder = folder, zones = {}, cast = {}, byName = {}, props = {}, propKeys = {}, propMeta = {}, order = {}, castOrder = {} }
	local castInfo = plan.cast or {}
	for i, member in ipairs(castInfo) do
		local ch = buildRig(member, i, folder)
		scenes.cast[#scenes.cast + 1] = ch
		scenes.byName[ch.name] = ch
		scenes.castOrder[#scenes.castOrder + 1] = ch.name
		scenes.cast[i] = ch
	end
	-- Build zones for every setting the shot list touches (plus street as a
	-- safe fallback when the setting is unknown).
	local used = {}
	for _, shot in ipairs(plan.shots or {}) do
		local key = string.lower(tostring(shot.setting or "street"))
		if not SETS[key] then
			key = "street"
		end
		if not used[key] then
			used[key] = true
			scenes.order[#scenes.order + 1] = key
		end
	end
	if #scenes.order == 0 then
		scenes.order[1] = "street"
		used.street = true
	end
	for _, key in ipairs(scenes.order) do
		local idx = #scenes.zones
		local model = make("Model", { Name = "Set_" .. key }, folder)
		local origin = Vector3.new(idx * ZONE_GAP, 0, 0)
		local accent = moodDef(plan.mood or "mystery").accent
		local ctx = { m = model, o = origin, accent = accent, mood = plan.mood, key = key }
		local ok, err = pcall(SETS[key], ctx)
		if not ok then
			warn(string.format("[SUBANIMATIONS] set '%s' failed: %s", key, tostring(err)))
			pcall(SETS.street, ctx)
		end
		scenes.zones[key] = { model = model, origin = origin, accent = accent, index = idx }
	end
	-- Props are built once and moved into frame for insert shots.
	local propsFolder = make("Model", { Name = "Props" }, folder)
	scenes.propsFolder = propsFolder
	for _, shot in ipairs(plan.shots or {}) do
		local pk = string.lower(tostring(shot.prop or ""))
		if pk ~= "" and not scenes.propKeys[pk] then
			scenes.propKeys[pk] = true
			local pm = buildProp(pk, propsFolder)
			pm:PivotTo(CFrame.new(0, -500, 0))
			-- Remember the geometric centre relative to the prop's pivot so the
			-- insert camera can centre tall objects (doors, mirrors, clocks).
			local bbCF = pm:GetBoundingBox()
			scenes.propMeta[pk] = { cy = bbCF.Position.Y + 500 }
			scenes.props[pk] = pm
		end
	end
	-- Hide every rig until the first frame places them.
	for _, ch in ipairs(scenes.cast) do
		poseCharacter(ch, CFrame.new(0, -500, 0), 0, false, 1)
	end
	-- Caption preview for Build set. It is hidden while recording so the
	-- server-rendered captions are the only subtitles in the final video.
	local oldGui = StarterGui:FindFirstChild("SubAnimationsCaptions")
	if oldGui then
		oldGui:Destroy()
	end
	local gui = make("ScreenGui", { Name = "SubAnimationsCaptions", ResetOnSpawn = false, IgnoreGuiInset = true, Enabled = true }, StarterGui)
	local holder = make("Frame", {
		AnchorPoint = Vector2.new(0.5, 1),
		Position = UDim2.new(0.5, 0, 1, -26),
		Size = UDim2.new(0.84, 0, 0, 62),
		BackgroundTransparency = 1,
	}, gui)
	make("TextLabel", {
		Size = UDim2.fromScale(1, 1),
		BackgroundColor3 = Color3.fromRGB(12, 12, 16),
		BackgroundTransparency = 0.25,
		BorderSizePixel = 0,
		Text = "SUBANIMATIONS · " .. tostring(plan.title or "Your story"),
		TextColor3 = Color3.new(1, 1, 1),
		TextScaled = true,
		Font = Enum.Font.GothamBold,
		TextWrapped = true,
	}, holder)
	corner(holder:FindFirstChildWhichIsA("TextLabel"), 10)
	scenes.gui = gui
	return scenes
end

local function showCaptionPreview(scenes, text)
	if not scenes or not scenes.gui then
		return
	end
	local holder = scenes.gui:FindFirstChildWhichIsA("Frame")
	local lbl = holder and holder:FindFirstChildWhichIsA("TextLabel")
	if lbl and text then
		lbl.Text = tostring(text)
	end
end

-- Turns a direction + body time into concrete staging: which cast are in
-- frame, where they stand, which way they face, whether the speaker talks,
-- where the prop sits, and where the camera is.
local function stageShot(scenes, plan, shot, bodyT, t)
	local intro = tonumber(plan.intro) or 0
	local zone = scenes.zones[string.lower(tostring(shot.setting or "street"))]
	if not zone then
		for _, z in pairs(scenes.zones) do
			zone = z
			break
		end
	end
	if not zone then
		return nil, nil, 0
	end
	local ox, oz = zone.origin.X, zone.origin.Z
	local kind = string.lower(tostring(shot.shot or "wide"))
	local castN = #scenes.cast
	local active = {}
	local seen = {}
	for _, nm in ipairs(shot.cast or {}) do
		if scenes.byName[nm] and not seen[nm] then
			seen[nm] = true
			active[#active + 1] = nm
		end
	end
	local speaker = shot.speaker
	local dialogue = (shot.kind == "dialogue") and speaker and scenes.byName[speaker] ~= nil
	local leadName = nil
	if dialogue then
		leadName = speaker
	else
		local fidx = math.floor(tonumber(shot.focus) or 0)
		if fidx >= 0 and fidx < castN then
			leadName = scenes.cast[fidx + 1].name
		end
	end
	if not leadName and #active > 0 then
		leadName = active[1]
	end
	if leadName then
		-- Make the lead the first actor, keeping at most one partner.
		local rest = {}
		for _, nm in ipairs(active) do
			if nm ~= leadName then
				rest[#rest + 1] = nm
			end
		end
		active = { leadName }
		if #rest > 0 then
			active[2] = rest[1]
		end
	end
	-- Fallbacks so a shot never ends up empty.
	if #active == 0 and castN > 0 then
		active = { scenes.cast[1].name }
		if castN > 1 and kind ~= "close" then
			active[2] = scenes.cast[2].name
		end
	end
	if kind ~= "wide" and kind ~= "low" and #active > 1 then
		active = { active[1] }
	end
	if kind == "insert" and #active == 0 then
		active = {}
	end

	local place = {}
	local propInfo = nil
	local camCF, fov
	if kind == "close" then
		if active[1] then
			place[active[1]] = { x = -0.2, z = 0.3, yaw = math.atan2(-0.2, -10) }
		end
		camCF = CFrame.lookAt(Vector3.new(ox + 0.25, 4.75, oz + 6.5), Vector3.new(ox - 0.15, 4.5, oz + 0.3))
		fov = 40
	elseif kind == "medium" then
		if active[1] then
			place[active[1]] = { x = -1.0, z = 0.3, yaw = math.atan2(-1.0, -10) }
		end
		if active[2] then
			place[active[2]] = { x = 2.7, z = -1.3, yaw = math.atan2(2.7, -10.5) }
		end
		camCF = CFrame.lookAt(Vector3.new(ox + 0.35, 4.4, oz + 8.8), Vector3.new(ox - 0.25, 3.7, oz + 0.3))
		fov = 42
	elseif kind == "low" then
		if active[1] and active[2] then
			place[active[1]] = { x = -1.75, z = 0.3, yaw = math.atan2(-1.75, -11) }
			place[active[2]] = { x = 1.75, z = 0.0, yaw = math.atan2(1.75, -11) }
		elseif active[1] then
			place[active[1]] = { x = 0, z = 0.3, yaw = math.pi }
		end
		camCF = CFrame.lookAt(Vector3.new(ox + 0.9, 1.15, oz + 10.8), Vector3.new(ox, 4.1, oz + 0.2))
		fov = 55
	elseif kind == "insert" then
		if active[1] then
			place[active[1]] = { x = -3.1, z = -1.3, yaw = math.atan2(-3.1, -1.8) }
		end
		if active[2] then
			place[active[2]] = { x = 3.1, z = -1.5, yaw = math.atan2(3.1, -1.6) }
		end
		local pk = string.lower(tostring(shot.prop or ""))
		local pm = scenes.props[pk]
		if pm then
			local meta = scenes.propMeta[pk]
			local cy = (meta and meta.cy) or 1.5
			-- Centre the prop on y = 3.6, the point the insert camera looks at.
			propInfo = { model = pm, x = 0, y = 3.6 - cy, z = 0.5, yaw = 0.35 }
		end
		camCF = CFrame.lookAt(Vector3.new(ox, 3.7, oz + 7.6), Vector3.new(ox, 3.6, oz + 0.5))
		fov = 42
	else
		-- wide
		if active[1] and active[2] then
			place[active[1]] = { x = -1.75, z = 0.25, yaw = math.atan2(-1.75, -11) }
			place[active[2]] = { x = 1.75, z = 0.0, yaw = math.atan2(1.75, -11) }
		elseif active[1] then
			place[active[1]] = { x = 0, z = 0.25, yaw = math.pi }
		end
		camCF = CFrame.lookAt(Vector3.new(ox, 5.0, oz + 13.2), Vector3.new(ox, 3.5, oz + 0.2))
		fov = 48
	end

	-- Hide props that are not in this shot.
	for pk, pm in pairs(scenes.props) do
		if not (propInfo and propInfo.model == pm) then
			pm:PivotTo(CFrame.new(ox, -500, oz))
		end
	end
	if propInfo then
		propInfo.model:PivotTo(CFrame.new(ox + propInfo.x, propInfo.y, oz + propInfo.z) * CFrame.Angles(0, propInfo.yaw, 0))
	end

	-- Place every rig. Unused cast are parked far below the set (rather than
	-- reparented) so the camera never sees them and the rig stays intact.
	local lineStart = (tonumber(shot.lineStart) or tonumber(shot.start) or 0) - intro
	local speech = tonumber(shot.speech) or tonumber(shot.duration) or 0
	local talkingNow = dialogue and bodyT >= lineStart - 0.06 and bodyT <= lineStart + speech + 0.08
	for _, ch in ipairs(scenes.cast) do
		local p = place[ch.name]
		if p then
			local baseCF = CFrame.new(ox + p.x, -0.02, oz + p.z) * CFrame.Angles(0, p.yaw, 0)
			local talk = talkingNow and ch.name == speaker
			-- A small reactive nod from whoever is listening.
			if dialogue and not talk and kind ~= "insert" then
				baseCF = CFrame.new(ox + p.x, -0.02, oz + p.z) * CFrame.Angles(0, p.yaw + math.sin(t * 1.3 + ch.phase) * 0.03, 0)
			end
			poseCharacter(ch, baseCF, t, talk, talk and 1.15 or 1)
		else
			poseCharacter(ch, CFrame.new(ox, -500, oz), 0, false, 1)
		end
	end
	return camCF, fov, zone
end

-- capture + recording ----------------------------------------------------------

local B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"

local function base64Encode(s)
	local out = {}
	local n = #s
	local i = 1
	while i <= n do
		local a, b, c = string.byte(s, i, i + 2)
		local v = (a or 0) * 65536 + (b or 0) * 256 + (c or 0)
		local c1 = math.floor(v / 262144) % 64 + 1
		local c2 = math.floor(v / 4096) % 64 + 1
		local c3 = math.floor(v / 64) % 64 + 1
		local c4 = v % 64 + 1
		if not b then
			out[#out + 1] = string.sub(B64, c1, c1) .. string.sub(B64, c2, c2) .. "=="
		elseif not c then
			out[#out + 1] = string.sub(B64, c1, c1) .. string.sub(B64, c2, c2) .. string.sub(B64, c3, c3) .. "="
		else
			out[#out + 1] = string.sub(B64, c1, c1) .. string.sub(B64, c2, c2) .. string.sub(B64, c3, c3) .. string.sub(B64, c4, c4)
		end
		i = i + 3
	end
	return table.concat(out)
end

local function bufferToBinary(buf)
	local ok, s = pcall(function()
		return buffer.tostring(buf)
	end)
	if ok and type(s) == "string" then
		return s
	end
	local ok2, s2 = pcall(function()
		local chunks = {}
		local len = buffer.len(buf)
		local i = 0
		while i < len do
			local last = math.min(i + 8191, len - 1)
			chunks[#chunks + 1] = buffer.readstring(buf, i, last)
			i = last + 1
		end
		return table.concat(chunks)
	end)
	if ok2 then
		return s2
	end
	return nil
end

-- Capability probe for StudioCaptureService. Every enum access is guarded so
-- older Studio builds get a clear message instead of a script error.
local function captureApi()
	local ok, svc = pcall(function()
		return game:GetService("StudioCaptureService")
	end)
	if not ok or not svc then
		return nil, "This Roblox Studio build has no StudioCaptureService, so 3D recording is not available. Update Studio (or use Film it for the 2D animated short)."
	end
	local fmtOk, fmt = pcall(function()
		return Enum.StudioCaptureScreenshotFormat.PNG
	end)
	if not fmtOk or not fmt then
		return nil, "This Roblox Studio build cannot save PNG frames. Update Studio and try again."
	end
	local api = { svc = svc, format = fmt }
	pcall(function()
		api.uiNone = Enum.UICaptureMode.None
	end)
	pcall(function()
		api.resample = Enum.ResamplerMode.Default
	end)
	pcall(function()
		api.ready = Enum.StudioCaptureBufferStatus.Ready
	end)
	pcall(function()
		api.failed = Enum.StudioCaptureBufferStatus.Error
	end)
	return api
end

local function ensureCapturePermission(api)
	local called, allowed = pcall(function()
		return api.svc:RequestScreenshotPermissionAsync()
	end)
	if called and allowed == false then
		return false
	end
	local checked, can = pcall(function()
		return api.svc:CanCaptureScreenshot()
	end)
	if checked and can == false then
		return false
	end
	return true
end

local function bufferStatusName(st)
	if st == nil then
		return ""
	end
	local ok, nm = pcall(function()
		return st.Name
	end)
	if ok and type(nm) == "string" then
		return nm
	end
	return tostring(st)
end

-- Captures one viewport frame and returns the raw image bytes (PNG).
local function captureFrame(api, opts)
	local ok, cap = pcall(function()
		return api.svc:CaptureScreenshot(opts)
	end)
	if not ok or not cap then
		return nil, tostring(cap or "Studio refused to capture the viewport.")
	end
	local t0 = os.clock()
	local ready = false
	local lastStatus = ""
	while os.clock() - t0 < 6 do
		local sOk, st = pcall(function()
			return cap.BufferStatus
		end)
		if sOk and st ~= nil then
			lastStatus = bufferStatusName(st)
			if lastStatus == "Ready" or (api.ready ~= nil and st == api.ready) then
				ready = true
				break
			elseif lastStatus == "Error" or (api.failed ~= nil and st == api.failed) then
				local eOk, errs = pcall(function()
					return cap:GetErrors()
				end)
				local detail = ""
				if eOk and errs ~= nil then
					detail = " (" .. tostring(errs) .. ")"
				end
				return nil, "Studio could not capture the viewport" .. detail .. "."
			end
		end
		task.wait(0.025)
	end
	if not ready then
		pcall(function()
			cap:Cancel()
		end)
		return nil, "Studio took too long to capture a frame (status: " .. tostring(lastStatus) .. ")."
	end
	local bOk, buf = pcall(function()
		return cap:GetBuffer()
	end)
	if not bOk or buf == nil then
		return nil, "Studio returned an empty frame."
	end
	local bin = bufferToBinary(buf)
	if not bin or #bin < 64 then
		return nil, "Studio returned an empty frame."
	end
	return bin
end

-- Portrait crop of the viewport at 432x768. If Studio rejects the crop the
-- caller falls back to a full-viewport capture (the server crops it for us).
local function captureOptions(api, viewport, portrait)
	local opts = { Format = api.format }
	if api.uiNone ~= nil then
		opts.UICaptureMode = api.uiNone
	end
	if portrait then
		local vw, vh = viewport.X, viewport.Y
		if vw < 64 or vh < 64 then
			return opts
		end
		local cw, ch
		if vw / vh > 9 / 16 then
			ch = vh
			cw = math.floor(vh * 9 / 16 + 0.5)
		else
			cw = vw
			ch = math.floor(vw * 16 / 9 + 0.5)
		end
		cw = math.max(64, math.min(4096, math.floor(cw)))
		ch = math.max(64, math.min(4096, math.floor(ch)))
		opts.Position = Vector2.new(math.floor((vw - cw) / 2), math.floor((vh - ch) / 2))
		opts.CaptureSize = Vector2.new(cw, ch)
		opts.OutputSize = Vector2.new(432, 768)
		if api.resample ~= nil then
			opts.ResampleMode = api.resample
		end
	end
	return opts
end

-- Preview/recording state saved so Stop or an error restores Studio cleanly.
local studioSavedCam = nil
local studioScenes = nil
local studioMode = "" -- "build" or "record"
local studioPct = 0

local function restoreStudioCamera()
	if studioSavedCam then
		local cam = workspace.CurrentCamera
		if cam then
			pcall(function()
				cam.CameraType = studioSavedCam.CameraType
				cam.CFrame = studioSavedCam.CFrame
				cam.FieldOfView = studioSavedCam.FieldOfView
				if studioSavedCam.CameraSubject ~= nil then
					cam.CameraSubject = studioSavedCam.CameraSubject
				end
			end)
		end
		studioSavedCam = nil
	end
end

local function stopStudioButtons(active)
	buildBtn.Text = active and (studioMode == "build" and "Building…" or "Build set") or "Build set"
	recordBtn.Text = active and (studioMode == "record" and "Recording…" or "Record 3D") or "Record 3D"
	buildBtn.AutoButtonColor = not active
	recordBtn.AutoButtonColor = not active
	buildBtn.BackgroundColor3 = active and C.panel or C.panel2
end

local function finishStudioRun(restoreScene)
	stopStudioButtons(false)
	if restoreScene then
		restoreStudioCamera()
		restoreLighting()
	end
	if studioScenes and studioScenes.gui then
		studioScenes.gui.Enabled = true
	end
	studioRunning = false
	studioMode = ""
end

local function cancelServerSession()
	if studioSession and studioSession.sid then
		pcall(function()
			api("/api/plugin/studio/cancel", "POST", { session = studioSession.sid })
		end)
	end
	studioSession = nil
end

-- Prepares narration + shot list on the server (runs TTS in a background
-- thread) and waits until the plan is ready. Returns the studio session.
local function prepareStudio(voiceId)
	local res, err = api("/api/plugin/studio/start", "POST", { storyId = storyId, voice = voiceId })
	if not res then
		return nil, err or "Could not start the Studio session."
	end
	local sid = res.session
	if studioCancel then
		api("/api/plugin/studio/cancel", "POST", { session = sid })
		return nil, "canceled"
	end
	local t0 = os.clock()
	setProgress(0.05, "Preparing the studio…", "Writing every voice line and assigning one voice per speaker")
	local waitT = 0
	while true do
		task.wait(0.8)
		waitT = waitT + 0.8
		if studioCancel then
			api("/api/plugin/studio/cancel", "POST", { session = sid })
			return nil, "canceled"
		end
		local st, serr = api("/api/plugin/studio/status/" .. sid)
		if not st then
			api("/api/plugin/studio/cancel", "POST", { session = sid })
			return nil, serr or "Lost the Studio session."
		end
		if st.state == "ready" then
			return {
				sid = sid, plan = st.plan, state = "ready",
				fps = tonumber(st.fps) or 6, width = st.width, height = st.height,
			}
		elseif st.state == "error" then
			return nil, st.error or "Could not prepare this story."
		end
		local pct = 0.05 + 0.17 * (1 - math.exp(-waitT / 22))
		setProgress(pct, "Preparing the studio…", waitT > 9 and "Casting voices, score and camera angles" or stageNote("narration"))
		if os.clock() - t0 > 420 then
			api("/api/plugin/studio/cancel", "POST", { session = sid })
			return nil, "Preparing the voices took too long. Press Record 3D to try again."
		end
	end
end

local function shotCaption(shot)
	local txt = tostring(shot.text or "")
	if #txt > 64 then
		txt = string.sub(txt, 1, 61) .. "…"
	end
	if shot.kind == "dialogue" and shot.speaker and shot.speaker ~= "" then
		return tostring(shot.speaker) .. ": " .. txt
	end
	return txt
end

local function studioJobPoll(jobId)
	task.spawn(function()
		local misses = 0
		while true do
			task.wait(1.6)
			if studioCancel then
				setProgress(studioPct, "Stopped watching. The cut keeps rendering on the site.", nil)
				studioRunning = false
				studioMode = ""
				stopStudioButtons(false)
				return
			end
			local res, err = api("/api/jobs/" .. jobId)
			if not res then
				misses = misses + 1
				if misses >= 12 then
					setProgress(studioPct, err or "Lost the render.", nil, true)
					return
				end
			else
				misses = 0
				local job = res.job
				studioPct = 0.82 + 0.175 * math.max(0, math.min(1, tonumber(job.progress) or 0))
				local stage = tostring(job.stage or "Rendering the final cut")
				if studioPct < 0.9 then
					setProgress(studioPct, stage, "Adding narration, music and captions to your 3D footage")
				else
					setProgress(studioPct, stage, stageNote(stage))
				end
				if job.status == "done" and job.video then
					lastCode = job.video.code
					studioPct = 1
					setProgress(1, "Your 3D short is ready.", "Open it on the site to watch, edit or download")
					resultTitle.Text = "Your 3D short is ready"
					codeLabel.Text = string.format("Code %s · %.0fs", job.video.code, tonumber(job.video.duration) or 0)
					resultCard.Visible = true
					refreshMe()
					studioRunning = false
					studioMode = ""
					stopStudioButtons(false)
					return
				elseif job.status == "error" then
					setProgress(studioPct, job.error or "The final cut failed.", nil, true)
					studioRunning = false
					studioMode = ""
					stopStudioButtons(false)
					return
				end
			end
		end
	end)
end

-- Build set (previewOnly = true) or Record 3D (previewOnly = false). Both are
-- launched from button handlers in the next section.
function beginStudio(previewOnly)
	if studioRunning or busy then
		return
	end
	if token == "" then
		setStatus("Link your account first: open the site, press Account → Link Studio plugin, then paste the code above.", true)
		return
	end
	if not storyId then
		setStatus("Press Write story first. Build set and Record 3D use that story and its shot list.", true)
		return
	end
	local capApi, capErr = nil, nil
	if not previewOnly then
		capApi, capErr = captureApi()
		if not capApi then
			setStatus(capErr, true)
			return
		end
	end
	studioRunning = true
	studioCancel = false
	studioMode = previewOnly and "build" or "record"
	studioScenes = nil
	studioPct = 0.02
	stopStudioButtons(true)

	task.spawn(function()
		local ok, err = pcall(function()
			local sess, perr = studioSession, nil
			if not sess or not sess.plan then
				if not previewOnly then
					setProgress(0.04, "Checking Studio capture permission…", "Studio may ask you to allow screenshots of the viewport")
				end
				sess, perr = prepareStudio(currentVoice().id)
				if not sess then
					if perr == "canceled" then
						setProgress(0, "Stopped.", "Studio session cleaned up")
					else
						setProgress(0, perr or "Could not prepare the story.", nil, true)
					end
					return
				end
				studioSession = sess
			end
			local plan = sess.plan or {}
			local shots = plan.shots or {}
			if #shots == 0 then
				error("This story has no shots to stage.")
			end
			if previewOnly then
				setProgress(0.24, "Building the 3D set…", "Constructing sets, rigged cast and camera angles inside Roblox Studio")
			else
				setProgress(0.24, "Building the 3D set…", "Sets, rigged cast and props first — then the camera starts rolling")
			end
			studioPct = 0.25
			local sc = buildScene(plan)
			studioScenes = sc
			scene = sc
			-- Put the first shot on its feet right away for a live camera preview.
			local first = shots[1]
			local intro = tonumber(plan.intro) or 0
			local previewT = math.max(0, (tonumber(first.lineStart) or tonumber(first.start) or 0) - intro) + (tonumber(first.speech) or 1) * 0.4
			local camCF, fov = stageShot(sc, plan, first, previewT, previewT)
			local camObj = workspace.CurrentCamera
			if camCF and camObj then
				applyMoodLighting(first.mood or plan.mood)
				camObj.CameraType = Enum.CameraType.Scriptable
				camObj.CFrame = camCF
				camObj.FieldOfView = fov or 50
			end
			showCaptionPreview(sc, first.text)
			if previewOnly then
				showCaptionPreview(sc, first.text)
				setProgress(1, "3D set built — press Record 3D to film it.", string.format("Built %d sets for %d shots, %d rigged characters. The camera is live in the viewport.", math.max(1, #sc.order), #shots, #sc.cast))
				studioRunning = false
				studioMode = ""
				stopStudioButtons(false)
				return
			end

			-- Real recording: capture permission, hide the preview captions, roll.
			if not ensureCapturePermission(capApi) then
				error("Studio needs screenshot permission to record 3D video. Press Record 3D again and choose Allow.")
			end
			sc.gui.Enabled = false
			if not camObj then
				error("This place has no camera to record with.")
			end
			studioSavedCam = {
				CameraType = camObj.CameraType,
				CFrame = camObj.CFrame,
				FieldOfView = camObj.FieldOfView,
				CameraSubject = camObj.CameraSubject,
			}
			camObj.CameraType = Enum.CameraType.Scriptable

			local fps = tonumber(sess.fps) or 6
			local bodyDur = tonumber(plan.bodyDuration) or 0
			local total = math.max(2, math.ceil(bodyDur * fps))
			local win = {}
			for i, s in ipairs(shots) do
				local st = (tonumber(s.start) or 0) - intro
				win[i] = { s = st, e = st + (tonumber(s.duration) or 0), shot = s }
			end
			local mode = "portrait"
			local lastMood = nil
			local uploaded = 0
			setProgress(0.25, "Recording 3D…", "Camera rolling — capturing frame 1 of " .. total)
			for idx = 0, total - 1 do
				if studioCancel then
					error("canceled")
				end
				local t = idx / fps
				local cur = win[#win]
				for i = 1, #win do
					if t >= win[i].s and t < win[i].e then
						cur = win[i]
						break
					end
				end
				local shot = cur.shot
				local mood = shot.mood or plan.mood
				if mood ~= lastMood then
					applyMoodLighting(mood)
					lastMood = mood
				end
				local ccf, cfov = stageShot(sc, plan, shot, t, t)
				if ccf then
					camObj.CFrame = ccf
					camObj.FieldOfView = cfov or 50
				end
				-- Let Studio render the new camera pose before asking for the frame.
				task.wait(0.085)
				if studioCancel then
					error("canceled")
				end
				local bin, cerr = nil, nil
				local firstMode = mode
				local tryModes = (firstMode == "portrait") and { "portrait", "full" } or { "full" }
				for _, m in ipairs(tryModes) do
					local opts = captureOptions(capApi, camObj.ViewportSize, m == "portrait")
					bin, cerr = captureFrame(capApi, opts)
					if bin then
						mode = m
						break
					end
				end
				if not bin then
					error(cerr or "Studio could not capture the viewport.")
				end
				local b64 = base64Encode(bin)
				if #b64 > 4950000 then
					error("A captured frame was too large to send. Make the Studio window smaller and record again.")
				end
				local up, uerr = api("/api/plugin/studio/frame", "POST", { session = sess.sid, index = idx, data = b64 })
				if not up then
					error(uerr or "Could not send a frame to SUBANIMATIONS.")
				end
				uploaded = uploaded + 1
				local frac = uploaded / total
				studioPct = 0.25 + 0.55 * frac
				setProgress(studioPct, string.format("Recording 3D… frame %d of %d", uploaded, total), shotCaption(shot))
				-- Let the viewport breathe once per second so Studio stays responsive.
				if uploaded % math.max(1, math.floor(fps)) == 0 then
					task.wait(0.02)
				end
			end

			setProgress(0.82, "Recording done. Cutting in narration, music and captions…", "Uploading " .. uploaded .. " frames for the final 1080 × 1920 cut")
			studioPct = 0.82
			local fin, ferr = api("/api/plugin/studio/finish", "POST", { session = sess.sid })
			if not fin then
				error(ferr or "Could not start the final cut.")
			end
			-- The session is now consumed by the server job.
			studioSession = nil
			restoreStudioCamera()
			restoreLighting()
			if fin.job and fin.job.id then
				studioMode = "job"
				studioJobPoll(fin.job.id)
			else
				error("The server did not return a render job.")
			end
		end)

		if not ok then
			local msg = tostring(err or "Studio recording failed.")
			-- Strip the file:line prefix pcall adds to Lua errors.
			msg = string.gsub(msg, "^.-:%d+: ", "")
			if msg == "canceled" then
				setProgress(0, "Recording stopped.", "Studio set is still in the workspace so you can look around.")
				cancelServerSession()
			else
				setProgress(0, msg, nil, true)
				if studioMode == "record" and not studioCancel then
					-- The server session has no usable frames now; free it.
					cancelServerSession()
				end
			end
			finishStudioRun(studioMode == "record" or studioCancel)
		elseif studioRunning and (studioMode == "build" or studioMode == "record") then
			-- Only happens when the function returned without starting a job
			-- (preview path already resets the buttons itself).
			finishStudioRun(false)
		end
	end)
end

-- Stop button: ask the recording loop to bail out at the next frame.
function stopStudio()
	if not studioRunning then
		setStatus("Nothing is recording right now.", false)
		return
	end
	studioCancel = true
	if studioMode == "record" then
		setStatus("Stopping the recording…", false)
		fadeNote("Wrapping up the camera and freeing the frames")
	else
		setStatus("Stopping…", false)
	end
end

-- events + boot ---------------------------------------------------------------

linkBtn.MouseButton1Click:Connect(function()
	if busy then
		return
	end
	local code = string.upper(string.gsub(linkBox.Text, "%s", ""))
	if #code < 4 then
		setStatus("Type the six-character code from the site (Account → Link Studio plugin).", true)
		return
	end
	busy = true
	setStatus("Linking…")
	local res, err = api("/api/plugin/connect", "POST", { code = code })
	busy = false
	if not res then
		setStatus(err or "That code did not work. Make sure it is fresh and type it exactly.", true)
		return
	end
	token = res.token
	plugin:SetSetting("subanimations_token", token)
	linkBox.Text = ""
	setStatus("Linked. Write an idea, then Build set and Record 3D.", false)
	fadeNote("Your plugin is now connected to your account")
	refreshMe()
end)

writeBtn.MouseButton1Click:Connect(function()
	if busy then
		return
	end
	if studioRunning then
		setStatus("Studio is busy. Press Stop first, then write a new story.", true)
		return
	end
	local prompt = promptBox.Text
	if #prompt < 3 then
		setStatus("Write an idea or paste a script first.", true)
		return
	end
	busy = true
	setStatus("Writing the story…")
	setProgress(0.2, "Writing the story…", "Breaking your idea into shots, cast and camera angles")
	local res, err = api("/api/story", "POST", {
		prompt = prompt,
		mode = modeBtn.Text == "My script" and "script" or "write",
		voice = currentVoice().id,
		genre = currentStyle().id ~= "" and currentStyle().id or nil,
		cast = castBox.Text,
	})
	busy = false
	if not res then
		setProgress(0, err or "The story engine failed.", nil, true)
		return
	end
	-- A new story invalidates any prepared Studio session from the old one.
	cancelServerSession()
	destroyScene()
	storyId = res.id
	storyTitle = res.story.title or "Untitled"
	local lines = {}
	for i, line in ipairs(res.story.lines or {}) do
		local who = line.speakerName or line.speaker
		if (line.kind == "dialogue" or (who and who ~= "" and who ~= "Narrator")) and who and who ~= "" then
			lines[i] = string.format("%d. %s: %s", i, who, line.text)
		else
			lines[i] = string.format("%d. %s", i, line.text)
		end
	end
	storyBox.Text = string.format("%s\n%s\n\n%s", storyTitle,
		string.format("%d words · %d shots · %s", res.story.wordCount or 0,
			#(res.story.lines or {}), freeMode and "Free" or ((res.cost or 0) .. " credits")),
		table.concat(lines, "\n"))
	storyBox.Visible = true
	resultCard.Visible = false
	setProgress(1, string.format("Story ready: %s", storyTitle), "Press Build set to see it in 3D, or Film it for the animated short")
	refreshMe()
end)

modeBtn.MouseButton1Click:Connect(function()
	if modeBtn.Text == "AI writes" then
		modeBtn.Text = "My script"
		promptBox.PlaceholderText = "Paste your script. Every word is kept. Use Name: lines for dialogue, e.g. Mia: Wait for me!"
	else
		modeBtn.Text = "AI writes"
		promptBox.PlaceholderText = "One line is enough. Example: a town where every wish costs a memory"
	end
end)

voiceBtn.MouseButton1Click:Connect(function()
	if #voices == 0 then
		return
	end
	voiceIndex = voiceIndex % #voices + 1
	refreshVoice()
	plugin:SetSetting("subanimations_voice", currentVoice().id)
end)

styleBtn.MouseButton1Click:Connect(function()
	styleIndex = styleIndex % #styles + 1
	refreshStyle()
end)

-- Film it: 2D animated short rendered on the server, with real step text.
local function poll(jobId)
	task.spawn(function()
		local misses = 0
		while true do
			task.wait(1.5)
			local res, err = api("/api/jobs/" .. jobId)
			if not res then
				misses = misses + 1
				if misses >= 8 then
					setProgress(0, err or "Lost the render.", nil, true)
					return
				end
			else
				misses = 0
				local job = res.job
				local stage = job.stage or "Rendering"
				setProgress(job.progress or 0, stage, stageNote(stage))
				if job.status == "done" and job.video then
					lastCode = job.video.code
					resultTitle.Text = "Your short is ready"
					codeLabel.Text = "Code " .. job.video.code .. " · " .. string.format("%.0f", job.video.duration) .. "s"
					resultCard.Visible = true
					setProgress(1, "Ready to post.", "Open it on the site to watch, edit or download")
					refreshMe()
					return
				elseif job.status == "error" then
					setProgress(0, (job.error or "The render failed.") ..
						(freeMode and " Press Film it again." or " Your credits were refunded."), nil, true)
					return
				end
			end
		end
	end)
end

filmBtn.MouseButton1Click:Connect(function()
	if busy or studioRunning then
		if studioRunning then
			setStatus("Studio is busy. Press Stop first, or wait for the 3D cut to finish.", true)
		end
		return
	end
	if not storyId then
		setStatus("Press Write story first, or paste a script and press Write story.", true)
		return
	end
	busy = true
	setStatus("Sending it to the render farm…")
	setProgress(0.05, "Warming up the render engine…", stageNote("queued"))
	local res, err = api("/api/jobs", "POST", {
		storyId = storyId,
		voice = currentVoice().id,
	})
	busy = false
	if not res then
		setProgress(0, err or "Could not start the render.", nil, true)
		return
	end
	setProgress(0.02, "Queued", "Warming up the render engine")
	poll(res.job.id)
end)

buildBtn.MouseButton1Click:Connect(function()
	beginStudio(true)
end)

recordBtn.MouseButton1Click:Connect(function()
	beginStudio(false)
end)

stopBtn.MouseButton1Click:Connect(function()
	stopStudio()
end)

openBtn.MouseButton1Click:Connect(function()
	if not lastCode then
		return
	end
	plugin:OpenUrl(base .. "/v/" .. lastCode)
end)

creditsBtn.MouseButton1Click:Connect(function()
	plugin:OpenUrl(base .. "/#pricing")
end)

baseBtn.MouseButton1Click:Connect(function()
	plugin:OpenUrl(base .. "/")
end)

openButton.Click:Connect(function()
	widget.Enabled = not widget.Enabled
end)

-- boot ---------------------------------------------------------------------
loadVoices()
refreshMe()
if token ~= "" then
	setStatus("Linked. Write an idea, then Film it or Build set and Record 3D.", false)
	fadeNote("Pick a voice and style, then bring your story to life")
else
	setStatus("Open the site, press Account → Link Studio plugin, then paste the code above.", false)
end

