"""The map's art fading in on the window's opening (Stitch.lua's S.Gate, from the art root's OnShow): once an
opening, the first time the art shows in it, not each time OpenMap's map is shown again within it (back from a
dungeon's map, the game's own map or the controller view: faded in again, it read as a flicker); again after the
window has closed: python -P tools/offline-test/gate.py."""
from pathlib import Path
import re
import unittest

from lupa.lua51 import LuaRuntime


STITCH = Path(__file__).resolve().parents[2] / "OpenMap" / "Map" / "Stitch.lua"


class GateTests(unittest.TestCase):
    def setUp(self):
        src = STITCH.read_text(encoding="utf-8")
        # (the art root's OnShow and the window's OnHide, as S.Build sets them: lifted alone, the file needs the
        # whole map to load)
        m = re.search(r'\n(\troot:SetScript\("OnShow".*?\n\t\t_G\.WorldMapFrame:HookScript\("OnHide".*?\n\tend\n)', src, re.S)
        self.assertIsNotNone(m, "the art root's OnShow in Stitch.lua")
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute("""
            gates = 0
            S = { gate = {} }
            function S.Gate() gates = gates + 1 end
            local function Frame()
                local f = { scripts = {}, hooks = {} }
                function f:SetScript(what, fn) self.scripts[what] = fn end
                function f:HookScript(what, fn) self.hooks[what] = fn end
                return f
            end
            root = Frame()
            _G.WorldMapFrame = Frame()
            function Show() root.scripts.OnShow(root) end
            function CloseWindow() _G.WorldMapFrame.hooks.OnHide(_G.WorldMapFrame) end
        """)
        self.lua.execute("function Build()\n" + m.group(1) + "end\nBuild()")

    def gates(self):
        return self.lua.eval("gates")

    def test_once_an_opening(self):
        self.lua.execute("Show()")
        self.assertEqual(self.gates(), 1)
        # (OpenMap's map shown again in the same opening: back from a dungeon's map, the game's own, the controller view)
        self.lua.execute("Show() Show()")
        self.assertEqual(self.gates(), 1)

    def test_again_on_the_next_opening(self):
        self.lua.execute("Show() CloseWindow() Show()")
        self.assertEqual(self.gates(), 2)

    def test_the_window_hook_made_once(self):
        # (a rebuild of the art runs the same code again: the window's hook isn't added twice)
        self.lua.execute("local first = _G.WorldMapFrame.hooks.OnHide  Build()  hookSame = _G.WorldMapFrame.hooks.OnHide == first")
        self.assertTrue(self.lua.eval("hookSame"))


