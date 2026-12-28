"""Which of OpenMap's maps is on screen, on the controller view (API.lua and PadView.lua together) in
Lua 5.1: python -P tools/offline-test/padshowing.py.

With the game's Gamepad UI the map is OpenMap's controller view: other addons are told when it's on
screen and when it goes (OpenMapAPI.Showing, "OpenMap_Showing"). Against a stubbed stitch and a
stand-in for Blizzard's map; Showing()'s own answers are showing.py's.
"""
from pathlib import Path
import unittest

from lupa.lua51 import LuaRuntime


ROOT = Path(__file__).resolve().parents[2] / "OpenMap"

STUB = r"""
NOW, frames, events, told, errors = 1000, {}, {}, {}, {}
GetTime = function() return NOW end
wipe = function(t) for k in pairs(t) do t[k] = nil end return t end
tinsert, tremove = table.insert, table.remove
GetPlayerFacing = function() return 0 end
geterrorhandler = function() return function(err) errors[#errors + 1] = tostring(err) end end
securecallfunction = function(fn, ...) return fn(...) end
C_Timer = { After = function() end }
Enum = { UIMapType = { Continent = 2, Zone = 3 } }
-- (Blizzard's map is loaded: what waits for it runs at once)
EventUtil = { ContinueOnAddOnLoaded = function(_, fn) fn() end }

NOOP = { __index = function() return function() end end }
local function Region() return setmetatable({}, NOOP) end
local function Frame(parent)
	local f = { scripts = {}, hooks = {}, shown = true, parent = parent }
	function f:SetScript(k, fn) self.scripts[k] = fn end
	function f:GetScript(k) return self.scripts[k] end
	function f:HookScript(k, fn) self.hooks[k] = self.hooks[k] or {} table.insert(self.hooks[k], fn) end
	function f:Run(k, ...) for _, fn in ipairs(self.hooks[k] or {}) do fn(self, ...) end end
	function f:Show() if not self.shown then self.shown = true self:Run("OnShow") end end
	function f:Hide() if self.shown then self.shown = false self:Run("OnHide") end end
	function f:IsShown() return self.shown end
	function f:IsVisible() return self.shown end
	function f:GetParent() return self.parent end
	function f:GetFrameLevel() return 1 end
	function f:GetWidth() return 1000 end
	function f:GetHeight() return 600 end
	function f:GetRect() return 0, 0, 1000, 600 end
	function f:GetEffectiveScale() return 1 end
	function f:CreateTexture() return Region() end
	function f:CreateFontString() return Region() end
	frames[#frames + 1] = f
	return setmetatable(f, NOOP)
end
CreateFrame = function(_, _, parent) return Frame(parent) end
-- (as the game's: the hook after the function, each time)
hooksecurefunc = function(t, name, post)
	local fn = t[name]
	t[name] = function(...) local a, b, c = fn(...) post(...) return a, b, c end
end

-- Blizzard's map, on Elwynn Forest, and its controller cursor in the middle of the view
WorldMapFrame = Frame()
WorldMapFrame.shown = false
WorldMapFrame.ScrollContainer = Frame(WorldMapFrame)
WorldMapFrame.ScrollContainer.Child = Frame(WorldMapFrame.ScrollContainer)
WorldMapFrame.ScrollContainer.gamepadScrollSpeed = false   -- (the cursor away from the view's edges)
WorldMapFrame.GamepadTryPlaceWaypoint = false
function WorldMapFrame:GetCanvas() return self.ScrollContainer.Child end
function WorldMapFrame:GetMapID() return 1429 end
function WorldMapFrame:IsCanvasGamepadFocus() return true end
function WorldMapFrame:NavigateToGamepadCursor() end
function WorldMapFrame:NavigateToParentMap() end
SoftCursor = Frame()
function SoftCursor:GetRect() return 500, 300, 0, 0 end

C_Map = {
	GetBestMapForUnit = function() end,
	GetMapInfo = function(id) if id == 1429 then return { mapType = 3 } end end,   -- (Elwynn Forest: a zone)
}

S = setmetatable({ WORLD = 947 }, NOOP)
local isBuilt = false
function S.IsBuilt() return isBuilt end
function S.Build() isBuilt = true end
function S.Layout() return true end
function S.Size() return 2000, 1000 end
-- (Elwynn Forest round the middle of the world, where the view opens)
function S.Rect(id)
	if id == 947 then return 0, 1, 0, 1 end
	if id == 1429 then return 0.4, 0.6, 0.45, 0.65 end
end
function S.ChainAt() return { 947, 1429 } end
function S.ArtSize() return 400, 200 end
function S.Stitched() return 1 end
function S.GetPinSet() end
-- pin sets as Stitch.lua's: a set's pins handed out again after it's cleared (the last back first), their
-- scripts and OnClick taken off as each is handed out
local pool = {}
function S.PinSet(key, minZoom, level) return { key = key, pins = {} } end
function S.AddPin(set, u, v, look)
	local pin = table.remove(pool) or { made = true }
	pin.u, pin.v, pin.look, pin.scripts, pin.OnClick = u, v, look, {}, nil
	function pin:SetScript(k, fn) self.scripts[k] = fn end
	function pin:GetScript(k) return self.scripts[k] end
	function pin:IsVisible() return true end
	function pin:LockHighlight() end
	function pin:UnlockHighlight() end
	set.pins[#set.pins + 1] = pin
	return pin
end
function S.ClearPinSet(set)
	for _, pin in ipairs(set.pins) do pool[#pool + 1] = pin end
	wipe(set.pins)
end
function S.SetPinSetOn() end
-- (the pin under the controller's cursor: the test's)
S.PinAt = function() return underCursor end

mod = { db = { padView = true }, enabled = false }
function mod.PadUI() return true end
function mod.IsStitched() return false end      -- (OpenMap's usual map isn't set up with the Gamepad UI)
function mod.Refresh() end
function mod.Unexplored() return "show" end
ns = { MapStitch = S, L = setmetatable({}, { __index = function(_, k) return k end }) }
function ns:GetModule() return mod end
function ns:Print() end
function ns.RegisterEvent(_, event, fn) events[event] = fn end
ns.Safe = { IsSecret = function() return false end,
	XY = function(p) if type(p) ~= "table" then return end if p.GetXY then return p:GetXY() end return p.x, p.y end,
	Call = function(fn, ...) local ok, v = pcall(fn, ...) if ok then return v end end,
	PlayerPos = function() end }

function Tick() for _, f in ipairs(frames) do if f.shown and f.scripts.OnUpdate then f.scripts.OnUpdate(f, 0.1) end end end
-- the map opened and a frame drawn: the view built, its cursor seen
function Open()
	mod.StartPadView()
	WorldMapFrame:Show()
	Tick()
end
"""


class PadShowingTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute(STUB)
        # (as the toc loads them: the libraries, the controller view, then the API)
        for rel in ("Libs/LibStub/LibStub.lua", "Libs/CallbackHandler-1.0/CallbackHandler-1.0.lua"):
            self.lua.execute("local f = assert(loadstring(...)) f()", (ROOT / rel).read_text(encoding="utf-8"))
        for rel in ("Map/PadView.lua", "API.lua"):
            self.lua.execute("local f = assert(loadstring(...)) f('OpenMap', ns)", (ROOT / rel).read_text(encoding="utf-8"))
        self.lua.execute("""
            OM = OpenMapAPI
            OM.RegisterCallback(told, "OpenMap_Showing", function(_, kind) told[#told + 1] = tostring(kind) end)
        """)

    def ev(self, code):
        return self.lua.eval(code)

    def told(self):
        return list(self.ev("told").values())

    def test_the_controller_view_is_said_as_it_comes_on_screen_and_goes(self):
        self.assertFalse(self.ev("OM.Showing()"))
        self.assertFalse(self.ev("OM.IsStitched()"))
        self.lua.execute("Open()")
        self.assertEqual(self.ev("OM.Showing()"), "pad")
        self.assertFalse(self.ev("OM.IsStitched()"))     # (the canvas isn't stitched: the view is a frame of its own)
        self.lua.execute("WorldMapFrame:Hide()")
        self.assertFalse(self.ev("OM.Showing()"))
        self.lua.execute("WorldMapFrame:Show() Tick()")
        self.assertEqual(self.told(), ["pad", "false", "pad"])

    def test_pad_canvas_and_cursor_use_the_controller_world(self):
        self.assertIsNone(self.ev("OM.GetPadMap()"))
        self.assertIsNone(self.ev("OM.PadCursorPosition()"))
        self.lua.execute("""
            Open()
            canvas, world, u, v, zoom = OM.GetPadMap()
            assert(canvas and canvas ~= WorldMapFrame:GetCanvas())
            assert(world == 947 and u >= 0 and u <= 1 and v >= 0 and v <= 1 and zoom > 0)
            canvas:GetParent().IsMouseOver = function() return true end
            GetCursorPosition = function() return 500, 300 end
            local x, y = OM.PadCursorPosition()
            assert(x == u and y == v)
            WorldMapFrame:Hide()
            assert(OM.GetPadMap() == nil and OM.PadCursorPosition() == nil)
            WorldMapFrame:Show()
            Tick()
            assert(OM.GetPadMap() == canvas)
        """)

    def test_it_isn_t_on_screen_once_the_map_is_hidden_whoever_asks_first(self):
        # (another addon's OnHide, hooked before the view's own: the view's frame isn't hidden yet)
        self.lua.execute("""
            asked = {}
            WorldMapFrame:HookScript("OnHide", function() asked[#asked + 1] = tostring(OM.Showing()) end)
            Open()
            WorldMapFrame:Hide()
        """)
        self.assertEqual(list(self.ev("asked").values()), ["false"])

    def test_the_option_turned_off_leaves_the_view_on_screen_until_the_map_closes(self):
        self.lua.execute("Open() mod.db.padView = false")
        self.assertEqual(self.ev("OM.Showing()"), "pad")
        self.lua.execute("WorldMapFrame:Hide() WorldMapFrame:Show() Tick()")
        self.assertFalse(self.ev("OM.Showing()"))
        self.assertEqual(self.told(), ["pad", "false"])

    def test_explored_land_is_read_again_on_screen_and_at_the_next_showing(self):
        # (WorldMap.lua's Setup, which reads it again for the usual map, doesn't run with the controller view, #810)
        self.lua.execute("""
            read = 0
            function S.RefreshExplored() read = read + 1 end
            Open()
            assert(events.MAP_EXPLORATION_UPDATED, "the controller view listens for exploring")
            events.MAP_EXPLORATION_UPDATED()
            assert(read == 1, "on screen: at once")
            WorldMapFrame:Hide()
            events.ZONE_CHANGED()
            events.ZONE_CHANGED_NEW_AREA()
            assert(read == 1, "away: not while the map is closed")
            WorldMapFrame:Show()
            Tick()
            assert(read == 2, "away: once, as it next shows")
            WorldMapFrame:Hide()
            WorldMapFrame:Show()
            Tick()
            assert(read == 2, "nothing explored since: not again")
        """)

    def explore(self):
        """Map/Explore.lua with it, one zone with one place left to explore, "Show places to explore" on"""
        self.lua.execute("""
            mod.defaults, mod.db.explore = {}, true
            S.viewHooks, S.exploredHooks = {}, {}
            function S.SetView(...) for _, fn in ipairs(S.viewHooks) do fn(...) end return true end
            function S.RefreshExplored() end       -- (no piece of the art changed)
            C_Timer.After = function(_, fn) fn() end
            C_MapExplorationInfo = { GetExploredMapTextures = function() return found end }
            GetAchievementInfo = function(id) return id, "Explore", 10, earned end
            strsplit = function(_, s) return s:match("^(%d+):(%d+):(%d+):(%d+)$") end
            local list = {}
            ns.RegisterEvent = function(_, event, fn)
                list[event] = list[event] or {}
                table.insert(list[event], fn)
                events[event] = function() for _, f in ipairs(list[event]) do f() end end
            end
            local sets = {}
            local PinSet, AddPin = S.PinSet, S.AddPin
            function S.PinSet(key, ...) sets[key] = sets[key] or PinSet(key, ...) return sets[key] end
            function S.AddPin(...)
                local pin = AddPin(...)
                pin.omCount = setmetatable({}, NOOP)
                return pin
            end
            function Left() return sets.exploreCount and #sets.exploreCount.pins end
            ns.MapExplore = { achievements = { [776] = { 1429, 1228 } },
                pieces = { [1228] = { ["100:100:10:10"] = { 776, { 9 }, 0.5, 0.5, "" } } } }
        """)
        self.lua.execute("local f = assert(loadstring(...)) f('OpenMap', ns)",
                         (ROOT / "Map/Explore.lua").read_text(encoding="utf-8"))

    def test_places_to_explore_go_as_they_re_explored_though_no_piece_of_the_art_changes(self):
        # (WorldMap.lua's Setup, which hands Explore.lua the map, doesn't run with the controller view, #810)
        for how, event in (("earned = true", "ACHIEVEMENT_EARNED"),
                           ("found = { { textureWidth = 90, textureHeight = 90, offsetX = 11, offsetY = 10 } }", "ZONE_CHANGED")):
            for closed in (False, True):
                with self.subTest(event=event, closed=closed):
                    self.setUp()
                    self.explore()
                    self.lua.execute("Open()")
                    self.assertEqual(self.ev("Left()"), 1)
                    if closed:
                        self.lua.execute("WorldMapFrame:Hide()")
                    self.lua.execute(how + " events." + event + "()")
                    if closed:
                        self.lua.execute("WorldMapFrame:Show() Tick()")
                    self.assertEqual(self.ev("Left()"), 0)


if __name__ == "__main__":
    unittest.main()
