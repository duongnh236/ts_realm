-- TS Realm "AUTO Intelligent" for the TS Legend H5 client.
-- Needs tsr_skilldb.lua (TSR_SKILLDB) loaded first.
-- Runs inside the client Lua (window.h5lua). Hooks FightField.HandleAutoDig,
-- the same place the game's own Machine Box auto-fight runs, and picks one
-- action per controllable unit (main character + up to 4 pets).
--
-- Two modes:
--   mode = "auto"   : smart priorities (revive > heal > cleanse > dispel >
--                     shield/buff > control > AoE clear / single finisher)
--   mode = "manual" : each unit uses the skills the user picked
--                     (single / aoe / cc / heal / buff), with optional
--                     emergency heal + cleanse on top.
-- Compatible with Lua 5.1 - 5.4 (no goto, no //, no bit ops).

TSR_AI = TSR_AI or {}
local AI = TSR_AI

AI.config = AI.config or {
  enabled = true,
  mode = "auto",            -- "auto" | "manual"
  heal_hp = 0.45,           -- heal an ally under 45% HP
  heal_main_hp = 0.55,      -- main character is healed earlier
  group_heal_n = 2,         -- use group heal when >= 2 allies are under group_heal_hp
  group_heal_hp = 0.65,
  revive = true,
  cleanse = true,
  dispel = true,            -- remove enemy reflect / barrier before hitting into it
  buffs = true,
  control = true,
  aoe_min = 3,              -- use AoE when it hits >= 3 enemies
  finish_max_enemies = 2,   -- <= 2 enemies left: single-target finisher
  skip_untargetable = true, -- don't aim at frozen / blown-away enemies
  cc_max_fail = 3,          -- stop trying CC on a unit after 3 misses in a row
  sp_reserve = 0,           -- keep this much SP (0 = spend freely)
  element_bonus = 1.3,      -- weight for hitting the element we counter
  manual = {},              -- [key] = {single=,aoe=,cc=,heal=,buff=,aoe_min=}; key = "main" or npcId
  log = nil,                -- function(msg) for the app log
}

local SEAL, VARY, FAINT, SPEC, STRONG = 1, 2, 3, 4, 5
-- hard CC statuses (Seal 1..100): 1 ice, 2 whirlwind, 3 tree, 5 stun, 6 sleep, 7 shake
local HARD = {[1]=true,[2]=true,[3]=true,[5]=true,[6]=true,[7]=true}
local UNTARGETABLE = {[1]=true,[2]=true}         -- frozen / blown away
local SOFT_BAD = {[173]=true,[174]=true,[185]=true} -- chaos, traitor, taunt (can't control the unit)
local DOT_BAD = {[171]=true,[179]=true,[180]=true,[183]=true}
local REFLECT = {[103]=true,[110]=true,[112]=true,[118]=true}
local BARRIER = {[101]=true,[117]=true}
-- element counter: Địa(1) > Thủy(2) > Hỏa(3) > Phong(4) > Địa(1); Quang(7) <-> Ám(8)
local BEATS = {[1]=2,[2]=3,[3]=4,[4]=1,[7]=8,[8]=7}

local state = { turn = 0, ccFail = {}, lastCc = {}, buffTurn = {} }
AI.state = state

local function log(msg) if AI.config.log then pcall(AI.config.log, msg) end end
local function db(id) return TSR_SKILLDB and TSR_SKILLDB[id] end

---------------------------------------------------------------- snapshot
local function attr(u, a)
  local rc = u.roleController
  if rc == nil then return 0 end
  if rc.GetAttribute then
    local ok, v = pcall(rc.GetAttribute, rc, a)
    if ok and v then return v end
  end
  return (rc.attributes and rc.attributes[a]) or 0
end

local function snapshot()
  local F = FightField
  local me = F.fightHum[F.GetPlayerIdx()]
  local mySide = me and me.party_Kind or 0
  local units = {}
  for i = 0, MaxFightHum do
    local h = F.fightHum[i]
    if h ~= nil then
      local hp = attr(h, EAttribute.Hp)
      local mx = attr(h, EAttribute.MaxHp)
      if mx <= 0 then mx = math.max(hp, 1) end
      local u = {
        idx = i, h = h, colm = h.colm, row = h.row,
        ally = (h.party_Kind == mySide),
        hp = hp, maxhp = mx, pct = hp / mx, alive = hp > 0,
        sp = attr(h, EAttribute.Sp), el = attr(h, EAttribute.Element),
        lv = attr(h, EAttribute.Lv), kind = h.kind, npcId = h.npcId,
        seal = h:GetStatusKind(SEAL) or 0, vary = h:GetStatusKind(VARY) or 0,
        faint = h:GetStatusKind(FAINT) or 0, strong = h:GetStatusKind(STRONG) or 0,
        isMain = (h.kind == EHuman.Player and h.id == Role.playerId),
      }
      if not u.ally then u.threat = AI.threat(u) end
      units[#units + 1] = u
    end
  end
  return units
end

-- How dangerous an enemy is: level, rarity, big HP, and what its skills can do.
function AI.threat(u)
  local t = 1 + (u.lv or 0) / 50
  local nd = npcDatas and npcDatas[u.npcId]
  if nd then
    if nd.rare and nd.rare >= 4 then t = t + 1 end
    local list = {}
    for k = 1, (Role.maxNpcSkill or 3) do list[#list + 1] = nd.skills and nd.skills[k] end
    list[#list + 1] = nd.specialSkill
    for _, sid in ipairs(list) do
      local s = db(sid)
      if s then
        if s.heal or s.revive then t = t + 2.0 end   -- kill healers first
        if s.hcc or s.scc then t = t + 1.5 end       -- then controllers
        if s.atk and s.n >= 3 then t = t + 1.0 end   -- then AoE dealers
        if s.cleanse or s.shield then t = t + 0.5 end
      end
    end
  end
  if u.kind and EHuman.WorldBoss and u.kind >= EHuman.WorldBoss and u.kind <= (EHuman.WorldBoss4 or EHuman.WorldBoss) then
    t = t + 3
  end
  return t
end

---------------------------------------------------------------- skills of an actor
local function originRole(h)
  if h.kind == EHuman.Player or h.kind == EHuman.Players or h.kind == EHuman.Divide then
    return Role.player
  elseif h.kind == EHuman.FollowNpc then
    return Role.GetFollowNpc(Role.playerId, h.npcId)
  end
end

local function actorSkills(h)
  local role = originRole(h)
  local out = {}
  if role == nil then return out end
  local cands = {}
  if role == Role.player then
    for id, _ in pairs(role.data.skills or {}) do cands[#cands + 1] = id end
  else
    local nd = npcDatas[h.npcId]
    if nd then
      for k = 1, (Role.maxNpcSkill or 3) do cands[#cands + 1] = nd.skills[k] end
      cands[#cands + 1] = nd.specialSkill
      cands[#cands + 1] = nd.upgradeSkill
    end
    -- exclusive weapon (vũ khí chuyên dụng) skill of this pet
    local ok, item = pcall(function() return Item.GetBagItem(EThings.Equip, EItemFitType.Equip_Hand, role.index) end)
    if ok and item and ExclusiveWeapon then
      local ok2, ws = pcall(ExclusiveWeapon.GetSkill, item.Id, item.enhanceLv)
      if ok2 and ws then cands[#cands + 1] = ws end
    end
  end
  local seen = {}
  for _, id in ipairs(cands) do
    if id and id > 0 and not seen[id] then
      seen[id] = true
      local ok, lv = pcall(role.GetSkillLv, role, id)
      if ok and lv and lv > 0 and db(id) then out[#out + 1] = id end
    end
  end
  return out, role
end

---------------------------------------------------------------- area geometry
-- grid: colm 0..3 (left team 0-1, right team 2-3), row 0..4
local function cellsFor(area, c, r)
  local oc = (c % 2 == 0) and c + 1 or c - 1   -- the other column of the same team
  local t = {}
  local function add(cc, rr) if rr >= 0 and rr <= 4 then t[#t + 1] = {cc, rr} end end
  if area == 2 then add(c, r); add(oc, r)
  elseif area == 3 then add(c, r - 1); add(c, r); add(c, r + 1)
  elseif area == 4 then add(c, r - 2); add(c, r); add(c, r + 2)
  elseif area == 5 then add(c, r - 1); add(c, r); add(c, r + 1); add(oc, r)
  elseif area == 6 then add(c, r - 1); add(c, r); add(c, r + 1); add(oc, r - 1); add(oc, r); add(oc, r + 1)
  elseif area == 7 then for k = 0, 4 do add(c, k) end
  elseif area >= 8 then for k = 0, 4 do add(c, k); add(oc, k) end
  else add(c, r) end
  return t
end

local function at(units, c, r)
  for _, u in ipairs(units) do if u.colm == c and u.row == r then return u end end
end

local function targetable(u)
  if not u.alive then return false end
  if AI.config.skip_untargetable and UNTARGETABLE[u.seal] then return false end
  return true
end

-- expected value of hitting `tgt` with skill s (by an attacker of element el)
local function hitValue(s, attackerEl, units, tgt)
  local v, kills, hits = 0, 0, 0
  for _, cell in ipairs(cellsFor(s.a or 1, tgt.colm, tgt.row)) do
    local u = at(units, cell[1], cell[2])
    if u and not u.ally and targetable(u) then
      local w = u.threat or 1
      local el = (s.el and s.el > 0 and s.el ~= 5) and s.el or attackerEl
      if BEATS[el] == u.el then w = w * AI.config.element_bonus end
      if BEATS[u.el] == el then w = w / AI.config.element_bonus end
      if REFLECT[u.vary] and s.phys then w = w * 0.2 end
      if BARRIER[u.vary] and not s.phys then w = w * 0.2 end
      if u.pct < 0.3 then kills = kills + 1; w = w * 1.5 end
      v = v + w; hits = hits + 1
    end
  end
  return v, hits, kills
end

---------------------------------------------------------------- decisions
local function canPay(actorU, id)
  local s = db(id)
  return s and actorU.sp - (AI.config.sp_reserve or 0) >= (s.sp or 0)
end

local function pick(list, pred)
  local best, bestScore
  for _, id in ipairs(list) do
    local s = db(id)
    if s then
      local score = pred(s, id)
      if score and (bestScore == nil or score > bestScore) then best, bestScore = id, score end
    end
  end
  return best
end

local function allies(units) local t = {} for _, u in ipairs(units) do if u.ally then t[#t+1] = u end end return t end
local function enemies(units) local t = {} for _, u in ipairs(units) do if not u.ally and u.alive then t[#t+1] = u end end return t end

local function decideHeal(me, sks, units)
  local low, lowest = 0, nil
  for _, u in ipairs(allies(units)) do
    if u.alive then
      if u.pct < AI.config.group_heal_hp then low = low + 1 end
      local th = u.isMain and AI.config.heal_main_hp or AI.config.heal_hp
      if u.pct < th and (lowest == nil or u.pct < lowest.pct) then lowest = u end
    end
  end
  if low >= AI.config.group_heal_n then
    local g = pick(sks, function(s, id) return s.heal and s.n >= 3 and canPay(me, id) and s.n end)
    if g then return g, lowest or me end
  end
  if lowest then
    local one = pick(sks, function(s, id) return s.heal and canPay(me, id) and (10 - s.sp / 20) end)
    if one then return one, lowest end
  end
end

local function decideRevive(me, sks, units)
  if not AI.config.revive then return end
  local dead
  for _, u in ipairs(allies(units)) do
    if not u.alive and (dead == nil or u.isMain) then dead = u end
  end
  if dead then
    local r = pick(sks, function(s, id) return s.revive and canPay(me, id) and 1 end)
    if r then return r, dead end
  end
end

local function cures(s, status)
  if s.clall then return true end
  if s.cl then for _, x in ipairs(s.cl) do if x == status then return true end end end
  return false
end

local function decideCleanse(me, sks, units)
  if not AI.config.cleanse then return end
  local worst, worstScore
  for _, u in ipairs(allies(units)) do
    if u.alive and u.idx ~= me.idx then
      local bad = (HARD[u.seal] and u.seal ~= 2 and u.seal) or (SOFT_BAD[u.faint] and u.faint) or nil
      if bad then
        local sc = (u.isMain and 3 or 1) + (bad == 173 and 1 or 0)
        if worstScore == nil or sc > worstScore then worst, worstScore = u, sc; worst.bad = bad end
      end
    end
  end
  if worst then
    local c = pick(sks, function(s, id) return s.cleanse and cures(s, worst.bad) and canPay(me, id) and (s.cl and 2 or 1) end)
    if c then return c, worst end
  end
end

local function decideDispel(me, sks, units)
  if not AI.config.dispel then return end
  for _, u in ipairs(enemies(units)) do
    if REFLECT[u.vary] or BARRIER[u.vary] then
      local d = pick(sks, function(s, id) return s.dispel and canPay(me, id) and 1 end)
      if d then return d, u end
    end
  end
end

local function decideBuff(me, sks, units)
  if not AI.config.buffs then return end
  local es = enemies(units)
  local totalThreat = 0
  for _, u in ipairs(es) do totalThreat = totalThreat + (u.threat or 1) end
  -- only worth it for real fights: a boss, or lots of enemies
  if totalThreat < 6 then return end
  local key = me.idx
  if state.buffTurn[key] and state.turn - state.buffTurn[key] < 3 then return end
  local shield = pick(sks, function(s, id)
    return s.shield and canPay(me, id) and (s.n >= 3 and 3 or 1) end)
  if shield then
    local s = db(shield)
    local tgt = me
    if s.n < 3 then  -- single shield: on the lowest-HP / main ally without one
      for _, u in ipairs(allies(units)) do
        if u.alive and u.vary == 0 and (u.isMain or u.pct < tgt.pct) then tgt = u end
      end
    end
    if tgt.vary == 0 or s.n >= 3 then state.buffTurn[key] = state.turn; return shield, tgt end
  end
  local buff = pick(sks, function(s, id) return s.buff and not s.shield and canPay(me, id) and s.n end)
  if buff and me.strong == 0 then state.buffTurn[key] = state.turn; return buff, me end
end

local function decideControl(me, sks, units)
  if not AI.config.control then return end
  local es = enemies(units)
  if #es <= 1 and (es[1] == nil or (es[1].threat or 0) < 4) then return end
  local best, bestTgt, bestVal
  for _, id in ipairs(sks) do
    local s = db(id)
    if s and (s.hcc or s.scc) and canPay(me, id) then
      for _, u in ipairs(es) do
        local fails = state.ccFail[u.idx] or 0
        if targetable(u) and u.seal == 0 and u.faint == 0 and fails < AI.config.cc_max_fail and u.pct > 0.25 then
          local val = 0
          for _, cell in ipairs(cellsFor(s.a or 1, u.colm, u.row)) do
            local v = at(units, cell[1], cell[2])
            if v and not v.ally and v.alive and v.seal == 0 then val = val + (v.threat or 1) end
          end
          if s.chance then val = val * 0.5 end
          if s.scc then val = val * 0.8 end
          if bestVal == nil or val > bestVal then best, bestTgt, bestVal = id, u, val end
        end
      end
    end
  end
  -- control only when it pays: a strong enemy, or several at once
  if best and bestVal >= 3 then
    state.lastCc[bestTgt.idx] = state.turn
    return best, bestTgt
  end
end

local function decideDamage(me, sks, units, prefer)
  local es = enemies(units)
  local alive = 0
  for _, u in ipairs(es) do if targetable(u) then alive = alive + 1 end end
  if alive == 0 then return nil end
  local best, bestTgt, bestVal
  for _, id in ipairs(sks) do
    local s = db(id)
    if s and s.atk and canPay(me, id) and not (s.hcc and not s.chance and s.n == 1) then
      for _, u in ipairs(es) do
        if targetable(u) then
          local v, hits, kills = hitValue(s, me.el, units, u)
          local isAoe = (s.n or 1) >= 3
          -- stronger skills cost more SP: use SP cost as the power estimate
          v = v * (1 + (s.sp or 0) / 60)
          if alive <= AI.config.finish_max_enemies then
            -- finisher: single target, the most SP (= strongest) wins; focus lowest HP
            if isAoe then v = v * 0.6 end
            v = v + (s.sp or 0) / 40 + (1 - u.pct)
          else
            if isAoe and hits >= AI.config.aoe_min then v = v * 1.2 + hits end
            if not isAoe then v = v * 0.8 end
          end
          v = v + kills * 0.5
          if prefer == id then v = v + 100 end
          if bestVal == nil or v > bestVal then best, bestTgt, bestVal = id, u, v end
        end
      end
    end
  end
  if best == nil then
    -- normal attack on the weakest / most dangerous enemy
    local t
    for _, u in ipairs(es) do
      if targetable(u) and (t == nil or u.pct * 2 - (u.threat or 1) < t.pct * 2 - (t.threat or 1)) then t = u end
    end
    return 10000, t
  end
  return best, bestTgt
end

---------------------------------------------------------------- manual mode
local function decideManual(me, sks, units)
  local key = me.isMain and "main" or me.npcId
  local m = AI.config.manual[key] or AI.config.manual[tostring(key)]
  if m == nil then return nil end   -- no skills picked for this unit: use auto
  local a, t = decideRevive(me, sks, units); if a then return a, t, "revive" end
  if m.heal ~= false then a, t = decideHeal(me, m.heal and {m.heal} or sks, units); if a then return a, t, "heal" end end
  if m.cleanse ~= false then a, t = decideCleanse(me, sks, units); if a then return a, t, "cleanse" end end
  if m.cc then a, t = decideControl(me, {m.cc}, units); if a then return a, t, "cc" end end
  if m.buff then a, t = decideBuff(me, {m.buff}, units); if a then return a, t, "buff" end end
  local es = enemies(units)
  local n = 0
  for _, u in ipairs(es) do if targetable(u) then n = n + 1 end end
  local useAoe = m.aoe and n >= (m.aoe_min or AI.config.aoe_min)
  local list = {}
  if useAoe then list[1] = m.aoe elseif m.single then list[1] = m.single end
  a, t = decideDamage(me, list, units)
  return a, t, useAoe and "aoe" or "single"
end

---------------------------------------------------------------- main
function AI.decide(me, units)
  local sks = actorSkills(me.h)
  if AI.config.mode == "manual" then
    local a, t, why = decideManual(me, sks, units)
    if a then return a, t, why end
  end
  local a, t
  a, t = decideRevive(me, sks, units);  if a then return a, t, "revive" end
  a, t = decideHeal(me, sks, units);    if a then return a, t, "heal" end
  a, t = decideCleanse(me, sks, units); if a then return a, t, "cleanse" end
  a, t = decideDispel(me, sks, units);  if a then return a, t, "dispel" end
  a, t = decideControl(me, sks, units); if a then return a, t, "cc" end
  a, t = decideBuff(me, sks, units);    if a then return a, t, "buff" end
  a, t = decideDamage(me, sks, units);  return a, t, "dmg"
end

local function execute(meU, skillId, tgt)
  local F = FightField
  local role = meU.h
  if tgt == nil then role.useSkID = 17001; role:DoClick(); return end   -- defend
  if skillId == 10000 then
    role.useSkID = 10000
  else
    F.CaseSkill(role, skillId)
    if role.useSkID ~= skillId and tgt.ally then
      -- game refused the skill (SP / level / gear): attack instead
      local es = enemies(snapshot())
      tgt = es[1]
      if tgt == nil then role.useSkID = 17001; role:DoClick(); return end
    end
  end
  F.fightHum[tgt.idx]:DoClick()
end

-- Called once per input phase instead of the game's Machine Box logic.
function AI.act()
  local F = FightField
  state.turn = state.turn + 1
  local guard = 0
  while F.conIdx ~= -1 and guard < (MaxFightHum + 1) do
    guard = guard + 1
    local units = snapshot()
    local me
    for _, u in ipairs(units) do if u.idx == F.conIdx then me = u end end
    if me == nil then break end
    local ok, skillId, tgt, why = pcall(AI.decide, me, units)
    if not ok then log("AI lỗi: " .. tostring(skillId)); skillId, tgt, why = 10000, enemies(units)[1], "fallback" end
    local s = db(skillId)
    log(string.format("[L%d] %s -> %s (%s) @%s", state.turn, me.isMain and "NV" or tostring(me.npcId),
      s and s.name or tostring(skillId), why or "", tgt and tostring(tgt.idx) or "-"))
    local before = F.conIdx
    execute(me, skillId, tgt)
    if F.conIdx == before then break end   -- input not accepted; stop to avoid a loop
  end
end

-- Record whether CC landed (call after the turn's animation, e.g. from the
-- next AI.act): units we tried to CC but are still free count as a miss.
function AI.trackCc(units)
  for idx, t in pairs(state.lastCc) do
    if t == state.turn then
      for _, u in ipairs(units) do
        if u.idx == idx then
          if u.seal ~= 0 or u.faint ~= 0 then state.ccFail[idx] = 0
          else state.ccFail[idx] = (state.ccFail[idx] or 0) + 1 end
        end
      end
    end
  end
end

function AI.resetFight() state.turn = 0; state.ccFail = {}; state.lastCc = {}; state.buffTurn = {} end

function AI.install()
  if AI._installed then return end
  AI._installed = true
  local orig = FightField.HandleAutoDig
  AI._orig = orig
  FightField.HandleAutoDig = function(...)
    if AI.config.enabled and MachineBox.autoFight then
      local ok, err = pcall(function() AI.trackCc(snapshot()); AI.act() end)
      if ok then return end
      log("AI lỗi, dùng auto của game: " .. tostring(err))
    end
    return orig(...)
  end
  local origExit = FightField.ExitFight
  FightField.ExitFight = function(...) AI.resetFight(); return origExit(...) end
end

return AI
