"""Flight masters' learned state, and the map as the flight master's flight map (Map/Flights.lua), against a
stubbed client; run with python -P tools/offline-test/flights.py. Needs lupa.

Pass --diagnose to simulate one character whose locked flight points are marked learned."""
from pathlib import Path
import sys
import unittest

from lupa.lua51 import LuaRuntime

ROOT = Path(__file__).resolve().parents[2] / "OpenMap"
FLIGHTS = (ROOT / "Map/Flights.lua").read_text(encoding="utf-8")

STUB = r"""
local function Frame()
	local f = { shown = true }
	function f:SetShown(on) self.shown = on and true or false end
	function f:IsShown() return self.shown end
	function f:Show() self.shown = true end
	function f:Hide() self.shown = false end
	function f:CreateTexture()
		local t = Frame()
		function t:SetDesaturated(on) self.desaturated = on end
		for _, k in ipairs({ "SetPoint", "ClearAllPoints", "SetSize" }) do t[k] = function() end end
		function t:SetVertexColor(r, g, b) self.color = { r, g, b } end
		function t:SetAlpha(a) self.alpha = a end
		return t
	end
	function f:SetScript(event, fn) self[event] = fn end
	function f:HookScript(event, fn)
		local was = self[event]
		self[event] = function(...) if was then was(...) end fn(...) end
	end
	f.alpha, f.scale, f.mouse = 1, 1, true
	function f:SetAlpha(a) self.alpha = a end
	function f:GetAlpha() return self.alpha end
	function f:SetScale(s) self.scale = s end
	function f:GetScale() return self.scale end
	function f:EnableMouse(on) self.mouse = on end
	function f:IsMouseEnabled() return self.mouse end
	function f:CreateFontString()
		local t = Frame()
		function t:SetText(text) self.text = text end
		return t
	end
	for _, k in ipairs({ "SetSize", "SetPoint", "ClearAllPoints", "SetText", "SetFrameLevel", "SetDrawLayer" }) do f[k] = function() end end
	function f:GetFrameLevel() return 1 end
	return f
end
function ShowFrame(f) f.shown = true if f.OnShow then f.OnShow(f) end end
function HideFrame(f) f.shown = false if f.OnHide then f.OnHide(f) end end
S = {}
function S.IsBuilt() return true end
local pinSets = {}
function S.PinSet(key)
	local set = { pins = {} }
	pinSets[key] = set
	return set
end
function S.AddPin(set, u, v, look) local p = Frame() p.Icon = p:CreateTexture() p.u, p.v = u, v set.pins[#set.pins + 1] = p return p end
function S.FromYards(c, x, y) return x / 1000, y / 1000 end
function S.Look() end
routeLines = 0
function S.ClearPinSet(set) if set == pinSets.route then routeLines = 0 end end
function S.AddLine() routeLines = routeLines + 1 return Frame() end
function S.SetPinSetOn(set, on) set.on = on end
function FlightSetOn() return pinSets.flight.on end
setmetatable(S, { __index = function() return function() end end })
mod = { defaults = {}, db = { flight = true, foundOnly = false }, char = { flightsKnownV = 2 } }
ns = { MapStitch = S, MapFlights = {
	nodes = { [1] = { "Crossroads, The Barrens", 1, 0, 0, 3 }, [2] = { "Orgrimmar, Durotar", 1, 0, 0, 3 } },
	paths = {} },
	L = setmetatable({}, { __index = function(_, k) return k end }), Safe = { Call = function(f, ...) return f(...) end },
	Look = { Font = function() end } }
function ns:GetModule() return mod end
closeEvents = {}
function ns.RegisterEvent(owner, e, fn) if e == "TAXIMAP_CLOSED" then closeEvents[e] = fn else events[e] = fn end end
function ns:Print() end
events = {}
-- the game's world-map list has one discovered and one undiscovered node
taxi = { { nodeID = 1, isUndiscovered = true, name = "Crossroads, The Barrens" }, { nodeID = 2, isUndiscovered = false, name = "Orgrimmar, Durotar" } }
C_TaxiMap = { GetTaxiNodesForMap = function() return taxi end }
local taxiRows = {}
function NumTaxiNodes() return #taxiRows end
function TaxiNodeName(i) return ns.MapFlights.nodes[taxiRows[i].id][1] end
function TaxiNodeGetType(i) return taxiRows[i].kind end
function OpenTaxiMap(...)
	taxiRows = { ... }
	events.TAXIMAP_OPENED()
end
-- a flight master's window shown, as the game does: its event, then the window
function TalkToFlightMaster(window, ...)
	taxiRows = { ... }
	window = window or TaxiFrame
	ShowFrame(window)
	events.TAXIMAP_OPENED()
	RunTimers()
end
function LeaveFlightMaster(window)
	HideFrame(window or TaxiFrame)
	closeEvents.TAXIMAP_CLOSED()
end
function FlightPin(id)
	for _, pin in ipairs(pinSets.flight.pins) do
		if pin.node == id then return pin end
	end
end
timers = {}
C_Timer = { After = function(_, fn) timers[#timers + 1] = fn end }
function RunTimers()
	for _ = 1, 100 do
		local list = timers
		if #list == 0 then return end
		timers = {}
		for _, fn in ipairs(list) do fn() end
	end
end
now = 100
function GetTime() return now end
function InCombatLockdown() return false end
shift = false
function IsShiftKeyDown() return shift end
-- the flight master's own list: slot -> its cost, and the slots of each hop (from, to)
taxiCost, taxiHops = {}, {}
function TaxiNodeCost(i) return taxiCost[i] or 0 end
function GetNumRoutes(i) return taxiHops[i] and #taxiHops[i] or 0 end
function TaxiGetNodeSlot(i, hop, src) local h = taxiHops[i][hop] return src and h[1] or h[2] end
flown, closedTaxi = {}, 0
function TakeTaxiNode(i) flown[#flown + 1] = i end
function CloseTaxiMap() closedTaxi = closedTaxi + 1 end
function GetMoneyString(c) return c .. "c" end
popups = {}
StaticPopupDialogs = {}
function StaticPopup_Show(which, a, b, data) popups[#popups + 1] = { which = which, a = a, b = b, data = data } return {} end
function StaticPopup_Hide() end
YES, NO = "Yes", "No"
UIParent = Frame()
made = {}
function CreateFrame() local f = Frame() made[#made + 1] = f return f end
function FlightButton() return made[#made] end
WorldMapFrame = Frame()
WorldMapFrame.shown = false
WorldMapFrame.ScrollContainer = Frame()
function WorldMapFrame:GetNumPoints() return 1 end
function WorldMapFrame:GetLeft() return 0 end
TaxiFrame = Frame()
TaxiFrame.shown = false
shownAt = nil
mod.IsStitched = function() return true end
mod.ShowNow = function(u, v, zoom) shownAt = { u, v, zoom } end
function UnitFactionGroup() return "Horde" end
function UnitClass() return "Warrior", "WARRIOR" end
function hooksecurefunc() end
GameTooltip = {}
function GameTooltip:SetOwner() self.lines = {} end
function GameTooltip:AddLine(text) self.lines[#self.lines + 1] = text end
function GameTooltip:Show() end
GameTooltip_Hide = function() end
function FlightPinState(id)
	for _, pin in ipairs(pinSets.flight.pins) do
		if pin.node == id then
			pin.OnEnter(pin)
			return pin:IsShown(), pin.Icon.desaturated, GameTooltip.lines[2]
		end
	end
end
bit = { band = function(a, b) local r, p = 0, 1 while a > 0 and b > 0 do if a % 2 == 1 and b % 2 == 1 then r = r + p end a, b, p = math.floor(a / 2), math.floor(b / 2), p * 2 end return r end }
tinsert, wipe = table.insert, function(t) for k in pairs(t) do t[k] = nil end return t end
"""