class GateLoadedAndFadeTests(unittest.TestCase):
    """S.FadeIn skips the fade for textures already loaded, S.Gate opens at once when every shown
    tile is loaded (and waits on IsObjectLoaded otherwise), and S.Culled tracks cullBox.done."""

    def setUp(self):
        src = STITCH.read_text(encoding="utf-8")
        fade_m = re.search(r"\n(S\.softIn = \{.*?function S\.FadeIn\(tex, target\).*?\nend\n)", src, re.S)
        gate_m = re.search(r"\n(S\.gate = \{.*?function S\.Gate\(\).*?\nend\n)", src, re.S)
        cull_m = re.search(r"\n(function S\.Culled\(\).*?\n)", src)
        recull_m = re.search(r"\n(function S\.Recull\(\)\n.*?\nend\n)", src, re.S)
        assert fade_m and gate_m and cull_m and recull_m
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute("""
            now = 10
            function GetTime() return now end
            function wipe(t) for k in pairs(t) do t[k] = nil end return t end
            function Frame()
                return { shown = false, alpha = 1, regions = {},
                    Show = function(self) self.shown = true end,
                    Hide = function(self) self.shown = false end,
                    IsShown = function(self) return self.shown end,
                    SetAlpha = function(self, a) self.alpha = a end,
                    GetAlpha = function(self) return self.alpha end,
                    SetScript = function(self, ev, fn) self[ev] = fn end,
                    GetRegions = function(self) return unpack(self.regions) end,
                    GetNumRegions = function(self) return #self.regions end }
            end
            function Tex(loaded, kind)
                return { loaded = loaded, kind = kind or "Texture", shown = true, alpha = 1,
                    IsShown = function(self) return self.shown end,
                    IsObjectType = function(self, k) return self.kind == k end,
                    IsObjectLoaded = function(self) return self.loaded end,
                    SetAlpha = function(self, a) self.alpha = a end }
            end
            function CreateFrame() return Frame() end
            LOAD_PER_FRAME = { steps = 8 }
            LOAD_FADE = 0.3
            NONE = {}
            S = { closeLayers = { minimap = Frame() } }
            ns = { GetModule = function() return {} end }
            root, pinRoot = Frame(), Frame()
            loadQueue, loadAt = {}, 1
            fading, fadingN = {}, 0
            Baked = { frame = Frame(), tiles = {} }
            cities, zoneTex, inView, culled = {}, {}, {}, {}
            detailLive = false
            cullBox = { done = true }
        """)
        self.lua.execute(fade_m.group(1))
        self.lua.execute(gate_m.group(1))
        self.lua.execute(cull_m.group(1))
        self.lua.execute(recull_m.group(1))

    def test_fade_in_skips_already_loaded_texture(self):
        self.lua.execute("t1 = Tex(true) S.FadeIn(t1, 0.5)")
        self.assertAlmostEqual(self.lua.eval("t1.alpha"), 0.5)
        self.assertTrue(self.lua.eval("S.softIn.list[t1] == nil"))
        self.lua.execute("t2 = Tex(false) S.FadeIn(t2, 0.5)")
        self.assertEqual(self.lua.eval("t2.alpha"), 0)
        self.assertTrue(self.lua.eval("S.softIn.list[t2] ~= nil and S.softIn.frame.shown"))

    def test_gate_opens_immediately_when_already_loaded(self):
        self.lua.execute("""
            Baked.frame:Show()
            Baked.tiles = { { shown = true, tex = Tex(true) } }
            S.Gate()
        """)
        self.assertEqual(self.lua.eval("root.alpha"), 1)
        self.assertFalse(self.lua.eval("S.gate.frame.shown"))

    def test_gate_waits_for_unloaded_city_mask_then_fades_in(self):
        self.lua.execute("""
            local cf = Frame()
            cf:Show()
            mask = Tex(false, "MaskTexture")
            cf.regions = { mask }
            cities = { { cf, 40, mapID = 1453, alpha = 1 } }
            zoneTex[1453] = { { Tex(true) } }
            zoneTex[1453][1].shown = true
            S.Gate()
        """)
        self.assertAlmostEqual(self.lua.eval("root.alpha"), 0.005)
        self.assertTrue(self.lua.eval("S.gate.frame.shown"))
        # still unloaded: stays gated
        self.lua.execute("now = 10.1 S.gate.frame.OnUpdate(S.gate.frame)")
        self.assertAlmostEqual(self.lua.eval("root.alpha"), 0.005)
        # mask finishes loading -> settles -> fades in to 1
        self.lua.execute("mask.loaded = true now = 10.12 S.gate.frame.OnUpdate(S.gate.frame)")
        self.lua.execute("now = 10.15 S.gate.frame.OnUpdate(S.gate.frame)")
        self.lua.execute("now = 10.30 S.gate.frame.OnUpdate(S.gate.frame)")
        self.assertEqual(self.lua.eval("root.alpha"), 1)
        self.assertFalse(self.lua.eval("S.gate.frame.shown"))

    def test_culled_is_false_after_recull(self):
        self.assertTrue(self.lua.eval("S.Culled()"))
        self.lua.execute("S.Recull()")
        self.assertFalse(self.lua.eval("S.Culled()"))


if __name__ == "__main__":
    unittest.main()
