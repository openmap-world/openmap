"""Other addons' textures in place of OpenMap's (API.lua's RegisterTextureResolver, Stitch.lua's S.TexFile), read
from their source: python -P tools/offline-test/resolver.py.

With no resolver every file is drawn as it is and none is asked about. A resolver's file (and filter, if it gives
one) reaches each kind's SetTexture: baked zone tiles, map art tiles (cleaned copies included), minimap tiles and
dungeon and cave floor tiles. Each file is asked about once; an error in a resolver is reported and the file kept.
"""
from pathlib import Path
import re
import unittest

from lupa.lua51 import LuaRuntime

ROOT = Path(__file__).resolve().parents[2] / "OpenMap"
API = (ROOT / "API.lua").read_text(encoding="utf-8")
STITCH = (ROOT / "Map" / "Stitch.lua").read_text(encoding="utf-8")
CLOSE = (ROOT / "Map" / "Close.lua").read_text(encoding="utf-8")
DUNGEONS = (ROOT / "Map" / "Dungeons.lua").read_text(encoding="utf-8")


def chunk(src, pattern):
    m = re.search(pattern, src, re.S)
    assert m, pattern
    return m.group(0)


class ResolverTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        core = chunk(STITCH, r"\ndo\n\tlocal resolvers, resolved = .*?\nlocal function ArtFiles\(mapID\)\n.*?\nend\n")
        core = core.replace("local function ArtFiles", "function ArtFiles")
        register = chunk(API, r"\nfunction API\.RegisterTextureResolver\(owner, fn\)\n.*?\nend\n")
        tile = chunk(CLOSE, r"\nlocal function Tile\(layer, fid, cont\)\n.*?\nend\n").replace("local function Tile", "function Tile")
        self.lua.execute(r"""
            wipe = function(t) for k in pairs(t) do t[k] = nil end return t end
            tremove = table.remove
            errors = {}
            function geterrorhandler() return function(e) errors[#errors + 1] = tostring(e) end end
            S, API = {}, {}
            TEX = "Interface\\AddOns\\OpenMap\\Media\\Textures\\Forever\\"
            art = { [1429] = { 101, 102, 103 } }
            C_Map = { GetMapArtLayerTextures = function(mapID) local out = {} for i, f in ipairs(art[mapID] or {}) do out[i] = f end return out end }
            ns = { MapArtEdits = { [1429] = { 2 } } }
            -- a texture as Close.lua's Tile makes it: what SetTexture was given
            pool, CONT_MAP, MINI_DESAT = {}, {}, 0.3
            function NewTex()
                local t = {}
                function t:SetTexture(file, h, v, filter) self.file, self.filter = file, filter end
                function t:SetDesaturation() end
                return t
            end
            layer = { CreateTexture = function() return NewTex() end }
            asked = 0
        """ + core + register + tile)

    def register(self, body):
        self.lua.execute("API.RegisterTextureResolver('Pack', function(kind, file) asked = asked + 1 " + body + " end)")

    def test_none_draws_as_before(self):
        self.assertEqual(tuple(self.lua.eval("{ S.TexFile('minimap', 204234, 'LINEAR') }").values()), (204234, "LINEAR"))
        files = self.lua.eval("ArtFiles(1429)")
        self.assertEqual(list(files.values()), [101, "Interface\\AddOns\\OpenMap\\Media\\Textures\\Forever\\MapArt\\1429_2", 103])
        t = self.lua.eval("Tile(layer, 204234, 0)")[1]
        self.assertEqual((t.file, t.filter), (204234, "LINEAR"))

    def test_each_kind_reaches_its_texture(self):
        self.register("""
            if kind == 'minimap' and file == 204234 then return 'HD\\\\Mini\\\\204234', 'TRILINEAR' end
            if kind == 'art' and type(file) == 'string' then return 'HD\\\\Art\\\\' .. file:match('[^\\\\]+$') end
            if kind == 'zone' then return 'HD\\\\Zones\\\\' .. file:match('[^\\\\]+$') end
            if kind == 'floor' and file == 611660 then return 'HD\\\\Floor\\\\611660' end
        """)
        t = self.lua.eval("Tile(layer, 204234, 0)")[1]
        self.assertEqual((t.file, t.filter), ("HD\\Mini\\204234", "TRILINEAR"))
        other = self.lua.eval("Tile(layer, 999, 0)")[1]
        self.assertEqual((other.file, other.filter), (999, "LINEAR"))
        self.assertEqual(list(self.lua.eval("ArtFiles(1429)").values()), [101, "HD\\Art\\1429_2", 103])
        self.assertEqual(tuple(self.lua.eval("{ S.TexFile('zone', TEX .. 'MapZones\\\\3_4', 'TRILINEAR') }").values()),
                         ("HD\\Zones\\3_4", "TRILINEAR"))
        self.assertEqual(self.lua.eval("(S.TexFile('floor', 611660, 'TRILINEAR'))"), "HD\\Floor\\611660")

    def test_asked_once_per_file(self):
        self.register("return nil")
        self.lua.execute("for i = 1, 5 do S.TexFile('minimap', 7, 'LINEAR') S.TexFile('floor', 7) end")
        self.assertEqual(self.lua.eval("asked"), 2)
        # (registered again: asked anew)
        self.register("return 'x'")
        self.assertEqual(self.lua.eval("(S.TexFile('minimap', 7, 'LINEAR'))"), "x")

    def test_error_reported_and_file_kept(self):
        self.register("error('boom')")
        self.assertEqual(self.lua.eval("(S.TexFile('minimap', 7, 'LINEAR'))"), 7)
        self.assertEqual(len(self.lua.eval("errors")), 1)

    def test_owners_in_name_order_and_removal(self):
        self.lua.execute("API.RegisterTextureResolver('Zed', function() return 'zed' end)")
        self.lua.execute("API.RegisterTextureResolver('Abe', function() return 'abe' end)")
        self.assertEqual(self.lua.eval("(S.TexFile('art', 1))"), "abe")
        self.lua.execute("API.RegisterTextureResolver('Abe', nil)")
        self.assertEqual(self.lua.eval("(S.TexFile('art', 1))"), "zed")
        self.lua.execute("API.RegisterTextureResolver('Zed', nil)")
        self.assertEqual(self.lua.eval("(S.TexFile('art', 1))"), 1)

    def test_version_6(self):
        m = re.search(r"local API = \{ major = 1, version = (\d+) \}", API)
        self.assertTrue(m and int(m.group(1)) >= 6)

    def test_bad_arguments(self):
        for call in ("API.RegisterTextureResolver(nil, function() end)", "API.RegisterTextureResolver('A', 5)"):
            with self.assertRaises(Exception):
                self.lua.execute(call)

    def test_every_tile_texture_goes_through_it(self):
        # the zone, minimap and floor tiles' SetTexture calls each take S.TexFile's file
        self.assertIn('S.TexFile("zone", own, "TRILINEAR")', STITCH)
        self.assertIn('Add((S.TexFile("zone", Baked.path .. n[2])))', STITCH)
        # (the art: the base layer, ArtFiles, and the explored and revealed overlays, ForEachPiece)
        self.assertEqual(STITCH.count('S.TexFiles("art", '), 3)
        # (a resolver's baked tile the game can't find: OpenMap's own)
        self.assertIn('if ok == false and file ~= own then', STITCH)
        self.assertEqual(CLOSE.count('S.TexFile("minimap", fid, "LINEAR")'), 2)
        self.assertEqual(CLOSE.count('S.TexFile("floor", fid, "TRILINEAR")'), 1)
        self.assertEqual(DUNGEONS.count('S.TexFile("floor", '), 4)
        for src in (CLOSE, DUNGEONS):
            self.assertNotRegex(src, r'SetTexture\((fid|f\.tiles\[k\]|f\.tiles and f\.tiles\[k\])[,)]|SetTexture\(file(\)|, nil, nil, ")')


if __name__ == "__main__":
    unittest.main()