def load_flights(client="Forever", before=""):
    lua = LuaRuntime(unpack_returned_tuples=True)
    lua.execute(STUB)
    lua.globals().ns.Client = client
    lua.execute(before)
    lua.execute("local f = assert(loadstring(...)) f('OpenMap', ns)", FLIGHTS)
    lua.execute("mod:SetupFlights() mod:BuildFlights()")
    return lua


class FlightTests(unittest.TestCase):
    def setUp(self):
        self.lua = load_flights()
        self.pin_state = self.lua.globals().FlightPinState

    def test_world_map_flags_before_a_taxi_scan(self):
        self.assertEqual(self.pin_state(1), (True, True, "Not learned"))
        self.assertEqual(self.pin_state(2), (True, False, "Learned"))

    def test_taxi_map_marks_this_characters_pins_and_found_only_filters_them(self):
        self.lua.execute('OpenTaxiMap({ id = 1, kind = "CURRENT" }, { id = 2, kind = "DISTANT" })')
        self.assertEqual(self.pin_state(1), (True, False, "Learned"))
        self.assertEqual(self.pin_state(2), (True, True, "Not learned"))

        self.lua.execute("mod.db.foundOnly = true mod.RefreshFlightsFound()")
        self.assertEqual(self.pin_state(1), (True, False, "Learned"))
        self.assertEqual(self.pin_state(2), (False, True, "Not learned"))

    def test_taxi_map_keeps_learned_points_absent_from_later_scans(self):
        self.lua.execute('OpenTaxiMap({ id = 1, kind = "CURRENT" })')
        self.lua.execute('OpenTaxiMap({ id = 2, kind = "REACHABLE" })')
        self.lua.execute("OpenTaxiMap()")
        self.assertEqual(self.pin_state(1), (True, False, "Learned"))
        self.assertEqual(self.pin_state(2), (True, False, "Learned"))

    def test_taxi_map_records_an_uncached_unreachable_point(self):
        self.lua.execute('OpenTaxiMap({ id = 1, kind = "CURRENT" })')
        saved = 'mod.char.flightsKnown["Orgrimmar, Durotar"]'
        self.assertIsNone(self.lua.eval(saved))

        self.lua.execute('OpenTaxiMap({ id = 1, kind = "CURRENT" }, { id = 2, kind = "UNREACHABLE" })')
        self.assertIs(self.lua.eval(saved), True)
        self.assertEqual(self.pin_state(2), (True, False, "Learned"))

    def test_taxi_map_prefers_a_learned_row_when_names_match(self):
        reachable = '{ id = 1, kind = "REACHABLE" }'
        distant = '{ id = 2, kind = "DISTANT" }'
        for first, second in ((reachable, distant), (distant, reachable)):
            with self.subTest(first=first, second=second):
                lua = load_flights()
                lua.execute("""
                    ns.MapFlights.nodes[2][1] = taxi[1].name
                    taxi[2].name = taxi[1].name
                """)
                lua.execute(f"OpenTaxiMap({first}, {second})")
                self.assertIs(lua.eval('mod.char.flightsKnown["Crossroads, The Barrens"]'), True)

    def test_taxi_map_clears_a_saved_point_reported_as_distant(self):
        self.lua.execute('OpenTaxiMap({ id = 1, kind = "CURRENT" }, { id = 2, kind = "REACHABLE" })')
        self.assertEqual(self.pin_state(2), (True, False, "Learned"))
        self.lua.execute('OpenTaxiMap({ id = 1, kind = "CURRENT" }, { id = 2, kind = "UNREACHABLE" })')
        self.assertEqual(self.pin_state(2), (True, False, "Learned"))
        self.lua.execute('mod.db.foundOnly = true OpenTaxiMap({ id = 1, kind = "CURRENT" }, { id = 2, kind = "DISTANT" })')
        self.assertIsNone(self.lua.eval('mod.char.flightsKnown["Orgrimmar, Durotar"]'))
        self.assertEqual(self.pin_state(1), (True, False, "Learned"))
        self.assertEqual(self.pin_state(2), (False, True, "Not learned"))

        self.lua.execute('OpenTaxiMap({ id = 1, kind = "CURRENT" }, { id = 2, kind = "REACHABLE" })')
        self.assertEqual(self.pin_state(2), (True, False, "Learned"))

    def test_retail_keeps_a_saved_point_reported_as_distant(self):
        lua = load_flights("Retail")
        lua.execute('OpenTaxiMap({ id = 1, kind = "CURRENT" }, { id = 2, kind = "REACHABLE" })')
        lua.execute('OpenTaxiMap({ id = 1, kind = "CURRENT" }, { id = 2, kind = "DISTANT" })')
        self.assertEqual(lua.globals().FlightPinState(2), (True, False, "Learned"))


