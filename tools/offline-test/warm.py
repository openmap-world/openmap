"""Keep-warm in Lua 5.1: the files an opening round a zone reads first (Stitch.lua's S.WarmFiles:
the zone's own masks and art, city masks/minimap, nearby baked tiles half a zone past each side
nearest first, and neighbouring zones, without repeats, at the most `most`; a cave's map is its
zone's), S.WarmWorldFiles (pinned world/city/baked art on non-cullBackdrop clients), WarmCollect
(shown textures, fading textures at alpha 0, and anchored active MaskTextures), and the persistent
LRU cache & background feeder in Extras.lua: python -P tools/offline-test/warm.py."""
from pathlib import Path
import re
import unittest

from lupa.lua51 import LuaRuntime


ADDON = Path(__file__).resolve().parents[2] / "OpenMap"
STITCH = ADDON / "Map" / "Stitch.lua"
EXTRAS = ADDON / "Map" / "Extras.lua"


def chunk(path, pattern, name):
    """a function's source alone (the files need the whole map to load)"""
    m = re.search(pattern, path.read_text(encoding="utf-8"), re.S)
    assert m, name + " in " + path.name
    return m.group(0)


class WarmFilesTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        # a world of 10 x 10 baked tiles (each 0.1 of the world a side) and one zone in the middle
        self.lua.execute("""
            NONE = {}
            S = { built = true }
            rects = { [1] = { 0.4, 0.6, 0.4, 0.6 } }
            function S.Rect(mapID) local r = rects[mapID] if r then return r[1], r[2], r[3], r[4] end end
            Baked = { frame = {}, use = true, path = "Tiles\\\\", tiles = {} }
            for i = 0, 9 do
                for j = 0, 9 do
                    Baked.tiles[#Baked.tiles + 1] = { name = i .. "_" .. j,
                        u0 = i / 10, v0 = j / 10, u1 = (i + 1) / 10, v1 = (j + 1) / 10 }
                end
            end
            function Tex(file, lazy)
                return { omFile = lazy and file or nil, GetTexture = function() return (not lazy) and file or nil end }
            end
            -- map 5: a cave in zone 1; map 6: a map of its own (no parent)
            local parents = { [5] = 1 }
            C_Map = { GetMapInfo = function(id) return { parentMapID = parents[id] or 0 } end }
            zoneTex = { [1] = { { Tex("Zone\\\\a", true) }, { Tex("Zone\\\\b", false) }, { Tex("Zone\\\\a", false) } } }
        """)
        self.lua.execute(chunk(STITCH, r"\nfunction S\.WarmFiles\(mapID, most\)\n.*?\nend\n", "S.WarmFiles"))

    def files(self, mapID=1, most=400):
        t = self.lua.eval("S.WarmFiles")(mapID, most)
        return [t[i] for i in range(1, len(t) + 1)]

    def test_the_zone_then_baked_tiles_half_a_zone_round_it_nearest_first(self):
        files = self.files()
        self.assertEqual(files[:2], ["Zone\\a", "Zone\\b"])   # (lazy or set, once each)
        # the zone is 0.4..0.6: half a zone past each side is 0.3..0.7, tiles 3..6 each way
        want = {"Tiles\\%d_%d" % (i, j) for i in range(3, 7) for j in range(3, 7)}
        self.assertEqual(set(files[2:]), want)
        self.assertEqual(len(files), 2 + len(want))
        # the four round the zone's centre first, the corners of the box last
        self.assertEqual(set(files[2:6]), {"Tiles\\4_4", "Tiles\\4_5", "Tiles\\5_4", "Tiles\\5_5"})
        self.assertEqual(set(files[-4:]), {"Tiles\\3_3", "Tiles\\3_6", "Tiles\\6_3", "Tiles\\6_6"})

    def test_a_cave_warms_its_zone(self):
        self.assertEqual(self.files(mapID=5), self.files(mapID=1))

    def test_the_zone_first_when_the_box_is_bigger_than_most(self):
        self.assertEqual(self.files(most=3)[:2], ["Zone\\a", "Zone\\b"])

    def test_at_the_most(self):
        self.assertEqual(len(self.files(most=5)), 5)

    def test_missing_tiles_left_out(self):
        self.lua.execute("for _, t in ipairs(Baked.tiles) do if t.name == '4_4' then t.missing = true end end")
        self.assertNotIn("Tiles\\4_4", self.files())

    def test_baked_tiles_not_drawn_none_of_them(self):
        self.lua.execute("Baked.use = false")
        self.assertEqual(self.files(), ["Zone\\a", "Zone\\b"])

    def test_a_tile_a_language_shares_with_english_from_its_folder(self):
        self.lua.execute("for _, t in ipairs(Baked.tiles) do if t.name == '4_4' then t.dir = 'English/' end end")
        files = self.files()
        self.assertIn("English/4_4", files)
        self.assertNotIn("Tiles\\4_4", files)
        self.assertIn("Tiles\\4_5", files)

    def test_nothing_before_the_build_or_without_a_rectangle(self):
        self.assertEqual(self.files(mapID=2), [])
        self.assertEqual(self.files(mapID=6), [])
        self.assertEqual(self.files(mapID=None), [])
        self.lua.execute("S.built = false")
        self.assertEqual(self.files(), [])

    def test_includes_live_masks_city_masks_minimap_and_nearest_neighbours(self):
        self.lua.execute("""
            Baked.use = false
            Live = { masks = {
                [1] = { { Tex("Mask\\\\1", false) } },
                [2] = { { Tex("Mask\\\\2", false) } },
            } }
            local maskReg = {
                IsObjectType = function(_, k) return k == "MaskTexture" end,
                GetTexture = function() return "CityMask\\\\1" end,
            }
            cities = { { { GetRegions = function() return maskReg end }, mapID = 1 } }
            function S.CityMinimapFiles(id, add) if id == 1 then add("CityMini\\\\1") end end
            function S.MinimapFilesIn(u0, v0, u1, v1, add) add("ZoneMini\\\\1") end
            rects[2] = { 0.55, 0.65, 0.45, 0.55 }  -- close neighbour
            rects[3] = { 0.25, 0.35, 0.25, 0.35 }  -- farther overlapping neighbour
            rects[4] = { 0.85, 0.95, 0.85, 0.95 }  -- outside box
            zoneTex[2] = { { Tex("Zone\\\\n2", false) } }
            zoneTex[3] = { { Tex("Zone\\\\n3", false) } }
            zoneTex[4] = { { Tex("Zone\\\\n4", false) } }
        """)
        files = self.files()
        self.assertEqual(
            files,
            ["Mask\\1", "CityMask\\1", "CityMini\\1", "Zone\\a", "Zone\\b",
             "ZoneMini\\1", "Mask\\2", "Zone\\n2", "Zone\\n3"],
        )


class WarmWorldFilesTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute("""
            NONE = {}
            ns = { ClientMaps = { cullBackdrop = false } }
            S = { built = true, chartOff = {} }
            function Tex(file, lazy)
                return { omFile = lazy and file or nil, GetTexture = function() return (not lazy) and file or nil end }
            end
            function Mask(file, anchored)
                return {
                    IsObjectType = function(_, k) return k == "MaskTexture" end,
                    GetPoint = function() return anchored and "TOPLEFT" or nil end,
                    GetTexture = function() return file end,
                }
            end
            function Frame(regions)
                return {
                    GetNumRegions = function() return #regions end,
                    GetRegions = function() return unpack(regions) end,
                }
            end
            backdrop = { Tex("Back\\\\1", false) }
            backdropSea = { Tex("Sea\\\\1", false) }
            worldCoast = { Tex("Coast\\\\1", false) }
            landFill = { Tex("Land\\\\1", false) }
            S.chartOff = { Tex("Chart\\\\1", false) }
            root = Frame({ Mask("RootMask\\\\active", true), Mask("RootMask\\\\idle", false) })
            contRoot = Frame({ Mask("ContMask\\\\1", true) })
            cities = { { Frame({ Mask("CityMask\\\\1453", true) }), mapID = 1453, bannerTexs = { Tex("Banner\\\\1", false) } } }
            zoneTex = { [1453] = { { Tex("City\\\\1", true) } } }
            function S.CityMinimapFiles(id, add) if id == 1453 then add("CityMini\\\\1453") end end
            Baked = { frame = {}, use = true, path = "Tiles\\\\", tiles = {
                { name = "0_0" }, { name = "0_1", missing = true }, { name = "1_0", dir = "deDE\\\\" }
            } }
        """)
        self.lua.execute(chunk(STITCH, r"\nfunction S\.WarmWorldFiles\(most\)\n.*?\nend\n", "S.WarmWorldFiles"))

    def files(self, most=900):
        t = self.lua.eval("S.WarmWorldFiles")(most)
        return [t[i] for i in range(1, len(t) + 1)]

    def test_forever_pins_world_cities_and_baked_tiles(self):
        self.assertEqual(
            self.files(),
            ["Sea\\1", "Coast\\1", "Land\\1", "Chart\\1", "RootMask\\active", "ContMask\\1",
             "Back\\1", "CityMask\\1453", "Banner\\1", "City\\1", "CityMini\\1453",
             "Tiles\\0_0", "deDE\\1_0"],
        )

    def test_retail_cull_backdrop_skips_bulk_world_and_baked_tiles(self):
        self.lua.execute("ns.ClientMaps.cullBackdrop = true")
        self.assertEqual(
            self.files(),
            ["Sea\\1", "Coast\\1", "Land\\1", "Chart\\1", "RootMask\\active", "ContMask\\1"],
        )

    def test_skips_baked_tiles_when_too_many_and_respects_cap(self):
        self.lua.execute("""
            Baked.tiles = {}
            for i = 1, 401 do Baked.tiles[i] = { name = "t" .. i } end
        """)
        files = self.files()
        self.assertNotIn("Tiles\\t1", files)
        self.assertEqual(len(self.files(most=4)), 4)


