# -*- coding: utf-8 -*-
"""Behaviour test for the post-fight auto-flip fallback.

The mechanism was proven live 21.08.2026 (manual cvarflip, outcome (a)). This
suite is not about the mechanism - it is about the DISCIPLINE around it, which
is what the maintainer conditioned the feature on:

  * fires only when sealed rows remain after the documented paths
  * one shot per fight, spent before the flip, re-armed at combat start
  * never in combat, never in an active keystone, off-switch respected
  * kills itself for the session when a bounce stops helping (the canary for
    Blizzard changing the undocumented behaviour underneath us)

Drives the REAL TryAutoFlip extracted from blizzdm.lua.
"""
import io, os, re, sys
import lupa
from control_harness import run_controls

os.chdir(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
SRC = io.open("blizzdm.lua", encoding="utf-8").read().replace("\r\n", "\n")
CORE = io.open("core.lua", encoding="utf-8").read().replace("\r\n", "\n")
debug = re.search(r"^            if Details_iLvlDisplay_BlizzDMAutoFlipState then\n.*?^            end$",
                  CORE, re.M | re.S)
if not debug:
    sys.exit("AutoFlip-Diagnose in /dilvl debug nicht gefunden")
DEBUG = debug.group(0)

m = re.search(r"^local autoFlipArmed = true.*?^Details_iLvlDisplay_BlizzDMTryAutoFlip = TryAutoFlip$",
              SRC, re.M | re.S)
if not m:
    sys.exit("AutoFlip-Block nicht gefunden")
BLOCK = m.group(0)
recovery = re.search(r"^local autoFlipDead = false.*?^end$", SRC, re.M | re.S)
manual = re.search(r"^function Details_iLvlDisplay_BlizzDMSecureTest\(mode, arg\).*?^end$",
                   SRC, re.M | re.S)
restriction = re.search(r"^local function IsBounceRestricted\(\).*?^end$", SRC, re.M | re.S)
generation = re.search(r"^local autoFlipGeneration = 0$", SRC, re.M)
event = re.search(r'^RegisterHandler\("ADDON_RESTRICTION_STATE_CHANGED", function.*?^end\)',
                  SRC, re.M | re.S)
if not all((recovery, manual, restriction, generation, event)):
    sys.exit("Recovery, Gate, Generation, Ereignis oder manueller Bounce nicht gefunden")
BLOCK = "\n".join((generation.group(0), restriction.group(0), recovery.group(0),
                    "local secureTestFlipDone = false", manual.group(0), BLOCK,
                    event.group(0)))
for needle, why in [
    ("autoFlipArmed = false", "der Einmal-Riegel"),
    ("autoFlipDead = true", "der Sitzungs-Kill-Switch"),
    ("ChallengeMode", "die Keystone-Sperre"),
    ("db.blizzAutoRefresh == false", "der Nutzer-Schalter"),
]:
    if needle not in BLOCK:
        sys.exit("%s fehlt im AutoFlip-Block" % why)

HARNESS = u"""
local SECRET = setmetatable({}, {})
local function isSecret(v) return v == SECRET end
local function format(...) return string.format(...) end
local function trace() end
local ns = {L = {METER_RESTORE_FAILED = "restore failed"}}
MESSAGES = {}
local function print(s) MESSAGES[#MESSAGES + 1] = s end

COMBAT = false
local function IsGroupInCombat() return COMBAT end

KEYSTONE = false
PVP = false
C_RestrictedActions = {IsAddOnRestrictionActive = function(t)
    return (t == 2 and KEYSTONE) or (t == 3 and PVP) or false
end}
Enum = {AddOnRestrictionType = {Combat = 0, ChallengeMode = 2, PvPMatch = 3}}
Enum.AddOnRestrictionState = {Inactive = 0, Active = 1}
local ON_RESTRICTION
local function RegisterHandler(event, fn) ON_RESTRICTION = fn end
local function StartPostCombatRefresh() end

DB = {enabled = true, blizzDM = true, blizzAutoRefresh = true}
local API = {GetDb = function() return DB end}
Details = nil

local blizzDMState = {disabled = false}
STATE = blizzDMState

SHOWN = true
DamageMeter = {IsShown = function() return SHOWN end}

CVAR = "1"
CVAR_LOG = {}
function GetCVar(name) return CVAR end
function SetCVar(name, v)
    CVAR_LOG[#CVAR_LOG + 1] = v
    if v == "1" and ENABLE_FAILURES > 0 then
        ENABLE_FAILURES = ENABLE_FAILURES - 1
        if IGNORE_ENABLE then return end
        error("enable blocked")
    end
    CVAR = v
    if THROW_ON_SET then error("blocked") end
end
THROW_ON_SET = false
ENABLE_FAILURES = 0
IGNORE_ENABLE = false

-- Zensus: wie viele versiegelte Zeilen. Vom Test gesteuert; sinkt nach einem
-- Flip nur, wenn EFFECTIVE wahr ist -- so wird der Kill-Switch pruefbar.
SEALED = 0
EFFECTIVE = true
local function SecureTestCensus()
    return 25, SEALED, SEALED
end

TIMERS = {}
C_Timer = {After = function(delay, fn) TIMERS[#TIMERS + 1] = fn end}
local function ScheduleRefresh() end

__BLOCK__

local function captureDebug()
    MESSAGES = {}
__DEBUG__
    return table.concat(MESSAGES, "\\n")
end

local R = {}
local function runTimers()
    local t = TIMERS
    TIMERS = {}
    for _, fn in ipairs(t) do
        if EFFECTIVE and CVAR == "1" and #CVAR_LOG >= 2 then SEALED = 0 end
        fn()
    end
end

local function reset(opts)
    opts = opts or {}
    COMBAT = opts.combat or false
    KEYSTONE = opts.keystone or false
    PVP = opts.pvp or false
    SHOWN = opts.shown ~= false
    CVAR = "1"
    CVAR_LOG = {}
    TIMERS = {}
    SEALED = opts.sealed or 5
    EFFECTIVE = opts.effective ~= false
    DB.blizzAutoRefresh = opts.toggle ~= false
    Details_iLvlDisplay_BlizzDMArmAutoFlip()
end

-- 1) Normalfall: versiegelte Zeilen -> genau ein Flip 0->1
reset({})
TryAutoFlip()
runTimers()
R.flips1 = table.concat(CVAR_LOG, ",")
R.armedAfter = Details_iLvlDisplay_BlizzDMAutoFlipState().armed
R.debugActive = captureDebug() == string.format("    autoFlips: %d   autoFlipDead: false",
    Details_iLvlDisplay_BlizzDMAutoFlipState().flips)

-- 2) Zweiter Versuch im selben Kampf: nichts
TryAutoFlip()
R.flips2 = table.concat(CVAR_LOG, ",")

-- 2b) Der Riegel allein, vom Zensus getrennt: Zeilen bleiben versiegelt
-- (Timer nie gelaufen), trotzdem kein zweiter Flip im selben Kampf.
reset({})
TryAutoFlip()
TryAutoFlip()
R.latchProbe = table.concat(CVAR_LOG, ",")
runTimers()

-- 3) Neuer Kampf: wieder scharf
Details_iLvlDisplay_BlizzDMArmAutoFlip()
R.rearmed = Details_iLvlDisplay_BlizzDMAutoFlipState().armed

-- 4) Keine versiegelten Zeilen: kein Flip, Schuss bleibt im Lauf
reset({sealed = 0})
TryAutoFlip()
R.noSealed = #CVAR_LOG
R.stillArmed = Details_iLvlDisplay_BlizzDMAutoFlipState().armed

-- 5) Sperren: Kampf, Keystone, Schalter, verstecktes Meter
reset({combat = true});   TryAutoFlip(); R.gateCombat = #CVAR_LOG
reset({keystone = true}); TryAutoFlip(); R.gateKeystone = #CVAR_LOG
reset({toggle = false});  TryAutoFlip(); R.gateToggle = #CVAR_LOG
reset({shown = false});   TryAutoFlip(); R.gateHidden = #CVAR_LOG

for _, mode in ipairs({"auto", "manual"}) do
    local function gateCase(opts)
        reset(opts)
        secureTestFlipDone = false
        if mode == "manual" then
            Details_iLvlDisplay_BlizzDMSecureTest("cvarflip", "confirm")
        else
            TryAutoFlip()
        end
        return #CVAR_LOG
    end
    R[mode .. "KeystoneGate"] = gateCase({keystone = true}) == 0
    R[mode .. "PvPGate"] = gateCase({pvp = true}) == 0
    Enum.AddOnRestrictionType.ChallengeMode = nil
    R[mode .. "PvPWithoutKeystoneEnum"] = gateCase({pvp = true}) == 0
    Enum.AddOnRestrictionType.ChallengeMode = 2
    Enum.AddOnRestrictionType.PvPMatch = nil
    R[mode .. "KeystoneWithoutPvPEnum"] = gateCase({keystone = true}) == 0
    R[mode .. "MissingPvPEnum"] = gateCase({pvp = true}) == 2
    Enum.AddOnRestrictionType.PvPMatch = 3
    R[mode .. "NoRestriction"] = gateCase({}) == 2
end

-- 5b) Verify-Fenster: der naechste Pull laeuft schon, wenn der 0.5s-Zensus
-- feuert. Zeilen sind dann bauartbedingt wieder versiegelt -- das darf einen
-- funktionierenden Bounce NICHT fuer tot erklaeren.
reset({})
TryAutoFlip()
COMBAT = true
EFFECTIVE = false
runTimers()
R.verifyInCombatDead = Details_iLvlDisplay_BlizzDMAutoFlipState().dead
COMBAT = false

-- 6) Kill-Switch: der Flip senkt die Zahl nicht -> tot fuer die Sitzung
reset({effective = false})
TryAutoFlip()
runTimers()
R.deadAfter = Details_iLvlDisplay_BlizzDMAutoFlipState().dead
R.debugDead = captureDebug() == string.format("    autoFlips: %d   autoFlipDead: true",
    Details_iLvlDisplay_BlizzDMAutoFlipState().flips)
local savedState = Details_iLvlDisplay_BlizzDMAutoFlipState
Details_iLvlDisplay_BlizzDMAutoFlipState = nil
R.debugAbsent = captureDebug() == ""
Details_iLvlDisplay_BlizzDMAutoFlipState = savedState
Details_iLvlDisplay_BlizzDMArmAutoFlip()
reset({effective = true})
TryAutoFlip()
R.deadStays = #CVAR_LOG

-- Jeder Fall startet eine eigene Sitzung. Beide echten Einstiegspunkte muessen
-- genau die einschaltende Haelfte wiederholen, auch bei still ignoriertem Set.
local function recoveryCase(manual, failures, ignored)
    autoFlipDead = false
    autoFlipRestoreWarned = false
    secureTestFlipDone = false
    reset({})
    MESSAGES = {}
    ENABLE_FAILURES = failures
    IGNORE_ENABLE = ignored
    if manual then
        Details_iLvlDisplay_BlizzDMSecureTest("cvarflip", "confirm")
    else
        TryAutoFlip()
    end
    local warnings = 0
    for _, s in ipairs(MESSAGES) do
        if s:find("restore failed", 1, true) then warnings = warnings + 1 end
    end
    return table.concat(CVAR_LOG, ","), CVAR, autoFlipDead, warnings, #TIMERS
end
for _, mode in ipairs({"auto", "manual"}) do
    local log, cv, dead, warnings, timers = recoveryCase(mode == "manual", 1, false)
    R[mode .. "Retry"] = log == "0,1,1" and cv == "1" and not dead and warnings == 0
    log, cv, dead, warnings, timers = recoveryCase(mode == "manual", 2, false)
    R[mode .. "Failed"] = log == "0,1,1" and cv == "0" and dead
        and warnings == 1 and timers == 0
    log, cv, dead, warnings = recoveryCase(mode == "manual", 1, true)
    R[mode .. "Ignored"] = log == "0,1,1" and cv == "1" and not dead and warnings == 0
    log, cv, dead, warnings = recoveryCase(mode == "manual", 2, true)
    R[mode .. "StillOff"] = log == "0,1,1" and cv == "0" and dead and warnings == 1
end
ENABLE_FAILURES = 2
RestoreDamageMeter()
local warnings = 0
for _, s in ipairs(MESSAGES) do
    if s:find("restore failed", 1, true) then warnings = warnings + 1 end
end
R.warningOnce = warnings == 1
ENABLE_FAILURES = 0
CVAR_LOG = {}
CVAR = "1"
Details_iLvlDisplay_BlizzDMArmAutoFlip()
TryAutoFlip()
R.manualFailureStopsAuto = #CVAR_LOG == 0

autoFlipDead = false
reset({})
ON_RESTRICTION(Enum.AddOnRestrictionType.Combat, Enum.AddOnRestrictionState.Inactive)
local oldTimer = TIMERS[1]
Details_iLvlDisplay_BlizzDMArmAutoFlip()
ON_RESTRICTION(Enum.AddOnRestrictionType.Combat, Enum.AddOnRestrictionState.Inactive)
local currentTimer = TIMERS[2]
TIMERS = {}
-- Auch wenn der neue kurze Kampf schon vorbei ist, bleibt der alte Timer tot.
oldTimer()
R.staleTimer = #CVAR_LOG == 0 and Details_iLvlDisplay_BlizzDMAutoFlipState().armed
currentTimer()
R.currentTimer = table.concat(CVAR_LOG, ",") == "0,1"
    and not Details_iLvlDisplay_BlizzDMAutoFlipState().armed

return R
"""

chunk = HARNESS.replace("__BLOCK__", BLOCK).replace("__DEBUG__", DEBUG)
R = lupa.LuaRuntime(unpack_returned_tuples=False).execute(chunk)

checks = [
    ("versiegelte Zeilen nach dem Kampf: genau ein Flip 0 dann 1",
     R["flips1"] == "0,1"),
    ("der Schuss ist danach verbraucht", R["armedAfter"] is False),
    ("kein zweiter Flip im selben Kampf", R["flips2"] == "0,1"),
    ("auch bei weiter versiegelten Zeilen kein zweiter Flip",
     R["latchProbe"] == "0,1"),
    ("Kampfbeginn stellt wieder scharf", R["rearmed"] is True),
    ("ohne versiegelte Zeilen kein Flip", R["noSealed"] == 0),
    ("und der Schuss bleibt fuer spaeter im Lauf", R["stillArmed"] is True),
    ("Kampf-Sperre haelt", R["gateCombat"] == 0),
    ("Keystone-Sperre haelt", R["gateKeystone"] == 0),
    ("Nutzer-Schalter haelt", R["gateToggle"] == 0),
    ("verstecktes Meter: kein Flip", R["gateHidden"] == 0),
    *[(mode + ": " + label, R[mode + key] is True)
      for mode in ("auto", "manual")
      for key, label in (("KeystoneGate", "ChallengeMode sperrt den Bounce"),
                         ("PvPGate", "PvPMatch sperrt den Bounce"),
                         ("PvPWithoutKeystoneEnum", "PvP-Sperre ohne ChallengeMode-Enum"),
                         ("KeystoneWithoutPvPEnum", "Keystone-Sperre ohne PvPMatch-Enum"),
                         ("MissingPvPEnum", "fehlender PvP-Enum bleibt kompatibel"),
                         ("NoRestriction", "ohne Restriktion wird gebounct"))],
    ("Zensus mitten im naechsten Pull toetet das Feature nicht",
     R["verifyInCombatDead"] is False),
    ("wirkungsloser Flip toetet das Feature fuer die Sitzung",
     R["deadAfter"] is True),
    ("und tot bleibt tot, auch nach neuem Kampf", R["deadStays"] == 0),
    *[(mode + ": " + label, R[mode + key] is True)
      for mode in ("auto", "manual")
      for key, label in (("Retry", "Wiedereinschalten wird einmal wiederholt"),
                         ("Failed", "zwei Wuerfe melden Fehler und sperren die Sitzung"),
                         ("Ignored", "stiller Schreibfehler wird durch Ruecklesen erkannt"),
                         ("StillOff", "bleibend ausgeschaltet wird gemeldet und gesperrt"))],
    ("Recovery-Hinweis erscheint nur einmal pro Sitzung", R["warningOnce"] is True),
    ("manueller Recovery-Fehler sperrt auch den automatischen Pfad",
     R["manualFailureStopsAuto"] is True),
    ("alter Zwei-Sekunden-Timer bleibt nach neuem Scharfstellen wirkungslos",
     R["staleTimer"] is True),
    ("Timer der aktuellen Generation fuehrt den Bounce aus",
     R["currentTimer"] is True),
    ("Debug zeigt Flip-Zaehler und offenen Kill-Switch aus AutoFlipState",
     R["debugActive"] is True),
    ("Debug zeigt den geschlossenen Kill-Switch", R["debugDead"] is True),
    ("Debug vertragt ein fehlendes AutoFlip-Modul", R["debugAbsent"] is True),
]

print()
bad = 0
for n, ok in checks:
    print("  %s  %s" % ("PASS" if ok else "FAIL", n))
    bad += 0 if ok else 1

print()
controls = [
    ("AutoFlip-Diagnose entfernt",
     chunk.replace(DEBUG, ""),
     lambda r: r["debugActive"] and r["debugDead"]),
    ("Timer-Generationspruefung entfernt",
     chunk.replace("if generation ~= autoFlipGeneration then return end", ""),
     lambda r: r["staleTimer"]),
    ("Generation beim Scharfstellen nicht erhoeht",
     chunk.replace("    autoFlipGeneration = autoFlipGeneration + 1\n", ""),
     lambda r: r["staleTimer"]),
    ("Recovery-Retry entfernt",
     chunk.replace("for attempt = 1, 2 do", "for attempt = 1, 1 do"),
     lambda r: r["autoRetry"] and r["manualRetry"]),
    ("CVar-Rueckpruefung entfernt",
     chunk.replace('ok and okRead and not isSecret(enabled) and enabled == "1"', 'ok'),
     lambda r: r["autoStillOff"] and r["manualStillOff"]),
    ("einmaligen Recovery-Hinweis entfernt",
     chunk.replace('print("|cFFFF4040Details! iLvl Display:|r " .. ns.L["METER_RESTORE_FAILED"])', ''),
     lambda r: r["warningOnce"]),
    ("Einmal-Riegel entfernt (zweiter Flip im selben Kampf)",
     chunk.replace("    autoFlipArmed = false\n", "", 1),
     lambda r: r["latchProbe"] == "0,1"),
    ("Kill-Switch entfernt (wirkungsloser Flip wiederholt sich)",
     chunk.replace('autoFlipDead = true\n                blizzDMState.autoFlipDead = format', 'blizzDMState.autoFlipDead = format'),
     lambda r: r["deadAfter"] is True),
    ("Keystone-Sperre entfernt",
     chunk.replace('{"ChallengeMode", "PvPMatch"}', '{"PvPMatch"}'),
     lambda r: r["gateKeystone"] == 0),
    ("PvP-Sperre entfernt",
     chunk.replace('{"ChallengeMode", "PvPMatch"}', '{"ChallengeMode"}'),
     lambda r: r["autoPvPGate"] and r["manualPvPGate"]),
    ("Zensus-Bedingung entfernt (Flip auch ohne versiegelte Zeilen)",
     chunk.replace("if sealedRows == 0 then return end", ""),
     lambda r: r["noSealed"] == 0),
    ("Kampf-Sperre im Verify-Fenster entfernt (Pull-Zensus toetet den Bounce)",
     chunk.replace("            if IsGroupInCombat() then return end\n", ""),
     lambda r: r["verifyInCombatDead"] is False),
]
bad += run_controls(chunk, controls)

print("\n%s" % ("ALLE %d PRUEFUNGEN GRUEN" % len(checks) if not bad else "%d FEHLER" % bad))
sys.exit(1 if bad else 0)
