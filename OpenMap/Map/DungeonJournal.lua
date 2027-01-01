--------------------------------------------------------------------------------
-- Dungeon Journal (by Exehn, for WoW Forever): open its dungeon pages and let its
-- world map overlay use a wing OpenMap has identified.
--------------------------------------------------------------------------------

local _, ns = ...
local mod = ns:GetModule("worldmap")
local Safe = ns.Safe

local function Journal()
	local dj = _G.ForeverDungeonJournal_NS
	if type(dj) == "table" and type(dj.DB) == "table" and type(dj.OpenBossPage) == "function" then return dj end
end

function mod.HasDungeonJournal() return Journal() ~= nil end

-- Its map up on the world map now (its own World Map button, or a right-click, puts it away).
local attachedHooked
function mod.DungeonJournalMapShown()
	local dj = Journal()
	if not dj or type(dj.IsWorldMapOverlayAttached) ~= "function" then return false end
	if not attachedHooked and type(dj.RefreshWorldMapOverlay) == "function" then
		attachedHooked = true
		hooksecurefunc(dj, "RefreshWorldMapOverlay", function() mod:RefreshInstancePins() end)
	end
	return Safe.Call(dj.IsWorldMapOverlayAttached) and true or false
end

local function HasPage(dj, key)
	local entry = type(key) == "string" and dj.DB[key]
	return type(entry) == "table" and not entry.previewOnly
end

