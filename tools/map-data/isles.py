# Builds OpenMap/Data/<client>/Isles.lua and Media/Textures/<client>/MapIsle/: the lands off the stitched
# world with a map of their own (Zephras Isle), and where the game's minimap tiles lie on it, for the
# minimap's detail over the map as it zooms in (Map/Battlegrounds.lua, as a battleground's).
#   - where the uiMap lies: its UiMapAssignment's world box (Region) and part of the map (UiMin/UiMax);
#     the uiMap is the one OpenMap opens for the land (Stitch.lua's AWAY_MAP);
#   - the tiles: the ones the land's own WDT lists (MAIN, MAID), read from the install (tools/casc), less
#     the wholly black ones (nothing but the void round the land);
#   - where the minimap shows (MapIsle/<game map ID>.tga): the tiles are black round the land, so the
#     black joined to their outer edge is masked out. Black inside the land (deep water, shadow) stays.
#     The mask covers the tiles that have land and one more all round, so its own edge is always clear.
# Tile (x, y) covers world Y from (32 - x) * 533.33 down and world X from (32 - y) * 533.33 down.
#
# usage: python -P tools/map-data/isles.py <cache dir> <World of Warcraft folder> [build]
#   (the tables are fetched from wago.tools into the cache; build: theirs, the client's by default)
import csv, io, os, struct, sys, time, urllib.request
import numpy as np
from PIL import Image
from scipy import ndimage

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(HERE, "..", "casc"))
import clients   # the client the tools build for (OPENMAP_CLIENT)
from casc import Casc

if len(sys.argv) < 3:
    sys.exit("usage: python -P tools/map-data/isles.py <cache dir> <World of Warcraft folder> [build]")
cache, wow = sys.argv[1], sys.argv[2]
BUILD = sys.argv[3] if len(sys.argv) > 3 else clients.BUILD
OUT = os.path.join(clients.DATA, "Isles.lua")
MASKS = os.path.join(clients.TEX, "MapIsle")
os.makedirs(cache, exist_ok=True)
UA = {"User-Agent": "openmap-tools/1"}
TILE = 1600 / 3
ISLES = {2991: 2521}            # game map: its uiMap (Stitch.lua's AWAY_MAP): Zephras Isle
PX = 256                        # pixels a tile the land is traced at
BLACK = 6                       # a tile with no channel over this (of 255) is empty
VOID = 20                       # ... and the void, with the land's shadow on it, is as dark as this
SPECK = 60                      # bits of land smaller than this many of those pixels are left out
SOFT = 5                        # the mask's edge fades in over this many of them, inside the land
MASK_PX = 1024


def table(name):
    path = os.path.join(cache, "%s-%s.csv" % (name, BUILD))
    # (a missing table still answers 200, with an empty or tiny body)
    if not os.path.exists(path) or os.path.getsize(path) < 100:
        url = "https://wago.tools/db2/%s/csv?build=%s" % (name, BUILD)
        print("  fetching", url, flush=True)
        open(path, "wb").write(urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120).read())
        time.sleep(0.3)
    if os.path.getsize(path) < 100: sys.exit("empty answer for %s %s" % (name, BUILD))
    return list(csv.DictReader(open(path, encoding="utf-8")))


def chunks(data):
    out, i = {}, 0
    while i + 8 <= len(data):
        tag, size = data[i:i + 4][::-1].decode("latin1"), struct.unpack("<I", data[i + 4:i + 8])[0]
        out[tag] = data[i + 8:i + 8 + size]
        i += 8 + size
    return out


def read_tiles(casc, wdt):
    """{ (x, y): (file ID, its picture) } of the tiles with anything on them"""
    c, out = chunks(casc.read(wdt)), {}
    for n in range(64 * 64):
        y, x = divmod(n, 64)                                    # (both chunks run row by row: y, then x)
        if not struct.unpack_from("<I", c["MAIN"], n * 8)[0] & 1: continue
        fid = struct.unpack_from("<8I", c["MAID"], n * 32)[7]
        if not fid: continue
        im = Image.open(io.BytesIO(casc.read(fid))).convert("RGB").resize((PX, PX), Image.BOX)
        if np.asarray(im).max() > BLACK: out[(x, y)] = (fid, im)
    return out


