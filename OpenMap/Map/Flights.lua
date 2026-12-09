--------------------------------------------------------------------------------
-- Flight paths on the world map (ns.MapFlights, the game's flight network):
--   * every flight master of your faction: learned ones in colour, the rest grey
--     (learned = seen as known at a flight master; remembered per character)
--   * click one, then another: the route you'd fly is drawn along the real
--     flight paths, with the stops and a time estimate
--   * times: measured from your own flights once you've flown a leg, otherwise
--     the path's length at SPEED yards a second
--   * at a flight master (Options' "Use as flight master map"): this map instead of the
--     game's flight map, its flight masters clicked to fly there (shown then, Flight masters off too)
--------------------------------------------------------------------------------

local _, ns = ...
local function Gold(line) return ns.GoldKeys and ns.GoldKeys(line) or line end   -- (a tooltip's keys in gold: Panel.lua)
local S = ns.MapStitch
local mod = ns:GetModule("worldmap")
local F = ns.MapFlights

mod.defaults.flightTimes = {}   -- "from|to" -> seconds, measured (account-wide)

local SPEED = 30                -- yards a second (classic flights, roughly)
local ROUTE_COLOR = { 0.95, 0.78, 0.35 }
-- a flight master: green as the game's own flight map shows one you can fly to (greyed: not learned). The
-- faction's own icon was red for the Horde, which read as not learned (players' reports)
local NODE_LOOK = { atlas = "Taxi_Frame_Green", texture = "Interface\\TaxiFrame\\UI-Taxi-Icon-Green" }

local nodeAt = {}               -- node id -> { u, v } on the world (normalized)
local edges = {}                -- node id -> { { to, path }, ... }
local pins = {}                 -- node id -> pin
local set, routeSet
local selected                  -- the first node clicked
local factionBit

--------------------------------------------------------------------------------
-- Known flight masters (per character) and measured times
--------------------------------------------------------------------------------

-- the flight masters the game says you've found (C_TaxiMap.GetTaxiNodesForMap: isUndiscovered false),
-- read afresh as the map opens: every one learned, before OpenMap was installed too. The same list
-- names them in the client's own language, so the tables' English is replaced by it here (once the
-- map opens: the tooltips, the route's caption, the search, the learned names and the measured times
-- all read a node's name off this table, and in a client not in English the English ones matched
-- none of the game's). Only Alterac Valley's pair, on neither continent's list, keeps the English.
local found = {}
local function ReadFound()
	wipe(found)
	if not (C_TaxiMap and C_TaxiMap.GetTaxiNodesForMap) then return end
	local seen, hidden = {}, 0
	local continents = ns.MapWorld and ns.MapWorld.continents or { 1414, 1415 }   -- (Kalimdor, the Eastern Kingdoms; a client's own)
	for _, mapID in ipairs(continents) do
		local ok, list = pcall(C_TaxiMap.GetTaxiNodesForMap, mapID)
		if ok and type(list) == "table" then
			for _, info in ipairs(list) do
				if type(info) == "table" and info.nodeID then
					if info.isUndiscovered == false then seen[info.nodeID] = true
					elseif info.isUndiscovered == true then hidden = hidden + 1 end
					local n = F.nodes[info.nodeID]
					if n and type(info.name) == "string" and info.name ~= "" then n[1] = info.name end
				end
			end
		end
	end
	-- (none of them undiscovered: the game isn't saying. WoW Forever lists all 74 as found, learned or
	-- not, and every flight master showed as learned. Then only the ones seen at a flight master count)
	if hidden == 0 then return end
	for id in pairs(seen) do found[id] = true end
end

-- Once this character has opened a flight master's map, the paths it listed as learned are what count:
-- the game's own "found" (ReadFound) showed a new character the flight masters another character of the
-- account had learned (#274), and a learned one could read as not found (#301). Before that, the game's
local function Known(id)
	local n = F.nodes[id]
	local learned = mod.char.flightsKnown
	if learned and next(learned) then return n and learned[n[1]] and true or false end
	return found[id] and true or false
end

-- learned ones in their colour, the rest grey; both a size up from the map's other icons and outlined
-- in dark, as the boot alone was lost on the parchment (a grey one at 14 and half see-through above all)
local SIZE_KNOWN, SIZE_NOT = 22, 18
local HERE_COLOR = { 1, 0.22, 0.18 }   -- at a flight master: the one you're at

local master = { slots = {}, bySlot = {} }   -- at a flight master, this map as its flight map (below)
local OpenMaster

local function RefreshLook()
	ReadFound()
	for id, pin in pairs(pins) do
		local known = Known(id)
		pin:SetShown(known or not mod.db.foundOnly)   -- (Only places you've found: learned ones only)
		pin.Icon:SetDesaturated(not known)
		pin.Icon:SetAlpha(known and 1 or 0.9)
		pin.Icon:SetVertexColor(1, 1, 1)
		if master.on then
			-- the one you're at in red, those you can fly to as they are, the rest greyed
			local s = master.slots[id]
			if id == master.here then
				pin.Icon:SetDesaturated(true)
				pin.Icon:SetVertexColor(unpack(HERE_COLOR))
				pin.Icon:SetAlpha(1)
			elseif not (s and s.kind == "REACHABLE") then
				pin.Icon:SetDesaturated(true)
				pin.Icon:SetAlpha(0.6)
			end
		end
		if pin.shadow then pin.shadow:SetAlpha(known and 0.8 or 0.65) end
		local size = known and SIZE_KNOWN or SIZE_NOT
		pin:SetSize(size, size)
	end
end

local taxi = {}                 -- the flight in progress: from, to, start

-- the kinds of node a flight master lists that you've learned. DISTANT is one a flight passes through
-- that you haven't (the game's own flight map shows it only on a route through it); 0.7.5 and before
-- counted it, and every flight master showed as learned (players' reports)
local LEARNED = { CURRENT = true, REACHABLE = true, UNREACHABLE = true }

local function OnTaxiMap()
	local learned = mod.char.flightsKnown or {}
	local scanned, current = {}, nil
	for i = 1, NumTaxiNodes() do
		local name, kind = TaxiNodeName(i), TaxiNodeGetType(i)
		if name and name ~= "" then
			if LEARNED[kind] then
				scanned[name] = true
			elseif ns.Client == "Forever" and kind == "DISTANT" and scanned[name] == nil then
				-- A learned slot takes precedence when multiple slots share a name.
				scanned[name] = false
			end
			if kind == "CURRENT" then current = name end
		end
	end
	for name, known in pairs(scanned) do learned[name] = known or nil end
	mod.char.flightsKnown = learned
	taxi.here = current
	RefreshLook()
	OpenMaster(0)
end

local watch = 0                 -- the flight being watched (a newer one stops older watchers)

local function WatchFlight(token)
	if token ~= watch then return end
	if UnitOnTaxi("player") then
		taxi.flying = taxi.flying or GetTime()
	elseif taxi.flying then
		local secs = GetTime() - taxi.flying
		-- only direct flights: a leg's time is read back as that leg's
		if taxi.from and taxi.to and taxi.direct and secs > 5 then
			mod.db.flightTimes[taxi.from .. "|" .. taxi.to] = math.floor(secs + 0.5)
		end
		wipe(taxi)
		return
	elseif GetTime() - taxi.asked > 10 then
		wipe(taxi)                  -- never took off
		return
	end
	C_Timer.After(0.5, function() WatchFlight(token) end)
end

local function OnTakeTaxi(index)
	watch = watch + 1
	local hops = GetNumRoutes and GetNumRoutes(index)
	taxi.from, taxi.to, taxi.flying, taxi.asked = taxi.here, TaxiNodeName(index), nil, GetTime()
	taxi.direct = hops == 1
	local token = watch
	C_Timer.After(0.5, function() WatchFlight(token) end)
end

--------------------------------------------------------------------------------
-- Routes
--------------------------------------------------------------------------------

-- your faction's, and a class's own only for that class (Nighthaven's, druids': #222)
local function Usable(id)
	local n = F.nodes[id]
	if not (n and bit.band(n[5], factionBit) ~= 0) then return false end
	return not n[6] or n[6] == select(2, UnitClass("player"))
end

-- cheapest route by flight length; `knownOnly` keeps to learned flight masters
local function Route(from, to, knownOnly)
	local dist, prev, via, done = { [from] = 0 }, {}, {}, {}
	while true do
		local best, bd
		for id, d in pairs(dist) do
			if not done[id] and (not bd or d < bd) then best, bd = id, d end
		end
		if not best then return end
		if best == to then break end
		done[best] = true
		for _, e in ipairs(edges[best] or {}) do
			local nxt, path = e[1], e[2]
			if Usable(nxt) and (not knownOnly or Known(nxt) or nxt == to) then
				local nd = bd + path[3]
				if not dist[nxt] or nd < dist[nxt] then dist[nxt], prev[nxt], via[nxt] = nd, best, path end
			end
		end
	end
	local legs = {}
	local id = to
	while id ~= from do
		tinsert(legs, 1, via[id])
		id = prev[id]
	end
	return legs
end

local function Clock(secs)
	return ("%d:%02d"):format(math.floor(secs / 60), math.floor(secs % 60))
end

-- a node's name without its zone: "Stormwind, Elwynn", the client's own "暴风城，艾尔文森林" too.
-- The full-width comma is searched as plain text: Lua patterns work on bytes, so a class holding it
-- would cut at one of its three UTF-8 bytes, in the middle of a neighbouring character.
local function Short(name)
	local s = name:match("^[^,]+") or name
	local i = s:find("，", 1, true)
	return i and s:sub(1, i - 1) or s
end

-- each leg's time: measured, or estimated from its length
local function LegTime(path)
	local a, b = F.nodes[path[1]], F.nodes[path[2]]
	local t = mod.db.flightTimes[a[1] .. "|" .. b[1]]
	return t or path[3] / SPEED, t ~= nil
end

local label                     -- the route's caption (a pin with no icon)

local function ClearRoute()
	if routeSet then S.ClearPinSet(routeSet) end
	if selected and pins[selected] then pins[selected].ring:Hide() end
	selected = nil
end

-- the route's legs drawn on the map, with its caption; knownOnly false: it needs flight masters you haven't learned
local function DrawLegs(legs, from, to, knownOnly)
	S.ClearPinSet(routeSet)
	local total, measured, cont = 0, true, F.nodes[from][2]
	local r, g, b = unpack(ROUTE_COLOR)
	local alpha = knownOnly and 0.95 or 0.5
	for _, path in ipairs(legs) do
		local t, m = LegTime(path)
		total = total + t
		measured = measured and m
		local p = path[5]
		local pu, pv = S.FromYards(cont, p[1], p[2])
		for k = 3, #p, 2 do
			local u, v = S.FromYards(cont, p[k], p[k + 1])
			if pu and u then
				local line = S.AddLine(routeSet, pu, pv, u, v, 3, 0.25, 0.16, 0.05, alpha * 0.8)   -- dark edge
				local core = S.AddLine(routeSet, pu, pv, u, v, 1.6, r, g, b, alpha)
				line:SetDrawLayer("ARTWORK", 0)
				core:SetDrawLayer("ARTWORK", 1)
			end
			pu, pv = u, v
		end
	end

	-- the caption, beside the destination
	local du, dv = unpack(nodeAt[to])
	label = S.AddPin(routeSet, du, dv, { texture = "", size = 1 })
	label:EnableMouse(false)
	if not label.caption then           -- pins are pooled: the caption is made once
		label.caption = label:CreateFontString(nil, "OVERLAY", "GameFontNormal")
		label.caption:SetPoint("LEFT", label, "CENTER", 14, 0)
		ns.Look:Font(label.caption, 13, "OUTLINE")
	end
	local fs = label.caption
	local stops = #legs - 1
	local L = ns.L
	fs:SetText(("%s > %s  |cffffffff%s|r%s"):format(
		Short(F.nodes[from][1]), Short(F.nodes[to][1]),
		measured and Clock(total) or L["about %s"]:format(Clock(total)),
		stops > 0 and ("  |cffaaaaaa(" .. (stops == 1 and L["1 stop"] or L["%d stops"]:format(stops)) .. ")|r") or "")
		.. (knownOnly and "" or ("\n|cffff8060" .. L["needs flight masters you haven't learned"] .. "|r")))
end

local function ShowRoute(from, to)
	S.ClearPinSet(routeSet)
	local legs, knownOnly = Route(from, to, true), true
	if not legs then legs, knownOnly = Route(from, to, false), false end
	if not legs then
		ns:Print(ns.L["No flight route from %s to %s."], F.nodes[from][1], F.nodes[to][1])
		return
	end
	-- (the learned-only search lets the ends through unlearned, to keep to learned stops between
	-- them: a route that starts or ends at one you haven't learned still needs it)
	knownOnly = knownOnly and Known(from) and Known(to) and true or false
	DrawLegs(legs, from, to, knownOnly)
end

--------------------------------------------------------------------------------
-- At a flight master (Options' flightMasterMap): this map as the flight map. The game's own flight
-- map stays open but unseen (its hiding ends the talk with the flight master: CloseTaxiMap); the
-- flight masters you can fly to from here are clicked to fly, with the cost, stops and time on
-- hover, and the route drawn. Closing the map closes the flight master too; its "Standard flight
-- map" button puts the game's back for this visit.
--------------------------------------------------------------------------------

local MASTER_ZOOM = 3           -- the view it opens at, on the flight master you're at (flight icons show from 2.5)
local standard                  -- the "Standard flight map" button

-- the game's flight map that's up: the classic one, or retail's (Blizzard_FlightMap)
local function TaxiWindow()
	for _, f in ipairs({ _G.TaxiFrame, _G.FlightMapFrame }) do
		if f and f:IsShown() then return f end
	end
end

-- out of sight but still shown (a hidden one closes the flight master)
local function HideTaxiWindow(f)
	if master.hidden then return end
	master.hidden = { f, f:GetAlpha(), f:GetScale(), f:IsMouseEnabled() }
	f:SetAlpha(0)
	f:SetScale(0.01)
	f:EnableMouse(false)
end

local function RestoreTaxiWindow()
	local h = master.hidden
	if not h then return end
	master.hidden = nil
	h[1]:SetScale(h[3])
	h[1]:SetAlpha(h[2])
	h[1]:EnableMouse(h[4])
end

-- this flight master's list: which slot each node is, and what it is from here (CURRENT, REACHABLE ...)
local function ReadSlots()
	wipe(master.slots)
	wipe(master.bySlot)
	master.here = nil
	local ids = {}
	local mapID = GetTaxiMapID and ns.Safe.Call(GetTaxiMapID)
	if mapID and C_TaxiMap and C_TaxiMap.GetAllTaxiNodes then
		local ok, list = pcall(C_TaxiMap.GetAllTaxiNodes, mapID)
		if ok and type(list) == "table" then
			for _, info in ipairs(list) do
				if type(info) == "table" and info.slotIndex and info.nodeID then ids[info.slotIndex] = info.nodeID end
			end
		end
	end
	local byName = {}
	for id, n in pairs(F.nodes) do byName[n[1]] = id end
	for i = 1, NumTaxiNodes() do
		local kind = TaxiNodeGetType(i)
		local id = ids[i] or byName[TaxiNodeName(i) or ""]
		if id and pins[id] and kind and kind ~= "NONE" then
			master.slots[id] = { slot = i, kind = kind }
			master.bySlot[i] = id
			if kind == "CURRENT" then master.here = id end
		end
	end
end

local function PathBetween(a, b)
	for _, e in ipairs(edges[a] or {}) do
		if e[1] == b then return e[2] end
	end
end

-- the legs the game will fly to a slot, as the network's paths (nil if one isn't in OpenMap's data)
local function GameLegs(slot)
	local n = ns.Safe.Call(GetNumRoutes, slot)
	if type(n) ~= "number" or n < 1 or not TaxiGetNodeSlot then return end
	local legs = {}
	for hop = 1, n do
		local a = master.bySlot[ns.Safe.Call(TaxiGetNodeSlot, slot, hop, true) or 0]
		local b = master.bySlot[ns.Safe.Call(TaxiGetNodeSlot, slot, hop, false) or 0]
		local path = a and b and PathBetween(a, b)
		if not path then return end
		legs[#legs + 1] = path
	end
	return legs
end

local function Money(copper)
	if GetMoneyString then return GetMoneyString(copper, true) end
	return GetCoinTextureString(copper)
end

-- the flight from here to id: its cost, stops and time as lines, and the legs it flies
local function FlightDetails(id)
	local s, L = master.slots[id], ns.L
	local lines = {}
	local cost = ns.Safe.Call(TaxiNodeCost, s.slot)
	if type(cost) == "number" and cost > 0 then lines[#lines + 1] = Money(cost) end
	local legs = GameLegs(s.slot) or Route(master.here, id, true)
	if legs then
		local stops = #legs - 1
		if stops > 0 then lines[#lines + 1] = stops == 1 and L["1 stop"] or L["%d stops"]:format(stops) end
		local total, measured = 0, true
		for _, path in ipairs(legs) do
			local t, m = LegTime(path)
			total, measured = total + t, measured and m
		end
		lines[#lines + 1] = measured and Clock(total) or L["about %s"]:format(Clock(total))
	end
	return lines, legs
end

local function Fly(id, now)
	local s = master.slots[id]
	if not (master.on and s and s.kind == "REACHABLE") then return end
	if mod.db.flightConfirm and not now then
		StaticPopup_Show("OPENMAP_FLY", F.nodes[id][1], table.concat((FlightDetails(id)), "   "),
			{ slot = s.slot, name = ns.Safe.Call(TaxiNodeName, s.slot) })
	else
		TakeTaxiNode(s.slot)
	end
end

StaticPopupDialogs.OPENMAP_FLY = {
	text = ns.L["Fly to %s?"] .. "\n\n%s",
	button1 = YES,
	button2 = NO,
	-- (the flight master's list can change while it's asked: only the same slot, still the same place)
	OnAccept = function(_, data)
		if data and data.name and master.on and ns.Safe.Call(TaxiNodeName, data.slot) == data.name then TakeTaxiNode(data.slot) end
	end,
	timeout = 0,
	whileDead = false,
	hideOnEscape = true,
	preferredIndex = 3,
}

local function MasterEnter(pin)
	local id, L = pin.node, ns.L
	local s = master.slots[id]
	GameTooltip:SetOwner(pin, "ANCHOR_RIGHT")
	GameTooltip:AddLine(F.nodes[id][1], 1, 0.82, 0)
	if id == master.here then
		GameTooltip:AddLine(L["You are here"], unpack(HERE_COLOR))
	elseif s and s.kind == "REACHABLE" then
		local lines, legs = FlightDetails(id)
		for _, line in ipairs(lines) do GameTooltip:AddLine(line, 1, 1, 1) end
		if legs then DrawLegs(legs, master.here, id, true) end
		GameTooltip:AddLine(Gold(L["Click: fly there"]), 0.6, 0.6, 0.6)
		if mod.db.flightConfirm then GameTooltip:AddLine(Gold(L["Shift-click: fly without asking"]), 0.6, 0.6, 0.6) end
	else
		GameTooltip:AddLine(Known(id) and L["No flight there from this flight master"] or L["Not learned"], 0.8, 0.8, 0.8)
	end
	GameTooltip:Show()
end

local function ShowMap()
	-- (the first time in a session the map has no place yet: shown like that, Blizzard's zoom works
	-- out a scale of 0, "Scale must be > 0")
	if WorldMapFrame:GetNumPoints() == 0 or not WorldMapFrame:GetLeft() then
		WorldMapFrame:ClearAllPoints()
		WorldMapFrame:SetPoint("CENTER", UIParent, "CENTER", 0, 0)
	end
	-- (not ShowUIPanel: it would close the flight master's window, and the flight master with it)
	if pcall(WorldMapFrame.Show, WorldMapFrame) then return true end
	master.closing = true
	pcall(WorldMapFrame.Hide, WorldMapFrame)
	master.closing = false
	return false
end

-- the map and the game's flight map back as they were; doesn't end the talk with the flight master
local function CloseMaster()
	if not master.on then RestoreTaxiWindow() return end
	master.on = false
	if standard then standard:Hide() end
	StaticPopup_Hide("OPENMAP_FLY")
	S.ClearPinSet(routeSet)
	if master.shownByUs and WorldMapFrame:IsShown() and not InCombatLockdown() then
		master.closing = true
		WorldMapFrame:Hide()
		master.closing = false
	end
	master.shownByUs = false
	RestoreTaxiWindow()
	if set then
		S.SetPinSetOn(set, mod.db.flight ~= false)
		RefreshLook()
	end
end

local function StandardButton()
	if standard then return standard end
	local parent = WorldMapFrame.ScrollContainer or WorldMapFrame
	standard = CreateFrame("Button", nil, WorldMapFrame, "UIPanelButtonTemplate")
	standard:SetText(ns.L["Standard flight map"])
	standard:SetSize(150, 22)
	standard:SetPoint("BOTTOMLEFT", parent, "BOTTOMLEFT", 8, 8)
	standard:SetFrameLevel(math.min(parent:GetFrameLevel() + 9500, 9900))   -- (over the map's icons, under its menu)
	standard:SetScript("OnClick", function()
		master.skip = true                   -- the game's own until the next flight master
		CloseMaster()
	end)
	return standard
end

-- once the map is up and its flight masters placed: on the one you're at, or (none of this flight
-- master's on OpenMap's map: another continent's) the game's flight map back
local function MasterReady(tries)
	if not master.on then return end
	local stitched = set and mod.IsStitched and mod.IsStitched()
	if not stitched and tries < 20 then C_Timer.After(0.1, function() MasterReady(tries + 1) end) return end
	-- (still not OpenMap's map, e.g. the Gamepad UI's, left to Blizzard: the game's flight map)
	if stitched then ReadSlots() else master.here = nil end
	if not master.here then
		master.skip = true
		CloseMaster()
		return
	end
	RefreshLook()
	local at = nodeAt[master.here]
	if at and mod.ShowNow then mod.ShowNow(at[1], at[2], MASTER_ZOOM) end
end

-- the game's flight map to be this map's: on in Options, not turned down for this visit, out of a fight, and
-- not with the controller view (PadView.lua: its own frames and A presses, not these icons' clicks)
local function Wanted()
	return mod.db.flightMasterMap and not master.skip and WorldMapFrame and not InCombatLockdown()
		and not (mod.PadViewOn and mod.PadViewOn()) and true or false
end

function OpenMaster(frames)
	if master.on or not Wanted() then return end
	local f = TaxiWindow()
	-- (the game's window shows with the event or a frame later, its list filled then too)
	if not f or (NumTaxiNodes() or 0) == 0 then
		if frames < 30 then C_Timer.After(0, function() OpenMaster(frames + 1) end) else RestoreTaxiWindow() end
		return
	end
	HideTaxiWindow(f)
	master.on = true
	master.openedAt, master.reshown = GetTime(), false
	master.shownByUs = not WorldMapFrame:IsShown()
	if master.shownByUs and not ShowMap() then
		master.skip = true
		CloseMaster()
		return
	end
	StandardButton():Show()
	if set then S.SetPinSetOn(set, true) end   -- (Flight masters off: shown here all the same)
	MasterReady(0)
end

-- the map closed by the player while it's the flight map: the flight master closes too
local function OnMapHide()
	if not master.on or master.closing then return end
	-- (the map can hide itself the first time it shows in a session, by its own layout code: shown again, once)
	if master.openedAt and GetTime() - master.openedAt < 1.5 and not master.reshown then
		master.reshown = true
		C_Timer.After(0, function()
			if master.on and not WorldMapFrame:IsShown() and not InCombatLockdown() then ShowMap() end
		end)
		return
	end
	CloseMaster()
	CloseTaxiMap()
end

-- the game's flight map hidden as it shows, before it's seen
local hookedWindows = {}
local function HookTaxiWindows()
	for _, f in ipairs({ _G.TaxiFrame, _G.FlightMapFrame }) do
		if f and not hookedWindows[f] then
			hookedWindows[f] = true
			f:HookScript("OnShow", function(self)
				if Wanted() then
					HideTaxiWindow(self)
				end
			end)
		end
	end
end

local function NodeClick(pin)
	if master.on then return Fly(pin.node, IsShiftKeyDown()) end
	local id = pin.node
	if not selected or selected == id then
		ClearRoute()
		selected = id
		pin.ring:Show()
	else
		local from = selected
		pins[from].ring:Hide()
		selected = nil
		ShowRoute(from, id)
	end
end

local function NodeEnter(pin)
	if master.on then return MasterEnter(pin) end
	local n = F.nodes[pin.node]
	GameTooltip:SetOwner(pin, "ANCHOR_RIGHT")
	GameTooltip:AddLine(n[1], 1, 0.82, 0)
	GameTooltip:AddLine(Known(pin.node) and ns.L["Learned"] or ns.L["Not learned"], 0.8, 0.8, 0.8)
	if selected and selected ~= pin.node then
		local legs = Route(selected, pin.node, true) or Route(selected, pin.node, false)
		if legs then
			local total = 0
			for _, path in ipairs(legs) do total = total + LegTime(path) end
			GameTooltip:AddLine(ns.L["From %s: about %s"]:format(Short(F.nodes[selected][1]), Clock(total)), 1, 1, 1)
		end
		GameTooltip:AddLine(Gold(ns.L["Click: show the route"]), 0.6, 0.6, 0.6)
	else
		GameTooltip:AddLine(Gold(ns.L["Click: pick it, then click another flight master for the route and its time"]), 0.6, 0.6, 0.6)
	end
	GameTooltip:Show()
end

local function NodeLeave()
	GameTooltip_Hide()
	if master.on then S.ClearPinSet(routeSet) end   -- (the hovered flight's route)
end

--------------------------------------------------------------------------------
-- Build (once the stitched map exists)
--------------------------------------------------------------------------------

function mod:BuildFlights()
	if set or not F or not S.IsBuilt() then return end
	local faction = UnitFactionGroup("player")
	factionBit = faction == "Horde" and 2 or 1
	set = S.PinSet("flight", 2.5, 2)
	routeSet = S.PinSet("route", 1, 1)
	for _, path in ipairs(F.paths) do
		edges[path[1]] = edges[path[1]] or {}
		tinsert(edges[path[1]], { path[2], path })
	end
	for id, n in pairs(F.nodes) do
		if Usable(id) then
			local u, v = S.FromYards(n[2], n[3], n[4])
			if u then
				nodeAt[id] = { u, v }
				local look = { atlas = NODE_LOOK.atlas, texture = NODE_LOOK.texture, size = SIZE_KNOWN }
				local pin = S.AddPin(set, u, v, look)
				pin.node = id
				-- (a dark outline: the boot again, in black, a little bigger, under it)
				pin.shadow = pin.shadow or pin:CreateTexture(nil, "BACKGROUND")
				pin.shadow:ClearAllPoints()
				pin.shadow:SetPoint("TOPLEFT", -3, 3)
				pin.shadow:SetPoint("BOTTOMRIGHT", 3, -3)
				S.Look(pin.shadow, look)
				pin.shadow:SetVertexColor(0, 0, 0)
				pin.shadow:Show()
				pin.ring = pin:CreateTexture(nil, "OVERLAY")
				pin.ring:SetPoint("CENTER")
				pin.ring:SetSize(30, 30)
				S.Look(pin.ring, { atlas = "Waypoint-MapPin-Untracked", texture = "Interface\\Minimap\\Ping\\ping5" })
				pin.ring:SetVertexColor(1, 0.85, 0.3)
				pin.ring:Hide()
				pin:SetScript("OnEnter", NodeEnter)
				pin:SetScript("OnLeave", NodeLeave)
				pin.OnClick = NodeClick
				pins[id] = pin
			end
		end
	end
	RefreshLook()
end

function mod:ClearFlightRoute() ClearRoute() end

-- /openmap forgetflights: the flight masters remembered as learned, forgotten for this character (one
-- wrongly counted stays learned otherwise, and route planners use the list: #153); the next flight
-- master's map learns the real ones again. (What the game itself reports as found isn't stored: kept)
function mod:ForgetFlights()
	if mod.char then mod.char.flightsKnown = {} end
	if set then RefreshLook() end
	ns:Print(ns.L["Learned flight paths forgotten for this character: talk to a flight master to learn the ones you have again."])
end
function mod.RefreshFlightsFound() if set then RefreshLook() end end
-- (WorldMap.lua's Refresh: the flight masters shown while this map is a flight master's, Flight masters off too)
function mod.FlightMasterOpen() return master.on and true or false end

-- /openmap status: why flight masters might not show (#216)
function mod.FlightStatus()
	local data, placed, known, shown = 0, 0, 0, 0
	for _ in pairs(F and F.nodes or {}) do data = data + 1 end
	for id, pin in pairs(pins) do
		placed = placed + 1
		if Known(id) then known = known + 1 end
		if pin:IsShown() then shown = shown + 1 end
	end
	return ("Flight masters: %s; %d in the data, %d placed for %s, %d learned, %d of them shown (Only places you've found %s)."):format(
		mod.db.flight == false and "turned off" or "on", data, placed,
		factionBit == 2 and "the Horde" or factionBit == 1 and "the Alliance" or "nobody yet (the map isn't built)",
		known, shown, mod.db.foundOnly and "on" or "off")
end

function mod:SetupFlights()
	-- (those remembered by 0.7.5 and before had DISTANT's unlearned ones in: forgotten once, and counted again at
	-- the next flight master)
	local c = mod.char
	if c and c.flightsKnownV ~= 2 then c.flightsKnown, c.flightsKnownV = nil, 2 end
	ns.RegisterEvent(mod, "TAXIMAP_OPENED", OnTaxiMap)
	ns.RegisterEvent(master, "TAXIMAP_CLOSED", function()
		master.skip = nil
		CloseMaster()
	end)
	-- (retail's flight map is load-on-demand: hooked once it's loaded)
	ns.RegisterEvent(master, "ADDON_LOADED", HookTaxiWindows)
	HookTaxiWindows()
	if WorldMapFrame then WorldMapFrame:HookScript("OnHide", OnMapHide) end
	ns.RegisterEvent(mod, "TAXI_NODE_STATUS_CHANGED", function() if set then RefreshLook() end end)
	if WorldMapFrame then WorldMapFrame:HookScript("OnShow", function() if set then RefreshLook() end end) end
	if TakeTaxiNode then hooksecurefunc("TakeTaxiNode", OnTakeTaxi) end
end
