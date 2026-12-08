-- TS Realm bot agent chạy bên trong game TS Legend bản H5 (nạp bằng h5lua.rt.eval).
-- App gọi __tsr.tick(cfgJson) mỗi giây; mọi hành động đều dùng hàm có sẵn của game
-- (Dungeon.*, MachineBox.*, MarkManager.*), y như người chơi bấm nút.
__tsr = __tsr or {}
local T = __tsr
local json = rawget(_G, "json") or require("cjson")
T.v = 4
T.logs = T.logs or {}
T.done = T.done or {}      -- [dungeonId] = số lượt đã xong trong phiên bot
T.bought = T.bought or {}  -- [dungeonId] = số lượt đã mua trong phiên bot
T.fail = T.fail or {}      -- [dungeonId] = số lần vào thất bại liên tiếp

local function now() return CGTimer.time or 0 end

local function L(s)
  table.insert(T.logs, tostring(s))
  if #T.logs > 80 then table.remove(T.logs, 1) end
end

T.log = L

local function safe(f, ...)
  local ok, r = pcall(f, ...)
  if not ok then L("⚠ lỗi: " .. tostring(r)); return nil end
  return r
end

local function attr(r, a)
  if r == nil or r.GetAttribute == nil then return 0 end
  return r:GetAttribute(a) or 0
end

local function dname(id)
  local ok, n = pcall(Dungeon.GetName, id)
  if ok and n and n ~= "" then return n end
  return "PB " .. tostring(id)
end

-- -------------------------------------------------------------- trạng thái
local function unit(r)
  return { name = r.name, lv = attr(r, EAttribute.Lv), hp = attr(r, EAttribute.Hp), maxHp = attr(r, EAttribute.MaxHp),
           sp = attr(r, EAttribute.Sp), maxSp = attr(r, EAttribute.MaxSp), npcId = r.npcId }
end

function T.used(d)
  local m = MarkManager.missions[d.dayilyFlag]
  return m and m.step or 0
end

function T.remaining(d)
  local n = d.dayilyCount - T.used(d)
  if d.kind == 2 then
    local ok, v = pcall(UIVIP.GetVIPLevel, EVIPPermission.Dungeon)
    if ok and v then n = n + v end
  elseif d.kind == 4 then
    local ok, v = pcall(UIVIP.GetVIPLevel, EVIPPermission.EpicDungeon)
    if ok and v then n = n + v end
  end
  return n
end

function T.canSweep(d)
  return d.skipFlag ~= nil and d.skipFlag ~= 0 and MarkManager.GetMissionFlag(d.skipFlag) and true or false
end

function T.state()
  local s = { v = T.v, login = (Network.loginFinished and Role.player ~= nil) and true or false }
  if not s.login then return s end
  local p = Role.player
  s.me = unit(p)
  s.id = tostring(Role.playerId)
  s.scene = SceneManager.sceneId
  s.area = SceneManager.areaId
  s.dungeon = SceneManager.dungeonId
  s.war = p.war ~= EWar.None
  s.battle = FightField.isInBattle and true or false
  s.inRoom = Dungeon.isInRoom and true or false
  s.autoFight = MachineBox.autoFight and true or false
  s.autoMove = MachineBox.autoMove and true or false
  s.pets = {}
  for _, n in pairs(Role.GetFollowNpcs(Role.playerId)) do table.insert(s.pets, unit(n)) end
  if Role.fightNpc then s.fightPet = unit(Role.fightNpc) end
  return s
end

-- danh sách phó bản đơn (kind 2) / đội (kind 1) hợp cấp
function T.dungeons()
  local out = {}
  local lv = attr(Role.player, EAttribute.Lv)
  for id, d in pairs(dungeonDatas) do
    if (d.kind == 1 or d.kind == 2) and d.minLv <= lv and d.maxLv >= lv then
      table.insert(out, { id = id, name = dname(id), kind = d.kind, minLv = d.minLv, maxLv = d.maxLv,
        maxPlayer = d.maxPlayer, left = T.remaining(d), daily = d.dayilyCount, sweep = T.canSweep(d), time = d.time })
    end
  end
  table.sort(out, function(a, b) if a.kind ~= b.kind then return a.kind > b.kind end return a.id < b.id end)
  return out
end

