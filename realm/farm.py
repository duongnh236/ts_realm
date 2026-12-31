"""Đi farm quái map thường theo setup skill, ăn máu / mana theo setup (yêu cầu 31/12).

* Đi tới bãi đã chọn (bay về thành gần nhất rồi đi cổng, đường của ts_bot) rồi đi vòng quanh bãi cho quái chạm vào;
  ``still`` = tới bãi thì đứng yên. "Chỗ đang đứng" (map 0) LUÔN đứng yên chờ quái tới (Dương 31/12). Lâu không gặp quái thì báo server sẵn sàng đánh lại, rồi đổi bãi.
* Đánh: đội hình "Farm" trong app (``loadouts.farm``: pet, skill đánh, buff) qua realm/loadout.py + combat_rules.
* Ăn máu / mana giữa hai trận: con nào dưới ngưỡng của nó thì ăn tới ``fill`` %. Nhân vật có ngưỡng riêng, võ tướng
  (con đi theo + võ tướng phụ) dùng ngưỡng của pet. Ngưỡng 0 = không ăn.
* Ba Đậu Yêu: hạn nằm trong S:023-135, ts_bot đọc sẵn (``client.han_dung_con_lai("ba_dau")``) và cũng chỉ theo dõi
  hạn, vì còn hạn thì server tự đầy máu / mana sau mỗi trận. File quay TS Realm 27/11 đúng vậy: hết trận pet còn
  895/1000 SP, trận sau vào lại 1000/1000 mà không có gói dùng thuốc nào. File 29/11 (2K, trận thua lúc 823 giây):
  đội viên kia hết trận nhân vật còn 11830/16872, trận sau 16872/16872; mình không có Ba Đậu thì vẫn thiếu. Vậy còn hạn -> KHÔNG ăn thuốc; hết hạn ->
  ăn theo ngưỡng. Server không báo máu mới ngay lúc hết trận, nên chỉ kiểm được ở đầu trận sau: con nào vào trận mà
  vẫn thiếu máu tức là không được đầy -> từ đó con đó ăn thuốc.
"""
from __future__ import annotations

import contextlib
import logging
import math
import time

log = logging.getLogger("bot")

DEFAULTS = {"map": 0, "spot": 0, "hp_char": 50, "sp_char": 20, "hp_pet": 50, "sp_pet": 20, "fill": 90,
            "stop_no_potion": True, "still": False}
REFILLED = 95               # % đầu trận: từ mức này trở lên coi như Ba Đậu Yêu đã hồi đầy
POLL = 0.25
REARM_AFTER = 20.0          # không gặp quái chừng này giây -> gửi lại "sẵn sàng đánh" (ts_bot: 18 giây)
REARM_GAP = 30.0
NEXT_SPOT_AFTER = 60.0      # vẫn không có quái -> sang bãi kế
NO_MOB_STOP = 300.0         # 5 phút không gặp con nào -> dừng, báo lý do
MAX_KICKS = 3               # bị đưa về thành (chết) liên tiếp chừng này lần -> dừng
KICK_RESET_FIGHTS = 5       # đánh được chừng này trận từ lần về thành trước thì đếm lại từ đầu
HOME_LIMIT = 40.0           # lúc dừng: đi về điểm an toàn tối đa chừng này giây
STUCK_BATTLE = 240.0        # chừng này giây không có lượt nào (một lượt tối đa 90 giây) -> coi như trận đã xong
NEAR = 60


def ba_dau_left(client):
    """timedelta còn lại của Ba Đậu Yêu, None = không có / hết hạn / chưa biết."""
    try:
        return client.han_dung_con_lai("ba_dau")
    except Exception:
        return None


def left_text(left):
    if left is None:
        return ""
    s = int(left.total_seconds())
    d, h, m = s // 86400, s % 86400 // 3600, s % 3600 // 60
    if d:
        return "%d ngày %d giờ" % (d, h)
    return "%d giờ %d phút" % (h, m) if h else "%d phút" % max(1, m)