-- Journal's page names can use different punctuation ("Scarlet Monastery: Graveyard").
local function NamedPage(inst, dj)
	-- (its own name, then the others it goes by in the Journal: "Stormwind Stockade", "The Stockade", #289)
	local wants = { mod.DungeonNameKey(inst[2]) }
	for _, alt in ipairs(mod.DungeonNameAliases and mod.DungeonNameAliases[inst[2]] or {}) do wants[#wants + 1] = mod.DungeonNameKey(alt) end
	for _, want in ipairs(wants) do
		for key in pairs(dj.DB) do
			if HasPage(dj, key) and mod.DungeonNameKey(key) == want then return key end
		end
	end
end

-- Whether OpenMap lists this instance once. Where it lists each wing itself, a wing without a page
-- of its own has none: its neighbours' pages are other places.
local function Whole(inst)
	local id = inst[1]
	if type(id) ~= "number" or id == 0 then return false end
	local places = ns.MapPlaces or {}
	local function Other(other) return other[1] == id and other[2] ~= inst[2] end
	for _, g in ipairs(places.instances or {}) do
		for _, other in ipairs(g[4] or {}) do
			if Other(other) then return false end
		end
	end
	for _, other in ipairs(places.unplaced or {}) do
		if Other(other) then return false end
	end
	return true
end

-- The pages Journal keeps for a dungeon OpenMap lists whole: the wings Journal splits it into
-- ("Stratholme: Living", "Stratholme: Undead"), or the one page it files under that instance.
local function SplitPages(inst, dj)
	if not Whole(inst) then return end
	local pages = {}
	local groups = type(dj.RunLogWingGroups) == "table" and dj.RunLogWingGroups[inst[1]]
	for _, key in ipairs(type(groups) == "table" and groups or {}) do
		if HasPage(dj, key) then pages[#pages + 1] = key end
	end
	if pages[1] then return pages end
	local filed = type(dj.INSTANCE_ID_TO_DUNGEON) == "table" and dj.INSTANCE_ID_TO_DUNGEON[inst[1]]
	if HasPage(dj, filed) then return { filed } end
	-- (a Journal without those tables: by the wings' names, in Journal's order)
	local prefix = mod.DungeonNameKey(inst[2]) .. ": "
	for key in pairs(dj.DB) do
		if HasPage(dj, key) and mod.DungeonNameKey(key):sub(1, #prefix) == prefix then pages[#pages + 1] = key end
	end
	if not pages[1] then return end
	local rank = {}
	for i, key in ipairs(type(dj.ORDER) == "table" and dj.ORDER or {}) do rank[key] = i end
	table.sort(pages, function(a, b)
		local x, y = rank[a] or math.huge, rank[b] or math.huge
		if x ~= y then return x < y end
		return a < b
	end)
	return pages
end

-- The wing Journal has the player in, if it's one of these.
local function PageHere(dj, pages)
	local here = Safe.Call(dj.CurrentDungeon)
	for _, key in ipairs(pages) do
		if key == here then return key end
	end
end

function mod.DungeonJournalPage(inst, dj)
	dj = dj or Journal()
	if not dj then return end
	local key = NamedPage(inst, dj)
	if key then return key end
	local pages = SplitPages(inst, dj)
	if pages then return PageHere(dj, pages) or pages[1] end
end

-- Read the optional Journal's display IDs without opening a page or borrowing its portraits.
function mod.DungeonJournalBossDisplayIDs(inst)
	local dj = Journal()
	if not dj then return end
	local key = NamedPage(inst, dj)
	local pages = key and { key } or SplitPages(inst, dj)
	if not pages then return end
	local ids, seen = {}, {}
	local displays = type(dj.STATIC_DISPLAY_IDS) == "table" and dj.STATIC_DISPLAY_IDS or {}
	for _, page in ipairs(pages) do
		local bosses = dj.DB[page].bosses
		local mine = {}
		for _, boss in ipairs(type(bosses) == "table" and bosses or {}) do
			local name = boss.name
			if type(name) == "string" then
				local id = boss.displayID
				if not Safe.Finite(id) or id <= 0 then id = displays[boss.npcID or boss.portraitNpcID] end
				id = Safe.Finite(id) and id > 0 and id or nil
				-- (twice on one page is ambiguous; the same boss on two wings is one boss)
				local again = seen[name] and (mine[name] or ids[name] ~= id)
				ids[name] = not again and id or nil
				seen[name], mine[name] = true, true
			end
		end
	end
	return ids
end

function mod.OpenDungeonJournal(inst, quests)
	local dj = Journal()
	if not dj then return false end
	local key = mod.DungeonJournalPage(inst, dj)
	if not key then return false end
	-- Showing the window puts up the page it was last on.
	local frame, toggle = _G.ForeverDungeonJournalFrame, _G.ForeverDungeonJournal_Toggle
	if not (frame and frame:IsShown()) and type(toggle) == "function" then pcall(toggle) end
	local open = quests and type(dj.OpenQuestPage) == "function" and dj.OpenQuestPage or dj.OpenBossPage
	return (pcall(open, key))
end

local journalHint, journalLookup
local journalRefreshDue, journalRefreshOwner = false, {}   -- (a refresh waiting out a fight)

-- A wing saved from an earlier visit only fills in a missing answer from Journal.
local function WingResult(key, confirmed, native, ...)
	if not Safe.IsSecret(native) and (native == nil or (native ~= key and confirmed)) then return key end
	return native, ...
end

local function OfferWing(dj, key, record)
	local current, refresh = dj.CurrentDungeon, dj.RefreshWorldMapOverlay
	if type(current) ~= "function" or type(refresh) ~= "function" then return end
	local installLookup = current ~= journalLookup
	local active, confirmed = mod.ActiveDungeonWing()
	confirmed = active == record and confirmed
	local hint = journalHint
	if not installLookup and hint and hint.journal == dj and hint.key == key and hint.record == record
		and hint.confirmed == confirmed then return end
	journalHint = { journal = dj, key = key, record = record, confirmed = confirmed }
	if installLookup then
		-- Journal consults this lookup again when its World Map/Dungeon Map button is clicked.
		journalLookup = function(...)
			local selected = journalHint
			if selected and selected.journal == dj then
				local wing, fresh = mod.ActiveDungeonWing()
				if wing == selected.record then return WingResult(selected.key, fresh, current(...)) end
			end
			return current(...)
		end
		dj.CurrentDungeon = journalLookup
	end
	-- Journal applies its own map setting, RPG lock and World Map choice to this wing. (Not from OpenMap's code
	-- in a fight: its refresh works on Blizzard's map, which OpenMap leaves alone then; done as combat ends)
	if InCombatLockdown() then
		if not journalRefreshDue then
			journalRefreshDue = true
			ns.RegisterEvent(journalRefreshOwner, "PLAYER_REGEN_ENABLED", function()
				ns.UnregisterEvent(journalRefreshOwner, "PLAYER_REGEN_ENABLED")
				journalRefreshDue = false
				Safe.Call(refresh)
			end)
		end
		return
	end
	Safe.Call(refresh)
end

function mod.DungeonJournalHandlesMap(inst, record, sharedInstance)
	local dj = Journal()
	if not dj then return end
	-- A Journal page can exist even when its dungeon overlay is turned off.
	local settings = _G.ForeverDungeonJournalDB
	if type(settings) == "table" and settings.worldMapOverlay == false then return end
	local key = NamedPage(inst, dj)
	if key then
		if record and type(dj.DUNGEON_MAPS) == "table" and dj.DUNGEON_MAPS[key] then OfferWing(dj, key, record) end
		return true
	end
	-- (Journal may not know yet which of its wings this is: until it shows one, OpenMap's map stands)
	if sharedInstance or SplitPages(inst, dj) then
		local toggle = _G.ForeverDungeonJournalWorldMapToggle
		return Safe.Call(dj.IsWorldMapOverlayAttached) or (toggle and Safe.Call(toggle.IsVisible, toggle))
	end
end