-- -------------------------------------------------------------- móc vào game (1 lần)
local function hook()
  if T.hooked then return end
  T.hooked = true
  local origResult = Dungeon.ReciveDungeonResult
  Dungeon.ReciveDungeonResult = function(data, readResult, closeUI)
    local r = origResult(data, readResult, closeUI)
    if T.cur then
      T.done[T.cur] = (T.done[T.cur] or 0) + 1
      T.fail[T.cur] = 0
      L("🏁 Xong " .. dname(T.cur) .. (closeUI and " (quét nhanh)" or "") .. " — lượt " .. T.done[T.cur])
      T.finished = now()
    end
    return r
  end
  local origReset = Dungeon.ReciveResetCount
  Dungeon.ReciveResetCount = function(data)
    local r = origReset(data)
    T.waitUntil = 0
    return r
  end
end

-- -------------------------------------------------------------- vòng chạy
local function setSuperAI(on)
  if on then
    if T.oldSuperAI == nil then T.oldSuperAI = Define.SuperAI and true or false end
    Define.SuperAI = true
  elseif T.oldSuperAI ~= nil then
    Define.SuperAI = T.oldSuperAI
    T.oldSuperAI = nil
  end
end

local function busy()
  if UI.IsVisible(UILoading) then return "đang tải" end
  if Role.player.war ~= EWar.None or FightField.isInBattle then return "đang đánh" end
  return nil
end

-- trong phó bản: bật tự đi + tự đánh của game (SuperAI đi theo nhiệm vụ PB), tự qua thoại, nhận thưởng rồi ra
local function inDungeon(c, t)
  local d = dungeonDatas[SceneManager.dungeonId]
  if T.cur ~= SceneManager.dungeonId then
    T.cur = SceneManager.dungeonId
    L("🚪 Vào " .. dname(T.cur))
  end
  if not T.enterAt then T.enterAt = t; T.lastPos = nil; T.stillAt = t end
  setSuperAI(true)
  if UI.IsVisible(UIResult) then
    L("🎁 Nhận thưởng, rời phó bản")
    safe(UIResult.OnClickfun1)
    return "nhận thưởng"
  end
  if UI.IsVisible(UICheck) then
    T.checkAt = T.checkAt or t
    if t - T.checkAt > 1 then safe(UICheck.OnClick_Next) end
    if t - T.checkAt > 8 then safe(UI.Close, UICheck, 1); T.checkAt = nil end
    return "qua thoại"
  end
  T.checkAt = nil
  local leader = Team.IsAlone(Role.playerId) or Team.IsLeader(Role.playerId)
  if c.autoFight ~= false and not MachineBox.autoFight and not SceneManager.CheckLimit(SceneManager.sceneId, ESceneLimit.NoMachinebox) then
    safe(MachineBox.SetAutoFight, true, true)
  end
  local b = busy()
  if b then T.stillAt = t; return b end
  if leader and not MachineBox.autoMove then safe(MachineBox.SetAutoMove, true) end
  -- kẹt: đứng yên lâu thì dẫn đường lại theo nhiệm vụ PB
  local pos = Role.player.position
  if T.lastPos and pos and math.abs(pos.x - T.lastPos.x) + math.abs(pos.y - T.lastPos.y) > 1 then T.stillAt = t end
  T.lastPos = pos and { x = pos.x, y = pos.y } or nil
  if leader and t - T.stillAt > 15 and d then
    L("🧭 Đứng yên lâu, dẫn đường lại")
    safe(MarkManager.Navigation, d.missionFlag)
    T.stillAt = t
  end
  local limit = ((d and d.time or 30) + 2) * 60
  if t - T.enterAt > limit then
    L("⏱ Quá giờ phó bản, rời ra")
    safe(Dungeon.LeaveSinglePlayDungeon)
    T.enterAt = t
  end
  return "trong phó bản"
end

