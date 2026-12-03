"""A zone's own edge as a mask on another addon's texture (API.lua's OpenMapAPI.ApplyZoneMask, #405)
in Lua 5.1: python -P tools/offline-test/zonemask.py.

Against a stubbed stitch: which file the mask is, what it covers, and that it's made once and shared.
"""
from pathlib import Path
import unittest

from lupa.lua51 import LuaRuntime


ROOT = Path(__file__).resolve().parents[2] / "OpenMap"

STUB = r"""
made = {}
EventUtil = { ContinueOnAddOnLoaded = function() end }
GetTime = function() return 0 end
geterrorhandler = function() return function(err) error(err) end end
C_Timer = { After = function() end }

S = { WORLD = 947 }
-- (Elwynn Forest, measured; Westfall, with no edge of its own; 9999 isn't on the world)
function S.Rect(id) if id == 1429 or id == 1436 then return 0.4, 0.5, 0.6, 0.7 end end
function S.ArtSize(id) if id == 1429 or id == 1436 then return 1002, 668 end end
function S.ZoneEdgeFile(id) return id == 1429 and "Tex\\MapEdge\\1429" or "Tex\\MapFeatherThin" end

-- frames, masks and textures: what was asked of them
local function Mask(parent)
	local m = { parent = parent }
	function m:SetTexture(file, h, v) self.file, self.wrapH, self.wrapV = file, h, v end
	function m:SetAllPoints(region) self.over = region end
	made[#made + 1] = m
	return m
end
function Frame(name)
	local f = { name = name }
	function f:CreateMaskTexture() return Mask(self) end
	return f
end
function Texture(parent)
	local t = { parent = parent, masks = {} }
	function t:GetParent() return self.parent end
	function t:AddMaskTexture(m) self.masks[#self.masks + 1] = m end
	function t:RemoveMaskTexture(m)
		for i, x in ipairs(self.masks) do if x == m then table.remove(self.masks, i) return end end
	end
	return t
end

mod = {}
function mod.IsStitched() return true end
ns = { MapStitch = S, L = setmetatable({}, { __index = function(_, k) return k end }) }
function ns:GetModule() return mod end
ns.Safe = { IsSecret = function() return false end }
"""


class ZoneMaskTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute(STUB)
        for rel in ("Libs/LibStub/LibStub.lua", "Libs/CallbackHandler-1.0/CallbackHandler-1.0.lua"):
            self.lua.execute("local f = assert(loadstring(...)) f()", (ROOT / rel).read_text(encoding="utf-8"))
        src = (ROOT / "API.lua").read_text(encoding="utf-8")
        self.lua.execute("local f = assert(loadstring(...)) f('OpenMap', ns)", src)
        self.lua.execute("OM = OpenMapAPI")

    def ev(self, code):
        return self.lua.eval(code)

    def test_version(self):
        self.assertGreaterEqual(self.ev("OM.version"), 7)

    def test_the_zones_own_edge_over_the_region(self):
        self.lua.execute("""
            frame, over = Frame("highlight"), Frame("zone")
            tex = Texture(frame)
            mask = OM.ApplyZoneMask(tex, 1429, over)
        """)
        self.assertTrue(self.ev("mask ~= nil"))
        self.assertEqual(self.ev("mask.file"), "Tex\\MapEdge\\1429")
        self.assertEqual(self.ev("mask.wrapH"), "CLAMPTOBLACKADDITIVE")
        self.assertEqual(self.ev("mask.wrapV"), "CLAMPTOBLACKADDITIVE")
        # (made on the texture's own frame, laid over the region given)
        self.assertTrue(self.ev("mask.parent == frame and mask.over == over"))
        self.assertTrue(self.ev("#tex.masks == 1 and tex.masks[1] == mask"))

    def test_region_defaults_to_the_parent(self):
        self.lua.execute("frame = Frame('canvas') tex = Texture(frame) mask = OM.ApplyZoneMask(tex, 1429)")
        self.assertTrue(self.ev("mask.over == frame"))

    def test_a_zone_without_an_edge_gets_the_thin_feather(self):
        self.lua.execute("frame = Frame('f') mask = OM.ApplyZoneMask(Texture(frame), 1436)")
        self.assertEqual(self.ev("mask.file"), "Tex\\MapFeatherThin")

    def test_one_mask_shared_by_a_highlights_textures(self):
        self.lua.execute("""
            frame = Frame("highlight")
            a, b = Texture(frame), Texture(frame)
            ma, mb = OM.ApplyZoneMask(a, 1429), OM.ApplyZoneMask(b, 1429)
            again = OM.ApplyZoneMask(a, 1429)
        """)
        self.assertTrue(self.ev("ma == mb and again == ma"))
        self.assertEqual(self.ev("#made"), 1)
        self.assertEqual(self.ev("#a.masks"), 1)   # (not added twice)

    def test_another_zone_takes_its_place(self):
        self.lua.execute("""
            frame = Frame("highlight")
            tex = Texture(frame)
            elwynn = OM.ApplyZoneMask(tex, 1429)
            westfall = OM.ApplyZoneMask(tex, 1436)
        """)
        self.assertTrue(self.ev("elwynn ~= westfall"))
        self.assertTrue(self.ev("#tex.masks == 1 and tex.masks[1] == westfall"))

    def test_nothing_for_what_isnt_a_zone_of_the_world(self):
        self.lua.execute("frame = Frame('f') tex = Texture(frame)")
        self.assertIsNone(self.ev("OM.ApplyZoneMask(tex, 9999)"))
        self.assertIsNone(self.ev("OM.ApplyZoneMask(tex, 'Elwynn')"))
        self.assertIsNone(self.ev("OM.ApplyZoneMask(nil, 1429)"))
        self.assertIsNone(self.ev("OM.ApplyZoneMask({}, 1429)"))
        self.assertEqual(self.ev("#made"), 0)
        self.assertEqual(self.ev("#tex.masks"), 0)


if __name__ == "__main__":
    unittest.main()