# three Horde flight masters a line apart: Crossroads - Orgrimmar - Thunder Bluff; Thunder Bluff only through Orgrimmar
NETWORK = """
    ns.MapFlights.nodes[1][3], ns.MapFlights.nodes[1][4] = 100, 100
    ns.MapFlights.nodes[2][3], ns.MapFlights.nodes[2][4] = 400, 100
    ns.MapFlights.nodes[3] = { "Thunder Bluff, Mulgore", 1, 700, 100, 3 }
    ns.MapFlights.nodes[4] = { "Stormwind, Elwynn", 0, 0, 0, 1 }
    local function path(a, b, len) return { a, b, len, 0, { 0, 0, 1, 1 } } end
    ns.MapFlights.paths = { path(1, 2, 300), path(2, 1, 300), path(2, 3, 300), path(3, 2, 300) }
    mod.db.flightTimes = {}
"""
# the flight master at Crossroads (slot 1): Orgrimmar a direct flight (slot 2), Thunder Bluff a stop on (slot 3)
AT_CROSSROADS = '{ id = 1, kind = "CURRENT" }, { id = 2, kind = "REACHABLE" }, { id = 3, kind = "REACHABLE" }'


class FlightMasterMapTests(unittest.TestCase):
    """Options' "Use as flight master map": the map as the flight map, the game's kept open unseen"""

    def setUp(self):
        self.lua = self.load()

    def load(self, client="Forever", on=True):
        lua = load_flights(client, NETWORK)
        lua.execute(f"mod.db.flightMasterMap = {'true' if on else 'false'} mod.db.flightConfirm = true")
        lua.execute("taxiCost = { [2] = 120, [3] = 250 } taxiHops = { [2] = { { 1, 2 } }, [3] = { { 1, 2 }, { 2, 3 } } }")
        return lua

    def tooltip(self, lua, node):
        lua.execute(f"FlightPin({node}).OnEnter(FlightPin({node}))")
        return list(lua.eval("GameTooltip.lines").values())

    def test_off_leaves_the_game_flight_map_and_the_route_planner(self):
        lua = self.load(on=False)
        lua.execute(f"TalkToFlightMaster(nil, {AT_CROSSROADS})")
        self.assertEqual(lua.eval("TaxiFrame.alpha"), 1)
        self.assertFalse(lua.eval("WorldMapFrame.shown"))
        lua.execute("FlightPin(2).OnClick(FlightPin(2))")
        self.assertEqual(lua.eval("#flown"), 0)
        self.assertEqual(lua.eval("#popups"), 0)

    def test_opens_the_map_on_this_flight_master_with_the_game_one_kept_open_unseen(self):
        lua = self.lua
        lua.execute(f"TalkToFlightMaster(nil, {AT_CROSSROADS})")
        self.assertTrue(lua.eval("TaxiFrame.shown"))           # (hiding it would close the flight master)
        self.assertEqual(lua.eval("TaxiFrame.alpha"), 0)
        self.assertFalse(lua.eval("TaxiFrame.mouse"))
        self.assertTrue(lua.eval("WorldMapFrame.shown"))
        self.assertEqual(tuple(lua.eval("shownAt").values()), (0.1, 0.1, 3))
        # here in red, those you can fly to as they are
        self.assertTrue(lua.eval("FlightPin(1).Icon.desaturated"))
        self.assertEqual(lua.eval("FlightPin(1).Icon.color[2]"), 0.22)
        self.assertFalse(lua.eval("FlightPin(2).Icon.desaturated"))

    def test_hover_shows_cost_stops_time_and_route(self):
        lua = self.lua
        lua.execute(f"TalkToFlightMaster(nil, {AT_CROSSROADS})")
        self.assertEqual(self.tooltip(lua, 1), ["Crossroads, The Barrens", "You are here"])
        self.assertEqual(self.tooltip(lua, 2),
                         ["Orgrimmar, Durotar", "120c", "about 0:10", "Click: fly there", "Shift-click: fly without asking"])
        self.assertGreater(lua.eval("routeLines"), 0)
        lua.execute("FlightPin(3).OnLeave(FlightPin(3))")
        self.assertEqual(lua.eval("routeLines"), 0)
        # a measured leg's time is the measured one
        lua.execute('mod.db.flightTimes["Crossroads, The Barrens|Orgrimmar, Durotar"] = 42')
        self.assertEqual(self.tooltip(lua, 3),
                         ["Thunder Bluff, Mulgore", "250c", "1 stop", "about 0:52", "Click: fly there", "Shift-click: fly without asking"])

    def test_click_asks_then_flies_and_shift_click_flies_at_once(self):
        lua = self.lua
        lua.execute(f"TalkToFlightMaster(nil, {AT_CROSSROADS})")
        lua.execute("FlightPin(3).OnClick(FlightPin(3))")
        self.assertEqual(lua.eval("#flown"), 0)
        self.assertEqual(lua.eval("popups[1].which"), "OPENMAP_FLY")
        self.assertEqual(lua.eval("popups[1].a"), "Thunder Bluff, Mulgore")
        lua.execute("StaticPopupDialogs.OPENMAP_FLY.OnAccept(nil, popups[1].data)")
        self.assertEqual(list(lua.eval("flown").values()), [3])
        lua.execute("shift = true FlightPin(2).OnClick(FlightPin(2))")
        self.assertEqual(list(lua.eval("flown").values()), [3, 2])
        # where you are: nothing to fly to
        lua.execute("FlightPin(1).OnClick(FlightPin(1))")
        self.assertEqual(lua.eval("#flown"), 2)

    def test_closing_the_map_closes_the_flight_master_and_puts_its_window_back(self):
        lua = self.lua
        lua.execute(f"TalkToFlightMaster(nil, {AT_CROSSROADS})")
        lua.execute("now = now + 5 HideFrame(WorldMapFrame)")
        self.assertEqual(lua.eval("closedTaxi"), 1)
        self.assertEqual(lua.eval("TaxiFrame.alpha"), 1)
        self.assertTrue(lua.eval("TaxiFrame.mouse"))
        # and the map's icons are the route planner's again
        lua.execute("LeaveFlightMaster() FlightPin(2).OnClick(FlightPin(2))")
        self.assertEqual(lua.eval("#popups"), 0)
        self.assertFalse(lua.eval("FlightPin(1).Icon.desaturated"))

    def test_standard_flight_map_button_for_this_visit(self):
        lua = self.lua
        lua.execute(f"TalkToFlightMaster(nil, {AT_CROSSROADS})")
        self.assertTrue(lua.eval("WorldMapFrame.shown"))
        lua.execute("FlightButton().OnClick()")
        self.assertFalse(lua.eval("WorldMapFrame.shown"))
        self.assertEqual(lua.eval("closedTaxi"), 0)          # (the flight master stays open)
        self.assertEqual(lua.eval("TaxiFrame.alpha"), 1)
        # the next flight master: the map again
        lua.execute("LeaveFlightMaster()")
        lua.execute(f"TalkToFlightMaster(nil, {AT_CROSSROADS})")
        self.assertTrue(lua.eval("WorldMapFrame.shown"))
        self.assertEqual(lua.eval("TaxiFrame.alpha"), 0)

    def test_flight_masters_off_shows_them_at_a_flight_master_only(self):
        lua = self.lua
        lua.execute("mod.db.flight = false")
        lua.execute(f"TalkToFlightMaster(nil, {AT_CROSSROADS})")
        self.assertTrue(lua.eval("WorldMapFrame.shown"))
        self.assertTrue(lua.eval("FlightSetOn()"))
        self.assertTrue(lua.eval("mod.FlightMasterOpen()"))     # (WorldMap.lua's Refresh keeps them on meanwhile)
        lua.execute("LeaveFlightMaster()")
        self.assertFalse(lua.eval("FlightSetOn()"))
        self.assertFalse(lua.eval("mod.FlightMasterOpen()"))

    def test_a_map_left_to_blizzard_or_the_controller_view_keeps_the_game_one(self):
        lua = self.lua
        lua.execute("mod.IsStitched = function() return false end")     # (the Gamepad UI's map, left to Blizzard)
        lua.execute(f"TalkToFlightMaster(nil, {AT_CROSSROADS})")
        self.assertFalse(lua.eval("WorldMapFrame.shown"))
        self.assertEqual(lua.eval("TaxiFrame.alpha"), 1)
        lua = self.load()
        lua.execute("mod.PadViewOn = function() return true end")
        lua.execute(f"TalkToFlightMaster(nil, {AT_CROSSROADS})")
        self.assertFalse(lua.eval("WorldMapFrame.shown"))
        self.assertEqual(lua.eval("TaxiFrame.alpha"), 1)

    def test_a_flight_master_not_on_the_map_keeps_the_game_one(self):
        lua = self.lua
        lua.execute('TalkToFlightMaster(nil, { id = 4, kind = "CURRENT" })')
        self.assertFalse(lua.eval("WorldMapFrame.shown"))
        self.assertEqual(lua.eval("TaxiFrame.alpha"), 1)

    def test_retail_flight_map_frame(self):
        lua = self.load("Retail")
        lua.execute("FlightMapFrame = CreateFrame() FlightMapFrame.shown = false events.ADDON_LOADED()")
        lua.execute(f"TalkToFlightMaster(FlightMapFrame, {AT_CROSSROADS})")
        self.assertEqual(lua.eval("FlightMapFrame.alpha"), 0)
        self.assertTrue(lua.eval("WorldMapFrame.shown"))
        self.assertEqual(self.tooltip(lua, 2)[1], "120c")
        lua.execute("LeaveFlightMaster(FlightMapFrame)")
        self.assertEqual(lua.eval("FlightMapFrame.alpha"), 1)
        self.assertFalse(lua.eval("WorldMapFrame.shown"))