-- phòng đội: thành viên bấm sẵn sàng, chủ phòng đủ người sẵn sàng thì bắt đầu
local function inRoom(c, t)
  if Dungeon.nowDungeonOwnerId == Role.playerId then
    local n = table.Count(Dungeon.dungeonNowRoomPlayers)
    local need = c.teamMin or 1
    if n >= need and Dungeon.CheckTeamIsReady() and t >= (T.waitUntil or 0) then
      L("▶ Bắt đầu phó bản đội (" .. n .. " người)")
      safe(Dungeon.SendStartMultiplayerDungeon)
      T.waitUntil = t + 5
    end
    T.roomAt = T.roomAt or t
    if t - T.roomAt > (c.roomWait or 120) then
      L("⌛ Chờ đồng đội quá lâu, rời phòng")
      safe(Dungeon.SendLeaveTeam)
      T.roomAt = nil
      T.skip = T.skip or {}
      T.skip[Dungeon.nowDungeonId] = true
    end
    return "phòng đội " .. n .. "/" .. need
  end
  local me
  for _, v in pairs(Dungeon.dungeonNowRoomPlayers) do if v.id == Role.playerId then me = v end end
  if me and not me.prepare and t >= (T.waitUntil or 0) then
    L("✋ Sẵn sàng trong phòng đội")
    safe(Dungeon.SendPrepare)
    T.waitUntil = t + 5
  end
  return "chờ chủ phòng bắt đầu"
end

local function nextJob(c, t)
  T.skip = T.skip or {}
  local lv = attr(Role.player, EAttribute.Lv)
  for _, e in ipairs(c.list or {}) do
    local d = dungeonDatas[e.id]
    if d and not T.skip[e.id] and d.minLv <= lv and d.maxLv >= lv then
      local left = T.remaining(d)
      if left > 0 then return e, d, left end
      local bought = T.bought[e.id] or 0
      if bought < (c.buyMax or 0) then return e, d, 0 end
      if not T.noted or not T.noted[e.id] then
        T.noted = T.noted or {}
        T.noted[e.id] = true
        L("✔ " .. dname(e.id) .. ": hết lượt" .. ((c.buyMax or 0) > 0 and " (đã mua đủ " .. bought .. ")" or ""))
      end
    end
  end
  return nil
end

function T.tick(cfgJson)
  if cfgJson and cfgJson ~= "" then T.cfg = json.decode(cfgJson); T.aiDirty = true end
  local c = T.cfg or {}
  if T.aiDirty and rawget(_G, "TSR_AI") and FightField and MachineBox then
    T.aiDirty = false
    pcall(T.applyAI, c.ai or {})
  end
  local t = now()
  local out = { v = T.v }
  local ok, err = pcall(function()
    if not (Network.loginFinished and Role.player ~= nil) then out.status = "chưa vào game"; return end
    hook()
    if not c.on then
      setSuperAI(false)
      out.status = "nghỉ"
      return
    end
    if SceneManager.dungeonId ~= 0 then out.status = inDungeon(c, t); return end
    if T.enterAt then T.enterAt = nil; T.cur = nil end
    setSuperAI(false)
    local b = busy()
    if b then out.status = b; return end
    if Dungeon.isInRoom then out.status = inRoom(c, t); return end
    T.roomAt = nil
    if t < (T.waitUntil or 0) then out.status = "chờ máy chủ"; return end
    local e, d, left = nextJob(c, t)
    if not e then out.status = "xong hết"; out.finished = true; return end
    if left <= 0 then
      T.bought[e.id] = (T.bought[e.id] or 0) + 1
      L("🛒 Mua thêm lượt " .. dname(e.id) .. " (" .. T.bought[e.id] .. "/" .. (c.buyMax or 0) .. ")")
      UISell.SetAsk(13, true)          -- không hỏi lại hộp xác nhận giá
      safe(Dungeon.SendResetCount, e.id, nil)
      T.waitUntil = t + 6
      out.status = "mua lượt"
      return
    end
    T.fail[e.id] = (T.fail[e.id] or 0) + 1
    if T.fail[e.id] > 3 then
      L("✖ " .. dname(e.id) .. ": vào không được 3 lần, bỏ qua")
      T.skip[e.id] = true
      return
    end
    Dungeon.isSending = false
    T.cur = e.id
    if d.kind == 2 then
      if c.sweep and T.canSweep(d) then
        L("⚡ Quét nhanh " .. dname(e.id) .. " (còn " .. left .. ")")
        safe(Dungeon.SendSkip, e.id)
      else
        L("➡ Vào " .. dname(e.id) .. " (còn " .. left .. ")")
        safe(Dungeon.SendCreateDungeon, e.id, false, d.kind)
      end
    else
      if (e.mode or c.teamMode) == "join" then
        L("👥 Ghép đội nhanh " .. dname(e.id) .. " (còn " .. left .. ")")
        safe(Dungeon.SendJoinAnyway, e.id)
      else
        L("👥 Tạo phòng " .. dname(e.id) .. " (còn " .. left .. ")")
        safe(Dungeon.SendCreateDungeon, e.id, false, 1)
      end
    end
    T.waitUntil = t + 8
    out.status = "đang vào"
  end)
  if not ok then out.status = "lỗi"; L("⚠ " .. tostring(err)) end
  out.logs = T.logs
  T.logs = {}
  out.done = {}
  for k, v in pairs(T.done) do out.done[tostring(k)] = v end
  return json.encode(out)
