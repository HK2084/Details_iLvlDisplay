# -*- coding: utf-8 -*-
"""Behaviour test for ClaimShortName / StoreNameIlvl / StoreNameBonus.

Extracts the real ownership block out of core.lua and drives it under stubs.
The case this exists for (CurseForge report, 28.12.2026): a cached player from
another realm with the same short name filled "Aernath" first, then the own
character -- on screen -- claimed it and declared it ambiguous. Result: no tag
on your own Details! bar, surviving reset, /reload and relog, because the cache
entry lives seven days. pairs() order decided whether it happened.

Positive controls at the bottom restore the old behaviour and must fail.
"""
import io, os, re, sys
import lupa
from control_harness import run_controls

os.chdir(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
SRC = io.open("core.lua", encoding="utf-8").read().replace("\r\n", "\n")

m = re.search(r"^local shortNameOwner = \{\}", SRC, re.M)
if not m:
    sys.exit("shortNameOwner nicht gefunden")
rest = SRC[m.start():]
e = re.search(r"\nend\n\nlocal function RebuildNameIlvlMap\(\)", rest)
if not e:
    sys.exit("Ende von StoreNameBonus nicht gefunden")
FN = rest[: e.start() + len("\nend")]
assert "local function ClaimShortName" in FN
assert "local function StoreNameBonus" in FN

HARNESS = u"""
local nameToIlvl, nameToSetBonus = {}, {}
local function isSecretValue(v) return false end
local function StripRealm(n) return (n:gsub("%-.*$", "")) end
local function wipe(t) for k in pairs(t) do t[k] = nil end end

__FN__

local function reset()
    wipe(nameToIlvl); wipe(nameToSetBonus)
    wipe(shortNameOwner); wipe(shortNameOwnerLive); wipe(shortNameAmbiguous)
end
local function snap()
    return {ilvl = nameToIlvl["Aernath"], sb = nameToSetBonus["Aernath"],
            amb = shortNameAmbiguous["Aernath"] == true,
            fullOther = nameToIlvl["Aernath-Other"]}
end

local R = {}

-- 1) the reported case: cache stranger first, then own character on screen
reset()
StoreNameIlvl("Aernath-Other", 300, "G-OTHER", false)
StoreNameBonus("Aernath-Other", "2P", "G-OTHER", false)
StoreNameIlvl("Aernath", 300, "G-OTHER", false)
StoreNameBonus("Aernath", "2P", "G-OTHER", false)
StoreNameIlvl("Aernath", 328, "G-SELF")
StoreNameBonus("Aernath", "4P", "G-SELF")
R.selfAfterCache = snap()

-- 2) takeover must not carry the stranger's set bonus over
reset()
StoreNameIlvl("Aernath", 300, "G-OTHER", false)
StoreNameBonus("Aernath", "2P", "G-OTHER", false)
StoreNameIlvl("Aernath", 328, "G-SELF")
StoreNameBonus("Aernath", nil, "G-SELF")
R.noBonusLeak = snap()

-- 3) reverse order: on-screen player first, cache stranger cannot touch it
reset()
StoreNameIlvl("Aernath", 328, "G-SELF")
StoreNameIlvl("Aernath", 300, "G-OTHER", false)
R.liveFirst = snap()

-- 4) two different players on screen: ambiguous, no number
reset()
StoreNameIlvl("Aernath", 328, "G-SELF")
StoreNameIlvl("Aernath", 300, "G-OTHER")
R.twoLive = snap()

-- 5) cache stranger, takeover, then a second on-screen player: ambiguous
reset()
StoreNameIlvl("Aernath", 300, "G-CACHE", false)
StoreNameIlvl("Aernath", 328, "G-SELF")
StoreNameIlvl("Aernath", 310, "G-OTHER")
R.takeoverThenLive = snap()

-- 6) same player first from cache, then on screen: upgraded to live owner,
--    so a later different on-screen player makes it ambiguous
reset()
StoreNameIlvl("Aernath", 328, "G-SELF", false)
StoreNameIlvl("Aernath", 328, "G-SELF")
StoreNameIlvl("Aernath", 300, "G-OTHER")
R.upgradeThenLive = snap()

-- 7) two cache-only strangers: first keeps it, nothing ambiguous
reset()
StoreNameIlvl("Aernath", 300, "G-A", false)
StoreNameIlvl("Aernath", 310, "G-B", false)
R.twoCache = snap()

-- 8) full Name-Realm key is untouched by a takeover
reset()
StoreNameIlvl("Aernath-Other", 300, "G-OTHER", false)
StoreNameIlvl("Aernath", 328, "G-SELF")
R.fullKeyKept = snap()

return R
"""

chunk = HARNESS.replace("__FN__", FN)
R = lupa.LuaRuntime(unpack_returned_tuples=False).execute(chunk)

def s(name):
    return R[name]

checks = [
    ("eigener Charakter nach Cache-Fremdem: Tag kommt (328)",
     s("selfAfterCache")["ilvl"] == 328 and not s("selfAfterCache")["amb"]),
    ("eigener Set-Bonus nach Uebernahme (4P)", s("selfAfterCache")["sb"] == "4P"),
    ("kein fremder Set-Bonus nach Uebernahme", s("noBonusLeak")["sb"] is None
     and s("noBonusLeak")["ilvl"] == 328),
    ("Spieler auf dem Schirm zuerst: Cache-Fremder aendert nichts",
     s("liveFirst")["ilvl"] == 328 and not s("liveFirst")["amb"]),
    ("zwei Spieler auf dem Schirm: mehrdeutig, keine Zahl",
     s("twoLive")["amb"] and s("twoLive")["ilvl"] is None),
    ("Uebernahme, dann zweiter Spieler auf dem Schirm: mehrdeutig",
     s("takeoverThenLive")["amb"] and s("takeoverThenLive")["ilvl"] is None),
    ("gleicher Spieler erst Cache, dann Schirm, dann anderer: mehrdeutig",
     s("upgradeThenLive")["amb"] and s("upgradeThenLive")["ilvl"] is None),
    ("zwei Cache-Fremde: der erste behaelt, nicht mehrdeutig",
     s("twoCache")["ilvl"] == 300 and not s("twoCache")["amb"]),
    ("voller Name-Realm-Schluessel bleibt nach Uebernahme",
     s("fullKeyKept")["fullOther"] == 300 and s("fullKeyKept")["ilvl"] == 328),
]

print()
bad = 0
for n, ok in checks:
    print("  %s  %s" % ("PASS" if ok else "FAIL", n))
    bad += 0 if ok else 1

print()
TAKEOVER = ("    if not shortNameOwnerLive[short] then\n"
            "        -- The owner is off screen and we are on it: the short form is ours.\n"
            "        -- The caller overwrites the stale value right after this returns.\n"
            "        shortNameOwner[short] = guid\n"
            "        shortNameOwnerLive[short] = true\n"
            "        return true\n"
            "    end\n")
controls = [
    ("Uebernahme entfernt (Zustand vor dem Fix)",
     chunk.replace(TAKEOVER, ""),
     lambda r: r["selfAfterCache"]["ilvl"] == 328),
    ("Live-Upgrade beim gleichen Besitzer entfernt",
     chunk.replace("        if mayInvalidate then shortNameOwnerLive[short] = true end\n", ""),
     lambda r: r["upgradeThenLive"]["amb"]),
    ("Cache-Eintrag darf Live-Besitzer verdraengen",
     chunk.replace("    if not mayInvalidate then\n        -- Someone else owns it",
                   "    if false then\n        -- Someone else owns it"),
     lambda r: r["liveFirst"]["ilvl"] == 328 and not r["liveFirst"]["amb"]),
]
bad += run_controls(chunk, controls)

print("\n%s" % ("ALLE %d PRUEFUNGEN GRUEN" % len(checks) if not bad else "%d FEHLER" % bad))
sys.exit(1 if bad else 0)