def _pct(v, default):
    try:
        return max(0, min(100, int(v)))
    except (TypeError, ValueError):
        return default


def clean_opts(opts):
    o = dict(DEFAULTS, **{k: v for k, v in (opts or {}).items() if v is not None})
    for k in ("hp_char", "sp_char", "hp_pet", "sp_pet", "fill"):
        o[k] = _pct(o[k], DEFAULTS[k])
    o["fill"] = max(10, o["fill"])
    for k in ("map", "spot"):
        try:
            o[k] = max(0, int(o[k]))
        except (TypeError, ValueError):
            o[k] = 0
    return o


class Eater:
    """Ăn máu / mana ngoài trận theo ngưỡng. Chỉ luồng farm gọi, nên không bao giờ ăn trùng hai lần."""

    def __init__(self, client, opts):
        self.c, self.o = client, opts
        self.no_hp = False              # đang cần máu mà túi hết thuốc máu
        self.used_potion = False
        self._gen, self._generals = None, []

    def thresholds(self, pet):
        return (self.o["hp_pet"], self.o["sp_pet"]) if pet else (self.o["hp_char"], self.o["sp_char"])

    def low(self, hp, hp_max, sp, sp_max, pet):
        """(thiếu máu, thiếu mana) so với ngưỡng."""
        th, ts = self.thresholds(pet)
        return (th > 0 and hp_max > 0 and hp * 100 < hp_max * th,
                ts > 0 and sp_max > 0 and sp * 100 < sp_max * ts)

    def potions(self):
        """Số thuốc máu / mana dùng được ngoài trận còn trong túi."""
        n = {"hp": 0, "sp": 0}
        for rec in list((getattr(self.c, "bag_slots", None) or {}).values()):
            try:
                v, cnt = self.c._item_info(rec[0]) or {}, int(rec[1])
            except Exception:
                continue
            if v.get("none") or v.get("unusable") or v.get("battle"):
                continue
            for k in n:
                if v.get(k, 0) > 0:
                    n[k] += cnt
        return n

    def _load_generals(self):
        """Võ tướng phụ: máu cuối trận vừa đánh; chưa đánh trận nào thì theo danh sách võ tướng."""
        from . import party_heal
        gen = int(getattr(getattr(self.c, "battle_tracker", None), "generation", 0) or 0)
        if gen == self._gen:
            return self._generals
        self._gen, self._generals = gen, []
        if gen:
            if getattr(self.c, "_realm_generals_healed_gen", None) == gen:
                return self._generals       # hoạt động trước đã hồi đầy sau trận này
            try:
                party_heal.remember_max(self.c)
            except Exception as exc:
                log.debug("nhớ HP tối đa võ tướng lỗi: %s", exc)
            for marker, pid, u in party_heal.own_generals(self.c):
                self._generals.append((marker, "võ tướng 0x%04x" % pid, party_heal._Stat(
                    max(1, int(getattr(u, "hp", 0) or 0)), int(getattr(u, "hp_max", 0) or 0),
                    max(0, int(getattr(u, "sp", 0) or 0)), int(getattr(u, "sp_max", 0) or 0))))
            return self._generals
        active = int(getattr(self.c.state, "active_pet_id", 0) or 0)
        for marker, rec in sorted((getattr(self.c, "pet_login_records", None) or {}).items()):
            pid = int(rec.get("pid") or rec.get("id") or 0)
            known = party_heal._load_max().get(party_heal._key(self.c, pid)) if pid else None
            if not known or pid == active:
                continue                    # chưa biết máu tối đa thật thì để sau trận đầu
            self._generals.append((int(marker), "võ tướng 0x%04x" % pid, party_heal._Stat(
                max(1, int(rec.get("hp") or 0)), int(known[0]), int(rec.get("sp") or 0), int(known[1]))))
        return self._generals

    def _units(self):
        st = self.c.state
        out = [(0, "nhân vật", st.char, False)]
        if getattr(st, "pet", None) is not None and getattr(st, "active_pet_id", 0):
            out.append((int(getattr(self.c, "active_pet_slot", None) or 1), "pet", st.pet, True))
        return out + [(m, label, stat, True) for m, label, stat in self._load_generals()]

    def eat(self, only=None):
        """Một lượt ăn; ``only`` = chỉ các ô này (0 nhân vật, còn lại là ô võ tướng). Trả True nếu có dùng thuốc."""
        c = self.c
        if getattr(c.state, "in_battle", False) or not getattr(c, "bag_slots", None):
            return False
        c._no_item.clear()                  # quái có thể vừa rơi thêm thuốc
        self.no_hp = False
        fill, ate = self.o["fill"], False
        for target, label, u, pet in self._units():
            if only is not None and target not in only:
                continue
            if u.hp_max > 0 and u.hp <= 0:
                u.hp = 1                    # chết trong trận: hết trận server hồi về 1 HP
            low = self.low(u.hp, u.hp_max, u.sp, u.sp_max, pet)
            for kind, need, thr in zip(("hp", "sp"), low, self.thresholds(pet)):
                if not need or c.state.in_battle:
                    continue
                if c._slot_for_known(kind, set()) is None:
                    self.no_hp = self.no_hp or kind == "hp"
                    continue
                c._heal_unit(target, u, label, kind + ("_pet" if pet else "_char"), kind,
                             thr_override=max(fill, thr) / 100.0, force=True)
                ate = True
        self.used_potion = self.used_potion or ate
        return ate

    def start_stats(self):
        """Đầu trận: {ô: (tên, % máu, % mana)} của mình theo đội hình server vừa gửi (0 = nhân vật)."""
        from . import party_heal
        c = self.c
        me = bytes(getattr(c, "self_entity", b"") or b"")
        markers = party_heal._markers(c)
        names = {int(p): n for p, n in list(getattr(c.state, "carried_pets", None) or ())}
        active, out = int(getattr(c.state, "active_pet_id", 0) or 0), {}
        if not me:
            return out
        for u in list((getattr(getattr(c, "battle_tracker", None), "units", None) or {}).values()):
            is_me = bytes(getattr(u, "role_id", b"") or b"") == me
            if not is_me and bytes(getattr(u, "master_id", b"") or b"") != me:
                continue
            pid = party_heal._pid(u)
            slot = 0 if is_me else (int(getattr(c, "active_pet_slot", None) or 1) if pid == active else markers.get(pid))
            if slot is None or not getattr(u, "hp_max", 0):
                continue
            sp_max = int(getattr(u, "sp_max", 0) or 0)
            out[slot] = ("Nhân vật" if is_me else names.get(pid) or "võ tướng %d" % slot,
                         int(u.hp * 100 // u.hp_max), int(u.sp * 100 // sp_max) if sp_max else 100)
        return out


class Farm:
    def __init__(self, client, opts, stop, status=None):
        self.c, self.stop = client, stop
        self.o = clean_opts(opts)
        self.eater = Eater(client, self.o)
        self.still = bool(self.o["still"]) or not self.o["map"]
        self.st = status if status is not None else {}
        self.st.update(state="Chuẩn bị", fights=0, kicks=0, why="", started=time.time(), at=time.time(),
                       map=0, map_name="", spot=0, potions={"hp": 0, "sp": 0}, eat="", unfilled=0, start_hp="")
        self.map, self.home, self.goal, self.anchor = 0, None, None, None
        self.spots, self.spot = [], 0
        self.fights = self.kicks = self._kick_fights = 0
        self.unfilled = set()               # ô nào Ba Đậu còn hạn mà vào trận vẫn thiếu máu / mana
        self._warned = set()

    # ---- tiện ích ----
    def say(self, text, *args):
        log.info("[%s] Farm: " + text, self.c._label, *args)

    def state(self, text):
        self.st.update(state=text, at=time.time())

    def _off(self):
        return self.stop.is_set() or not self.c.running

    def _busy(self):
        return self._off() or bool(getattr(self.c.state, "in_battle", False))

    def _pause(self, secs):
        end = time.time() + secs
        while time.time() < end and not self._busy():
            time.sleep(0.05)

    def follower(self):
        """Đang trong đội của người khác: đội trưởng kéo đi, mình chỉ đánh và ăn."""
        lead, me = getattr(self.c, "party_leader", None), getattr(self.c, "self_entity", None)
        return bool(lead) and bool(me) and bytes(lead) != bytes(me)

    def _generation(self):
        """Số thứ tự trận của ``battle_tracker`` (tăng khi đội hình trận mới về)."""
        return int(getattr(getattr(self.c, "battle_tracker", None), "generation", 0) or 0)

    def _party_size(self):
        from . import party
        return int((party.summary(self.c) or {}).get("size", 1) or 1)

    def _once(self, key, text, *args):
        if key not in self._warned:
            self._warned.add(key)
            self.say(text, *args)

    # ---- ăn ----
    def ba_dau_on(self):
        """Ba Đậu Yêu còn hạn không (báo một lần lúc biết, lúc sắp hết và lúc hết)."""
        left = ba_dau_left(self.c)
        if left is None:
            if "ba_dau_on" in self._warned:
                self._once("ba_dau_off", "Ba Đậu Yêu đã hết hạn -> chuyển sang ăn thuốc theo setup")
            return False
        self._once("ba_dau_on", "Ba Đậu Yêu còn %s -> server tự đầy máu/mana sau trận, không ăn thuốc", left_text(left))
        if left.total_seconds() < 86400:
            self._once("ba_dau_soon", "Ba Đậu Yêu sắp hết hạn (còn %s), nhớ gia hạn", left_text(left))
        return True

    def feed(self):
        """Giữa hai trận: ăn theo setup. Trả False nếu cần máu mà hết thuốc máu (lại không có Ba Đậu)."""
        free = self.ba_dau_on()
        self.st["eat"] = "ba_dau" if free else "potion"
        if not free:
            self.eater.eat()
        elif self.unfilled:
            self.eater.eat(only=self.unfilled)
        self.st["potions"] = self.eater.potions()
        return free or not self.eater.no_hp

    def _on_battle_start(self):
        stats = self.eater.start_stats()
        self.st["start_hp"] = " · ".join("%s %d%%/%d%%" % stats[k] for k in sorted(stats))
        # Trận đầu có thể thiếu máu từ trước khi bấm farm: chỉ xét Ba Đậu từ trận thứ hai
        if not self.fights or ba_dau_left(self.c) is None:
            return
        low = {k for k, (_n, hp, sp) in stats.items() if min(hp, sp) < REFILLED}
        new = low - self.unfilled
        if stats and not low and not self.unfilled:
            self._once("refill_ok", "Ba Đậu Yêu có hồi: vào trận cả đội đầy (%s)", self.st["start_hp"])
        if new:
            self.unfilled |= new
            self.st["unfilled"] = len(self.unfilled)
            self.say("Ba Đậu Yêu còn hạn nhưng vào trận chưa đầy: %s (máu/mana) -> từ giờ ăn thuốc theo setup",
                     ", ".join("%s %d%%/%d%%" % stats[k] for k in sorted(new)))

    # ---- đi ----
    def _travel(self):
        """Về đúng map farm. Trả None nếu tới nơi, hoặc chuỗi lý do."""
        c = self.c
        if c.current_map == self.map:
            return None
        if self._party_size() > 1:
            return "đang trong đội nên không tự bay sang map khác (kéo đội tới bãi rồi chọn Chỗ đang đứng)"
        name = self.st["map_name"]
        for turn in range(2):
            if self._off():
                return "đã dừng"
            self.state("Đang đi tới %s" % name)
            self.say("đi tới %s (map %s) từ map %s", name, self.map, c.current_map)
            try:
                ok = c.follow_smart_route(self.map, self.home, abort=self._off, flee=True)
            finally:
                c.flee_mode = False
            if ok or c.current_map == self.map:
                return None
            self._pause(3.0)
        return "đã dừng" if self._off() else "không đi được tới %s (đang ở %s)" % (name, self._here())

    def _here(self):
        from . import farm_map
        return farm_map.map_name(self.c.current_map)

    def _pick(self):
        """Chọn map + bãi. Trả None hoặc lý do không farm được."""
        from . import farm_map
        c, want = self.c, self.o["map"]
        if c.pos is None and c.current_map is not None:
            c.refresh_server_position(c.current_map)
        if want and not self.follower():
            self.map, self.spots = want, farm_map.spots(want)
            if not self.spots:
                return "map %s không có bãi quái" % want
            self.spot = min(self.o["spot"], len(self.spots)) - 1 if self.o["spot"] else 0
            self.home, self.goal = self.spots[self.spot]
        else:
            self.map = int(c.current_map or 0)
            if not self.map or not c.pos:
                return "chưa biết đang đứng ở đâu, đi một bước trong game rồi bấm lại"
            self.home = self.anchor = tuple(c.pos)
        self.st.update(map=self.map, map_name=farm_map.map_name(self.map), spot=self.spot + 1 if self.spots else 0)
        return None

    def _arm(self):
        """Báo server sẵn sàng đánh để quái chạm vào là vào trận (ts_bot ``combat_ready``)."""
        if not self._busy():
            self.c.combat_ready()

    def _next_spot(self):
        if self.o["spot"] or len(self.spots) < 2:
            return
        self.spot = (self.spot + 1) % len(self.spots)
        self.home, self.goal = self.spots[self.spot]
        self.st["spot"] = self.spot + 1
        self.say("bãi này không có quái -> sang bãi %d/%d", self.spot + 1, len(self.spots))

    def _walk(self, step):
        """Một chặng ngắn: tới bãi nếu chưa tới, không thì đi vòng quanh bãi."""
        c = self.c
        if not c.pos:
            c.refresh_server_position(c.current_map)
            return
        if self.goal is not None:
            pt = c._bam_o_di_duoc(self.goal, c.pos) or self.goal
            self.state("Đi ra bãi %d" % (self.spot + 1))
            ok = c.navigate_to(int(pt[0]), int(pt[1]), flee=False, abort=self._busy, require_smart_path=True)
            if ok or (c.pos and math.hypot(c.pos[0] - pt[0], c.pos[1] - pt[1]) <= NEAR):
                self.anchor, self.goal = tuple(pt), None
            elif not self._busy():
                self._once("goal%s" % (self.goal,), "không đi tới được bãi %d -> farm quanh chỗ đang đứng", self.spot + 1)
                self.anchor, self.goal = tuple(c.pos), None
            return
        if self.still:
            self.state("Đứng yên chờ quái")
            self._pause(1.0)
            return
        self.state("Đang tìm quái")
        from train_bot import config
        off = config.RUN_AROUND_OFFSETS
        dx, dy = off[step % len(off)]
        pt = c._bam_o_di_duoc((self.anchor[0] + dx, self.anchor[1] + dy), c.pos)
        if pt is None:
            self._once("ground%s" % self.map, "map này không có dữ liệu địa hình -> đứng yên chờ quái tới")
            self._pause(1.0)
            return
        c.navigate_to(int(pt[0]), int(pt[1]), flee=False, abort=self._busy, require_smart_path=True)
        self._pause(float(getattr(config, "RUN_STEP_WAIT", 0.7)))

    def _kicked(self):
        """Không còn ở map farm (chết bị đưa về thành). Trả None nếu đã quay lại, hoặc lý do dừng."""
        if self.fights - self._kick_fights >= KICK_RESET_FIGHTS:
            self.kicks = 0
        self._kick_fights = self.fights
        self.kicks += 1
        self.st["kicks"] = self.st.get("kicks", 0) + 1
        where = self._here()
        self.say("bị đưa về %s (lần %d liên tiếp)", where, self.kicks)
        if self.kicks >= MAX_KICKS:
            return "bị đưa về thành %d lần liên tiếp, bãi này quá sức" % self.kicks
        self.state("Bị đưa về %s, ăn rồi quay lại" % where)
        self._pause(2.0)
        if ba_dau_left(self.c) is not None and self.c.state.char.hp <= 1:
            self.eater.eat(only={0})                    # chết rồi thì chưa chắc Ba Đậu hồi: ăn để đi đường không chết nữa
        if not self.feed() and self.o["stop_no_potion"]:
            return "hết thuốc máu"
        why = self._travel()
        if why is None and self.spots:
            self.goal = self.spots[self.spot][1]
        elif why is None:
            self.goal = self.home
        return why

    # ---- vòng chính ----
    def run(self):
        """Gọi trong ``takeover()``, sau khi đã áp đội hình."""
        from . import farm_map
        self.state("Đang nạp bản đồ")
        try:
            from . import party_heal
            party_heal.fix_active_pet_max(self.c)       # sau khi đổi pet: máu tối đa thật của con vừa ra trận
        except Exception as exc:
            log.debug("HP tối đa pet: %s", exc)
        why = farm_map.load()
        if why is None:
            with farm_map.using():
                why = self._pick() or (None if self.follower() else self._travel())
                if why is None:
                    why = self._loop()
                    self._go_home()
                    end = time.time() + 90.0            # lỡ dính thêm trận lúc đi về: đánh nốt rồi mới tắt đánh tự động
                    while self.c.running and self.c.state.in_battle and time.time() < end:
                        time.sleep(POLL)
        self.st.update(why=why, state="Dừng: %s" % why, at=time.time())
        self.say("dừng — %s (đã đánh %d trận)", why, self.fights)
        return self.fights > 0

    def _loop(self):
        fighting, began, step = False, 0.0, 0
        checked = counted = self._generation()      # số thứ tự trận đã kiểm máu lúc vào / đã tính là xong
        if not self.feed() and self.o["stop_no_potion"]:
            return "hết thuốc máu"
        self._arm()
        last = armed = moved = time.time()          # trận gần nhất / lần báo sẵn sàng / lần đổi bãi
        while True:
            if not self.c.running:
                return "mất kết nối"
            if self.c.state.in_battle:
                if not fighting:
                    fighting, began = True, time.time()
                    self.state("Đang đánh trận %d" % (self.fights + 1))
                gen = self._generation()
                if gen != checked:                  # đội hình của ĐÚNG trận này đã về, chưa ai kịp đánh
                    checked = gen
                    self._on_battle_start()
                last = time.time()
                if last - max(began, float(getattr(self.c, "last_turn_time", 0) or 0)) > STUCK_BATTLE:
                    self.say("%d giây không có lượt nào -> coi như trận đã xong", int(STUCK_BATTLE))
                    self.c.state.in_battle = False
                time.sleep(POLL)
                continue
            if fighting:
                fighting = False
                if not self._generation() or self._generation() != counted:
                    counted = self._generation()
                    self.fights += 1
                    self.st["fights"] = self.fights
                time.sleep(0.5)                     # chờ máu cuối trận về đủ (như ts_bot)
                if self.c.state.in_battle:
                    continue
                if not self.feed() and self.o["stop_no_potion"]:
                    return "hết thuốc máu"
                last = time.time()
                continue
            if self.stop.is_set():
                return "đã bấm dừng"
            if self.follower():
                self.state("Đi theo đội trưởng, chờ vào trận")
                time.sleep(POLL)
                continue
            if self.c.current_map != self.map:
                why = self._kicked()
                if why:
                    return why
                self._arm()
                last = armed = moved = time.time()
                continue
            now = time.time()
            if now - last > NO_MOB_STOP:
                return "%d phút không gặp quái" % int(NO_MOB_STOP // 60)
            if now - last > REARM_AFTER and now - armed > REARM_GAP:
                self._arm()
                armed = time.time()
                continue
            if now - max(last, moved) > NEXT_SPOT_AFTER:
                self._next_spot()
                moved = now
            self._walk(step)
            step += 1

    def _go_home(self):
        """Dừng rồi thì đứng ở điểm an toàn cạnh bãi, khỏi bị quái đánh lúc bot không đánh nữa."""
        c = self.c
        if not c.running or self.follower() or c.current_map != self.map or not self.spots or not c.pos:
            return
        safe = min((s for s, _m in self.spots if s), default=None,
                   key=lambda p: math.hypot(p[0] - c.pos[0], p[1] - c.pos[1]))
        if safe is None:
            return
        self.state("Đi về điểm an toàn")
        end = time.time() + HOME_LIMIT
        while c.running and time.time() < end and c.current_map == self.map:
            if c.state.in_battle:
                time.sleep(POLL)
                continue
            if c.navigate_to(int(safe[0]), int(safe[1]), flee=False, require_smart_path=True,
                             abort=lambda: time.time() > end or bool(c.state.in_battle)):
                return
            time.sleep(POLL)

    # ---- bật / trả lại các công tắc của ts_bot ----
    def _box(self):
        """Hộp máy của server cũng tự uống thuốc (ts_bot bật ở 50% máu, 53% mana). Để mức thấp nhất cho đúng setup
        người dùng; nhân vật chết thì về thành, pet chết thì ở lại đánh tiếp (hết trận nó sống lại 1 HP rồi ăn)."""
        return bytes([1, 1, 1, 1, 0, 0, 1, 0, 0, 0, 0])

    @contextlib.contextmanager
    def takeover(self):
        """Giữ các công tắc của ts_bot trong lúc farm. Phải bật TRƯỚC khi đổi pet: ``switch_pet`` của ts_bot gọi
        ``heal_full`` ăn đầy thuốc, bỏ qua setup và Ba Đậu Yêu."""
        self._prepare()
        try:
            yield self
        finally:
            self._restore()

    def _prepare(self):
        c = self.c
        self._saved = {k: getattr(c, k, None) for k in ("_auto_battle_enabled", "auto_sell_noi_dat", "auto_cat_do",
                                                        "flee_mode")}
        c._auto_battle_enabled = True
        c.auto_sell_noi_dat = c.auto_cat_do = False     # đường đi của ts_bot ghé thành bán đồ / cất đồ: tắt
        c.flee_mode = False
        c.state.quest_mode = False
        c.do_heal = lambda force=False: None            # chỉ Eater được ăn, theo setup
        c.heal_full = lambda force=False: None
        c.machinebox_payload = self._box
        real_town = c.go_to_town
        # Bản gốc thử tới 150 giây và không biết nút Dừng
        c.go_to_town = lambda city, flag=0, tries=30, wait=2.0, battle_grace=90.0: (
            not self._off() and real_town(city, flag, tries=min(tries, 15), wait=wait, battle_grace=min(battle_grace, 30.0)))

    def _restore(self):
        c = self.c
        for k in ("do_heal", "heal_full", "machinebox_payload", "go_to_town"):
            c.__dict__.pop(k, None)
        for k, v in self._saved.items():
            setattr(c, k, v)
        if c.running and not c.state.in_battle:
            try:
                c.send(0x41, b"\x01\x00" + c.machinebox_payload())     # trả mức uống thuốc của hộp máy về như lúc login
            except OSError:
                pass


def summary(client, running=False):
    """Trạng thái cho app: farm đang làm gì, số trận, thuốc còn, hạn Ba Đậu Yêu."""
    left = ba_dau_left(client)
    out = dict(getattr(client, "_farm", None) or {})
    out.update(running=bool(running), ba_dau=left_text(left),
               ba_dau_soon=left is not None and left.total_seconds() < 86400)
    if out.get("started"):
        out["minutes"] = int(((time.time() if running else out.get("at", 0)) - out["started"]) // 60)
    return out