end

-- -------------------------------------------------------------- AUTO thông minh (tsr_smartai.lua)
function T.applyAI(a)
  local AI = TSR_AI
  AI.install()
  local cf = AI.config
  cf.enabled = a.mode == "auto" or a.mode == "manual"
  cf.mode = a.mode == "manual" and "manual" or "auto"
  for _, k in ipairs({"revive", "cleanse", "dispel", "buffs", "control"}) do
    if a[k] ~= nil then cf[k] = a[k] and true or false end
  end
  if a.heal_hp then cf.heal_hp = a.heal_hp end
  if a.heal_main_hp then cf.heal_main_hp = a.heal_main_hp end
  if a.aoe_min then cf.aoe_min = a.aoe_min end
  cf.manual = a.manual or {}
  if a.fightLog then cf.log = function(m) L("⚔ " .. m) end else cf.log = nil end
  L("🧠 Đánh trận: " .. (not cf.enabled and "tự đánh của game" or cf.mode == "manual" and "skill chọn sẵn" or "AUTO thông minh"))
end

local function skillList(role, ids)
  local out, seen = {}, {}
  for _, id in ipairs(ids) do
    if id and id > 0 and not seen[id] then
      seen[id] = true
      local s = TSR_SKILLDB and TSR_SKILLDB[id]
      local ok, lv = pcall(role.GetSkillLv, role, id)
      if s and ok and lv and lv > 0 then
        local tags = {}
        if s.atk then table.insert(tags, (s.n or 1) >= 3 and "aoe" or "single") end
        if s.hcc or s.scc then table.insert(tags, "cc") end
        if s.heal then table.insert(tags, "heal") end
        if s.buff or s.shield then table.insert(tags, "buff") end
        if #tags > 0 then
          table.insert(out, { id = id, name = s.name, lv = lv, sp = s.sp, n = s.n, icon = s.icon and true or false,
            tags = table.concat(tags, ",") })
        end
      end
    end
  end
  return out
end

-- nhân vật + pet đang theo, kèm skill dùng được trong trận (để chọn skill)
function T.units()
  local res = { units = {} }
  if not (Network.loginFinished and Role.player ~= nil) then res.err = "chưa vào game"; return json.encode(res) end
  if not rawget(_G, "TSR_SKILLDB") then res.err = "chưa nạp bảng skill"; return json.encode(res) end
  local p = Role.player
  local ids = {}
  for id, _ in pairs(p.data and p.data.skills or {}) do table.insert(ids, id) end
  table.sort(ids)
  table.insert(res.units, { key = "main", name = p.name .. " (nhân vật)", skills = skillList(p, ids) })
  for _, n in pairs(Role.GetFollowNpcs(Role.playerId)) do
    local nd = npcDatas[n.npcId]
    local list = {}
    if nd then
      for k = 1, (Role.maxNpcSkill or 3) do table.insert(list, nd.skills and nd.skills[k]) end
      table.insert(list, nd.specialSkill)
      table.insert(list, nd.upgradeSkill)
    end
    table.insert(res.units, { key = tostring(n.npcId), name = n.name, skills = skillList(n, list) })
  end
  return json.encode(res)
end

function T.reset()
  T.done, T.bought, T.fail, T.skip, T.noted = {}, {}, {}, {}, {}
  T.waitUntil, T.enterAt, T.cur = 0, nil, nil
  return "ok"
end

function T.info()
  local s = T.state()
  if s.login then s.dungeons = T.dungeons() end
  return json.encode(s)
end

return "tsr agent v" .. T.v