def land_mask(tiles, x0, y0, x1, y1):
    """where the land is on tiles x0..x1, y0..y1 (the last left out), 0..1, soft at its edge"""
    whole = Image.new("RGB", ((x1 - x0) * PX, (y1 - y0) * PX))
    for (x, y), (_, im) in tiles.items():
        whole.paste(im, ((x - x0) * PX, (y - y0) * PX))
    dark = np.asarray(whole).max(axis=2) <= VOID
    parts, _ = ndimage.label(dark)
    land = parts != parts[0, 0]                                 # (the corner's: the void, all of a piece round the land)
    bits, n = ndimage.label(land)
    size = ndimage.sum(land, bits, np.arange(n + 1))
    land &= size[bits] >= SPECK
    return np.clip(ndimage.distance_transform_edt(land) / SOFT, 0, 1)


def main():
    casc = Casc(wow, clients.PRODUCT)
    maps = {int(r["ID"]): r for r in table("Map")}
    rows = table("UiMapAssignment")
    os.makedirs(MASKS, exist_ok=True)
    out = []
    for mid, ui in ISLES.items():
        m = maps[mid]
        tiles = read_tiles(casc, int(m["WdtFileDataID"]))
        x0, x1 = min(x for x, _ in tiles) - 1, max(x for x, _ in tiles) + 2
        y0, y1 = min(y for _, y in tiles) - 1, max(y for _, y in tiles) + 2
        a = Image.fromarray((land_mask(tiles, x0, y0, x1, y1) * 255).astype(np.uint8)).resize((MASK_PX, MASK_PX), Image.BOX)
        white = Image.new("L", a.size, 255)
        Image.merge("RGBA", (white, white, white, a)).save(os.path.join(MASKS, "%d.tga" % mid))
        for r in (r for r in rows if int(r["MapID"]) == mid and int(r["UiMapID"]) == ui):
            bx0, by0, bx1, by1 = (float(r["Region_%d" % i]) for i in (0, 1, 3, 4))
            u0, v0, u1, v1 = (float(r[k]) for k in ("UiMin_0", "UiMin_1", "UiMax_0", "UiMax_1"))
            u = lambda x: u0 + (u1 - u0) * (by1 - (32 - x) * TILE) / (by1 - by0)
            v = lambda y: v0 + (v1 - v0) * (bx1 - (32 - y) * TILE) / (bx1 - bx0)
            out.append((ui, mid, m["MapName_lang"], (bx0, by0, bx1, by1), (u0, v0, u1, v1), tiles,
                        (u(x0), v(y0), u(x1), v(y1))))
            print("%d %s: uiMap %d, %d tiles" % (mid, m["MapName_lang"], ui, len(tiles)))

    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        f.write("-- Lands off the stitched world with a map of their own (Blizzard's), and the game's minimap tiles on it,\n")
        f.write("-- for the minimap's detail as the map zooms in (Map/Battlegrounds.lua). As Battlegrounds.lua's entries:\n")
        f.write("--   [uiMapID] = { game map ID, name (the tables', English), { minX, minY, maxX, maxY: the world box\n")
        f.write("--     the map shows, yards }, { u0, v0, u1, v1: the part of the map it covers },\n")
        f.write("--     { [x * 64 + y] = minimap tile file ID (x runs east, y south; 533.33 yards each) },\n")
        f.write("--     { u0, v0, u1, v1: where on the map its mask lies }, the mask (MapIsle/<it>: the land, not the void round it) }\n")
        f.write("-- Generated by tools/map-data/isles.py from build %s's tables and the install's files;\n" % BUILD)
        f.write("-- regenerate rather than edit.\n\nlocal _, ns = ...\n\nns.MapIsles = {\n")
        for ui, mid, name, box, part, tiles, where in out:
            f.write('\t[%d] = { %d, "%s", { %s }, { %s }, {\n' % (ui, mid, name,
                    ", ".join("%.2f" % v for v in box), ", ".join("%g" % v for v in part)))
            items = sorted((x * 64 + y, fid) for (x, y), (fid, _) in tiles.items())
            for i in range(0, len(items), 8):
                f.write("\t\t" + " ".join("[%d] = %d," % kv for kv in items[i:i + 8]) + "\n")
            f.write("\t}, { %s }, %d },\n" % (", ".join("%.5f" % v for v in where), mid))
        f.write("}\n")


main()