def diagnose():
    lua = load_flights()
    lua.execute("""
        mod.db.foundOnly = true
        taxi[1].isUndiscovered = false
        taxi[3] = { nodeID = 99, isUndiscovered = true }
        mod.RefreshFlightsFound()
    """)
    cases = [
        ("Before opening the taxi map", ""),
        ("Taxi map gives no rows", "OpenTaxiMap()"),
        (
            "Taxi map reports Orgrimmar as DISTANT",
            'OpenTaxiMap({ id = 1, kind = "CURRENT" }, { id = 2, kind = "DISTANT" })',
        ),
        (
            "Taxi map reports Orgrimmar as UNREACHABLE",
            'OpenTaxiMap({ id = 1, kind = "CURRENT" }, { id = 2, kind = "UNREACHABLE" })',
        ),
        (
            "Later taxi map reports Orgrimmar as DISTANT",
            'OpenTaxiMap({ id = 1, kind = "CURRENT" }, { id = 2, kind = "DISTANT" })',
        ),
    ]
    for label, update in cases:
        lua.execute(update)
        print(label)
        print(f"  {lua.eval('mod.FlightStatus()')}")
        shown, _, state = lua.globals().FlightPinState(2)
        print(f"  Orgrimmar is {'shown' if shown else 'hidden'} and says {state}.")


if __name__ == "__main__":
    if sys.argv[1:] == ["--diagnose"]:
        diagnose()
    else:
        unittest.main()
