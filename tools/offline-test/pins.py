"""Map pin codes, including reimports and backward compatibility (#522).

Run with python -P tools/offline-test/pins.py.
"""
from pathlib import Path
import unittest

from lupa.lua51 import LuaRuntime


ROOT = Path(__file__).resolve().parents[2]
ADDON = ROOT / "OpenMap"


class PinCodeTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute((ROOT / "tools/offline-test/stub.lua").read_text(encoding="utf-8"))
        ns = self.lua.table(Client="Forever")
        self.lua.execute((ADDON / "Core.lua").read_text(encoding="utf-8"), "OpenMap", ns)
        self.lua.execute("""
            local ns = ...
            mod = ns:NewModule("worldmap")
            ns.MapStitch = { Rect = function(id) if id == 1429 then return 0, 1, 0, 1 end end }
            function time() return 1700000000 end
        """, ns)
        self.lua.execute((ADDON / "Map/Pins.lua").read_text(encoding="utf-8") + """
            _G.addPin, _G.codeOf, _G.fromCode, _G.addAll = Add, CodeOf, FromCode, AddAll
        """, "OpenMap", ns)
        self.lua.execute("""
            OpenMap:InitDB()
            function Use(db) mod.db.pins = db or { list = {}, nextId = 1 } end
            function Export() return codeOf(mod.db.pins.list) end
            function Import(code) return addAll(assert(fromCode(code))) end
        """)

    def test_updated_list_skips_known_ids_and_keeps_local_edits(self):
        self.lua.execute("""
            local sender = mod.db.pins
            local known = addPin(1429, .4, .5, "Guild inn")
            local first = Export()
            Use()
            local recipient = mod.db.pins
            assert(Import(first) == 1)
            local copy = recipient.list[1]
            copy.note, copy.color = "My note", 4
            Use(sender)
            known.note = "Revised guild note"
            addPin(1429, .4, .5, "Meeting spot")
            local updated = Export()
            Use(recipient)
            assert(Import(updated) == 1 and Import(updated) == 0)
            assert(#recipient.list == 2 and recipient.list[1] == copy)
            assert(copy.note == "My note" and copy.color == 4)
            assert(recipient.list[2].note == "Meeting spot")
            assert(fromCode(Export())[1].sharedId == known.sharedId, "re-export lost the original ID")
        """)

    def test_two_saves_at_the_same_location_keep_their_own_pins(self):
        self.lua.execute("""
            local one = addPin(1429, .4, .5, "First")
            local first = Export()
            Use()
            local two = addPin(1429, .4, .5, "Second")
            local second = Export()
            assert(one.id == two.id and one.sharedId ~= two.sharedId)
            Use()
            assert(Import(first) == 1 and Import(second) == 1)
            assert(Import(first) == 0 and Import(second) == 0)
        """)

    def test_equal_pins_from_different_codes_still_deduplicate(self):
        self.lua.execute("""
            local one = addPin(1429, .4, .5, "Inn")
            local first = Export()
            Use()
            local two = addPin(1429, .4, .5, "Inn")
            local second = Export()
            assert(one.sharedId ~= two.sharedId)
            Use()
            assert(Import(first) == 1 and Import(second) == 0)
        """)

    def test_legacy_copy_can_pick_up_the_stable_id(self):
        self.lua.execute("""
            local sender = mod.db.pins
            local pin = addPin(1429, .1, .2, "Inn")
            local first = Export()
            Use()
            local recipient = mod.db.pins
            -- Older copies only see the first token.
            local legacy = first:match("^(%S+)")
            assert(Import(legacy) == 1 and Import(legacy) == 0)
            local copy = recipient.list[1]
            assert(not copy.sharedId and Import(first) == 0)
            assert(copy.sharedId == pin.sharedId)
            Use(sender)
            pin.note = "Different note"
            local updated = Export()
            Use(recipient)
            assert(Import(updated) == 0 and #recipient.list == 1 and copy.note == "Inn")
        """)

    def test_multiple_notes_with_spaces_and_punctuation_round_trip(self):
        self.lua.execute("""
            local note = "Grüße, 50%; meet here"
            addPin(1429, .4, .5, note)
            addPin(1429, .5, .6, "Second pin")
            local code = Export()
            local legacy = code:match("^(%S+)")
            assert(legacy:find("%%20") and legacy:find("%%25"))
            Use()
            assert(Import(legacy) == 2)
            assert(mod.db.pins.list[1].note == note and mod.db.pins.list[2].note == "Second pin")
            assert(Import(code) == 0)
        """)

    def test_ids_keep_their_positions_when_a_record_is_invalid(self):
        self.lua.execute("""
            local parts = "OMPINS1:1429,0.2,0.3,1,A;1,0.2,0.3,1,B;1429,0.4,0.5,1,C"
            local pins = fromCode(parts .. " OMPINIDS1:abcd-1,abcd-2,abcd-3")
            assert(#pins == 2 and pins[1].sharedId == "abcd-1" and pins[2].sharedId == "abcd-3")
            pins = fromCode(parts .. " OMPINIDS1:abcd-1,abcd-3")
            assert(#pins == 2 and not pins[1].sharedId and not pins[2].sharedId)
        """)

    def test_shares_without_ids_keep_the_existing_duplicate_rule(self):
        self.lua.execute("""
            local pin = addPin(1429, .4, .5, "Same note")
            Export()
            local incoming = { { map = 1429, x = .4, y = .5, note = "Same note", color = 4 } }
            assert(addAll(incoming, "Guildmate") == 0 and mod.db.pins.list[1] == pin)
            incoming[1].note = "Separate note"
            assert(addAll(incoming, "Guildmate") == 1 and mod.db.pins.list[2].from == "Guildmate")
        """)


if __name__ == "__main__":
    unittest.main()