class BakedBuildTests(unittest.TestCase):
    """Baked.Build: a language's tiles from its own set, but those it shares with English (ns.MapZoneArt.shared)
    from the English one (paths with / here: the game's are \\)"""
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute("""
            NONE, TEX, W, H = {}, "Tex/", 1002, 668
            ns = { MapZoneArt = { px = 16, size = 512, step = 510, tiles = { 1 * 256 + 2, 3 * 256 + 4 } } }
            root, coreRoot = {}, { GetFrameLevel = function() return 3 end }
            function CreateFrame() return { SetAllPoints = function() end, SetFrameLevel = function() end,
                Hide = function() end } end
            S = { NewFrame = function() return CreateFrame() end }   -- (Stitch's frames come through S.NewFrame)
            Baked = { tiles = {}, path = "Tex/MapZones/deDE/", shared = { 3 * 256 + 4 } }
        """)
        source = chunk(STITCH, r"\nfunction Baked\.Build\(\)\n.*?\nend\n", "Baked.Build")
        self.lua.execute(source.replace('"MapZones\\\\"', '"MapZones/"'))
        self.lua.execute("Baked.Build()")

    def dirs(self):
        t = self.lua.eval("Baked.tiles")
        return {t[i].name: t[i].dir for i in range(1, len(t) + 1)}

    def test_own_and_shared(self):
        self.assertEqual(self.dirs(), {"1_2": "Tex/MapZones/deDE/", "3_4": "Tex/MapZones/"})

    def test_english_all_its_own(self):
        self.lua.execute("Baked.tiles, Baked.path, Baked.shared = {}, 'Tex/MapZones/', nil Baked.Build()")
        self.assertEqual(set(self.dirs().values()), {"Tex/MapZones/"})


class WarmCacheAndFeedTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute("""
            writes, shows, visible, combat, zone = 0, 0, false, false, 1
            function wipe(t) for k in pairs(t) do t[k] = nil end return t end
            function InCombatLockdown() return combat end
            function geterrorhandler() return error end
            map = { IsShown = function() return visible end }
            C_Map = { GetBestMapForUnit = function() return zone end }
            C_Timer = { After = function(_, cb) pendingTimer = cb end }
            ns = {
                Print = function() end,
                Safe = { Value = function(v) return v end },
                MapStitch = {
                    IsBuilt = function() return true end,
                    Root = function() return rootFrame end,
                    WarmFiles = function(id) return { "zone" .. id .. "_a", "zone" .. id .. "_b" } end,
                    WarmWorldFiles = function() return { "world_1", "world_2" } end,
                },
            }
            mod = { db = { keepWarm = true }, TimeAfter = function(_, fn) return fn() end }
            function CreateFrame()
                local f = { shown = false }
                function f:Show() self.shown = true end
                function f:Hide() self.shown = false end
                function f:IsShown() return self.shown end
                function f:SetFrameStrata() end
                function f:SetSize(w, h) self.w, self.h = w, h end
                function f:SetPoint() end
                function f:SetScript(_, fn) self.update = fn end
                function f:CreateTexture()
                    local t = { shown = false }
                    function t:SetAllPoints() end
                    function t:SetAlpha(a) self.alpha = a end
                    function t:SetBlendMode(m) self.blend = m end
                    function t:SetVertexColor(r, g, b) self.r, self.g, self.b = r, g, b end
                    function t:SetTexture(file) writes = writes + 1 self.file = file end
                    function t:GetTexture() return self.file end
                    function t:Show() shows = shows + 1 self.shown = true end
                    function t:Hide() self.shown = false end
                    function t:IsShown() return self.shown end
                    return t
                end
                return f
            end
            rootFrame = {
                IsShown = function() return true end,
                GetAlpha = function() return 1 end,
                GetNumRegions = function() return #collected end,
                GetRegions = function() return unpack(collected) end,
                GetNumChildren = function() return 0 end,
                GetChildren = function() return end,
            }
            function MakeTex(file)
                return {
                    IsObjectType = function(_, k) return k == "Texture" end,
                    IsShown = function() return true end,
                    GetAlpha = function() return 1 end,
                    GetTexture = function() return file end,
                }
            end
            collected = {}
        """)
        source = chunk(
            EXTRAS,
            r"\nlocal WARM_MOST = .*?\nfunction mod:ToggleWarm\(\)\n.*?\nend\n",
            "warm cache block",
        )
        # Expose locals for inspection in unit tests
        for name in (
            "WARM_MOST",
            "warmFrame, warmTex, warmN",
            "Warm",
            "Around",
        ):
            source = source.replace("local " + name, name, 1)
        for fn in ("WarmSlot", "WarmTouch", "WarmCollect", "WarmHold", "WarmQueue", "WarmLetGo"):
            source = source.replace("local function " + fn, "function " + fn, 1)
        self.lua.execute(source)
        self.lua.execute("""
            function Tick()
                writes = 0
                if Around.feed.shown then Around.feed.update(Around.feed) end
                return writes
            end
        """)

    def test_warm_slot_uses_nonzero_additive_8x8_frame(self):
        self.lua.execute("WarmTouch('A', false)")
        self.assertEqual(self.lua.eval("warmFrame.w, warmFrame.h"), (8, 8))
        self.assertEqual(self.lua.eval("warmTex[1].blend"), "ADD")
        self.assertGreater(self.lua.eval("warmTex[1].r"), 0)

    def test_unchanged_or_reordered_view_does_not_reassign_textures(self):
        self.lua.execute("collected = { MakeTex('A'), MakeTex('B'), MakeTex('C') } WarmHold()")
        self.assertEqual(self.lua.eval("writes, warmN"), (3, 3))
        self.lua.execute("writes, shows = 0, 0")
        self.lua.execute("collected = { MakeTex('C'), MakeTex('A'), MakeTex('B') } WarmHold()")
        self.assertEqual(self.lua.eval("writes, shows, warmN"), (0, 0, 3))

    def test_hidden_slot_reshown_without_reassigning_texture(self):
        self.lua.execute("WarmTouch('A', false) writes, shows = 0, 0 warmTex[1]:Hide() WarmTouch('A', false)")
        self.assertEqual(self.lua.eval("writes, shows"), (0, 1))
        self.assertTrue(self.lua.eval("warmTex[1].shown"))

    def test_lru_evicts_oldest_unpinned_slot_and_protects_pinned(self):
        self.lua.execute("""
            WARM_MOST = 3
            WarmTouch('P', true)   -- slot 1, pinned, seq 1
            WarmTouch('A', false)  -- slot 2, seq 2
            WarmTouch('B', false)  -- slot 3, seq 3
            WarmTouch('A', false)  -- refresh A -> seq 4 (B is now LRU)
            WarmTouch('C', false)  -- evicts B (slot 3), keeps pinned P and refreshed A
        """)
        self.assertEqual(self.lua.eval("warmN"), 3)
        self.assertIsNotNone(self.lua.eval("Warm.byFile['P']"))
        self.assertIsNotNone(self.lua.eval("Warm.byFile['A']"))
        self.assertIsNone(self.lua.eval("Warm.byFile['B']"))
        self.assertEqual(self.lua.eval("Warm.byFile['C']"), 3)
        self.assertEqual(self.lua.eval("warmTex[3].file"), "C")

    def test_all_pinned_full_cache_does_not_evict_or_error(self):
        self.lua.execute("""
            WARM_MOST = 2
            WarmTouch('P1', true)
            WarmTouch('P2', true)
            writes = 0
            WarmTouch('X', false)
        """)
        self.assertEqual(self.lua.eval("writes, warmN"), (0, 2))
        self.assertIsNone(self.lua.eval("Warm.byFile['X']"))

    def test_opening_map_pauses_feed_without_clearing_cache(self):
        self.lua.execute("mod.WarmAround() Tick() visible = true WarmLetGo()")
        self.assertFalse(self.lua.eval("Around.feed.shown"))
        self.assertEqual(self.lua.eval("warmN"), 4)
        self.assertIsNotNone(self.lua.eval("Warm.byFile['world_1']"))

    def test_feed_respects_step_limit_pauses_in_combat_and_resumes(self):
        self.lua.execute("""
            local files = {}
            for i = 1, 25 do files[i] = 'f' .. i end
            WarmQueue(files, false)
        """)
        self.assertEqual(self.lua.eval("Tick()"), 10)
        self.assertEqual(self.lua.eval("warmN"), 10)
        self.lua.execute("combat = true")
        self.assertEqual(self.lua.eval("Tick()"), 0)
        self.assertFalse(self.lua.eval("Around.feed.shown"))
        self.lua.execute("combat = false Around.feed:Show()")
        self.assertEqual(self.lua.eval("Tick()"), 10)
        self.assertEqual(self.lua.eval("Tick()"), 5)
        self.assertEqual(self.lua.eval("warmN"), 25)
        self.assertFalse(self.lua.eval("Around.feed.shown"))
        self.assertEqual(self.lua.eval("#Warm.queue"), 0)

    def test_queue_dedups_and_promotes_pending_item_to_pinned(self):
        self.lua.execute("WarmQueue({ 'A', 'B' }, false) WarmQueue({ 'B' }, true)")
        self.assertEqual(self.lua.eval("#Warm.queue"), 2)
        self.lua.execute("Tick()")
        self.assertFalse(self.lua.eval("Warm.pinned[Warm.byFile['A']] == true"))
        self.assertTrue(self.lua.eval("Warm.pinned[Warm.byFile['B']] == true"))

    def test_toggle_warm_off_clears_cache_and_queue_and_on_rewarms(self):
        self.lua.execute("mod.WarmAround() Tick()")
        self.assertEqual(self.lua.eval("warmN"), 4)
        self.lua.execute("mod:ToggleWarm()")
        self.assertFalse(self.lua.eval("mod.db.keepWarm"))
        self.assertEqual(self.lua.eval("warmN, #Warm.queue"), (0, 0))
        self.assertFalse(self.lua.eval("Around.feed.shown or warmFrame.shown or Warm.worldDone"))
        self.assertIsNone(self.lua.eval("Warm.byFile['world_1']"))
        self.lua.execute("zone = 2 mod:ToggleWarm()")
        self.assertTrue(self.lua.eval("mod.db.keepWarm and Around.feed.shown"))
        self.lua.execute("Tick()")
        self.assertIsNotNone(self.lua.eval("Warm.byFile['zone2_a']"))
        self.assertIsNotNone(self.lua.eval("Warm.byFile['world_1']"))


class WarmCollectTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute("""
            WARM_MOST = 1200
            function Region(file, shown, alpha, step, kind, anchored)
                kind = kind or "Texture"
                return { file = file, shown = shown, alpha = alpha, omStep = step,
                    IsObjectType = function(_, k) return k == kind end,
                    IsShown = function(self) return self.shown end,
                    GetAlpha = function(self) return self.alpha end,
                    GetPoint = function() return anchored and "TOPLEFT" or nil end,
                    GetTexture = function(self) return self.file end }
            end
            function Frame(regions, children, shown, alpha)
                return { IsShown = function() return shown ~= false end, GetAlpha = function() return alpha or 1 end,
                    GetRegions = function() return unpack(regions) end,
                    GetNumRegions = function() return #regions end,
                    GetChildren = function() return unpack(children or {}) end,
                    GetNumChildren = function() return #(children or {}) end }
            end
            function Many(n)
                local list = {}
                for i = 1, n do list[i] = Region(nil, false, 0) end
                list[1] = Region("anchors' frame", true, 1)
                return list
            end
            root = Frame({
                Region("shown", true, 1),
                Region("fading", true, 0, 0.25),
                Region("faded out", true, 0),
                Region("hidden", false, 1),
                Region("shown", true, 1),
                Region("active mask", true, 1, nil, "MaskTexture", true),
                Region("unanchored mask", true, 1, nil, "MaskTexture", false),
                Region("hidden mask", false, 1, nil, "MaskTexture", true),
            }, {
                Frame({ Region("in a muted layer", true, 1) }, nil, true, 0),
                Frame({ Region("child", true, 1) }),
            })
        """)
        source = chunk(EXTRAS, r"\nlocal WARM_REGIONS.*?\nlocal function WarmCollect\(f, files, seen\)\n.*?\nend\n", "WarmCollect")
        self.lua.execute(source.replace("local function WarmCollect", "function WarmCollect", 1))

    def test_a_frame_with_thousands_of_regions_skipped_not_a_stack_overflow(self):
        # (the places to explore's anchors, thousands on the art's frame: { f:GetRegions() } overflowed the
        # stack as the map closed, #414)
        files = self.lua.eval("""(function()
            local f = {}
            WarmCollect(Frame(Many(20000), { Frame({ Region("child", true, 1) }) }), f, {})
            return f end)()""")
        self.assertEqual([files[i] for i in range(1, len(files) + 1)], ["child"])

    def test_shown_fading_and_active_masks_held_once(self):
        files = self.lua.eval("(function() local f = {} WarmCollect(root, f, {}) return f end)()")
        self.assertEqual([files[i] for i in range(1, len(files) + 1)], ["shown", "fading", "active mask", "child"])


if __name__ == "__main__":
    unittest.main()
