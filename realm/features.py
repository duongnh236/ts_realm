"""Chạy từng hoạt động trên một GameClient đã đăng nhập của ts_bot.

Giờ mở lấy theo APK TS Manager (giờ server UTC+7, sửa được trong settings.json):
  * Boss Thế Giới 10:00–23:00: 5 lượt free, rồi dùng vé trong túi tới khi đủ dame / hết vé.
  * 40 NPC: T2/T4/T6 12:00–23:00. Thua thì hồi đầy máu/mana rồi đánh tiếp tới hết giờ hoặc qua đủ
    40 tầng (``max_losses.npc40`` > 0 thì thua chừng ấy trận liên tiếp mới dừng). Xong thì ghi
    ``client._npc40_summary`` để app báo "đi đổi thưởng".
  * Nhị Kiều: Chủ nhật 08:00–23:00. Leo tháp 12922 -> 12959; thua thì hồi đầy rồi leo tiếp từ tầng
    đang đứng, tới khi bị đưa ra khỏi tháp / hết giờ (``max_losses.nhi_kieu`` > 0 thì giới hạn số lần thua).
  * Phó bản đơn: tới khi server báo xong lượt (tự mua vé theo ts_bot).
  * Phó bản đội: chỉ chủ phòng chạy; tạo phòng theo cấp 20/50/80/110.
  * Farm: đi bãi quái map thường tới khi bấm Dừng (realm/farm.py).
"""
from __future__ import annotations

import datetime
import logging
import os
import threading
import time

log = logging.getLogger("bot")

DEFAULT_WINDOWS = {
    "world_boss": {"start": "10:00", "end": "23:00"},
    "npc40": {"days": [0, 2, 4], "start": "12:00", "end": "23:00"},
    "nhi_kieu": {"days": [6], "start": "08:00", "end": "23:00"},
}


def server_now(offset_hours: float = 7.0) -> datetime.datetime:
    return datetime.datetime.utcnow() + datetime.timedelta(hours=offset_hours)


def in_window(win, now=None) -> bool:
    if not win:
        return True
    now = now or server_now(win.get("utc_offset", 7))
    if "days" in win and now.weekday() not in win["days"]:
        return False
    hm = now.strftime("%H:%M")
    return win.get("start", "00:00") <= hm < win.get("end", "24:00")


class Runner:
    def __init__(self, client, config_mod, settings: dict, stop_event: threading.Event, party=None):
        self.c = client
        self.config = config_mod
        self.s = settings
        self.stop = stop_event
        # Party giữa các tab (realm/party.py): {"role": "leader", "members": [client...]} hoặc
        # {"role": "member", "leader": client, "done": Event (đội trưởng chạy xong)}. None = đi một mình.
        self.party = party

    # ---- tiện ích ----
    def window(self, name):
        return (self.s.get("windows") or {}).get(name, DEFAULT_WINDOWS.get(name))

    def _cho_phep(self):
        """Trả lý do dừng (chuỗi) hoặc None — kiểu ``cho_phep`` của ts_bot."""
        if self.stop.is_set():
            return "đã bấm dừng"
        if not self.c.running:
            return "mất kết nối"
        return None

    def _support(self, on: bool):
        self.c.state.support_combat = bool(on)
        # ts_bot chỉ ra lệnh đánh khi `auto_combat` bật (nút AUTO BATTLE của nó). Thiếu dòng này
        # bot vào trận boss rồi đứng im tới hết giờ lượt (log 26/11 14:23). Bật trong lúc chạy
        # hoạt động, xong thì trả lại như cũ.
        if on:
            if not hasattr(self, "_auto_combat_before"):
                self._auto_combat_before = bool(getattr(self.c, "auto_combat", False))
            self.c.auto_combat = True
        elif hasattr(self, "_auto_combat_before"):
            self.c.auto_combat = self._auto_combat_before
            del self._auto_combat_before

    def _loadout_on(self, mode):
        """Áp pet / skill đánh / buff người dùng chọn cho ``mode`` (npc40 / nhi_kieu).
        Trả True nếu đã đổi pet (để lúc xong đổi lại)."""
        opts = dict((self.s.get("loadouts") or {}).get(mode) or {})
        from . import combat_rules, loadout
        if self.party and opts.get("party_pets"):
            self._arrange_party_pets(mode, opts.get("party_pets"))
        prefs = self.s.get("pet_skills") or {}
        if not int(opts.get("pet_skill") or 0) and prefs:
            # chưa chọn skill đánh của pet cho chế độ này -> skill mặc định của võ tướng ra trận
            owner = int(opts.get("pet_id") or 0) or int(getattr(self.c.state, "active_pet_id", 0) or 0)
            if prefs.get(owner):
                opts["pet_skill"] = prefs[owner]
        try:
            loadout.apply(self.c, opts, rules_mod=combat_rules, mode=mode)
        except Exception as exc:
            log.warning("%s: không áp được đội hình (%s) -> đánh tự động", mode, exc)
            return False
        if not int(opts.get("pet_id") or 0) or not hasattr(self.c, "ensure_pet_role"):
            return False
        try:
            self.c.ensure_pet_role(mode)
            return True
        except Exception as exc:
            log.warning("%s: đổi pet lỗi (%s)", mode, exc)
            return False

    def _arrange_party_pets(self, mode, pets):
        """Đi party: đưa các võ tướng người dùng chọn lên đầu danh sách (realm/pet_order.py) để
        chúng ra trận (party chỉ cho mỗi người vài con: võ tướng đi theo + các con đứng đầu)."""
        from . import pet_order
        try:
            pet_order.arrange(self.c, [int(p) for p in pets])
        except Exception as exc:
            log.warning("%s: xếp võ tướng xuất chiến party lỗi (%s)", mode, exc)

    def _loadout_off(self, mode, pet_switched):
        from . import combat_rules, loadout
        try:
            loadout.clear(self.c, mode, rules_mod=combat_rules)
        except Exception as exc:
            log.warning("%s: gỡ đội hình lỗi (%s)", mode, exc)
        if pet_switched:
            try:
                self.c.ensure_pet_role(getattr(self.c, "default_pet_role", "train"))
            except Exception as exc:
                log.warning("%s: trả pet lỗi (%s)", mode, exc)

    def _wait_thread(self, thread, win_name=None, done: threading.Event = None):
        while thread is not None and thread.is_alive():
            if self.stop.is_set() or not self.c.running:
                return "dừng"
            if done is not None and done.is_set():
                return "xong"
            if win_name and not in_window(self.window(win_name)):
                return "hết giờ sự kiện"
            time.sleep(2)
        return "xong"

    # ---- hoạt động ----
    def world_boss(self):
        win = self.window("world_boss")
        if not in_window(win):
            log.info("Boss TG: ngoài giờ %s–%s -> bỏ qua", (win or {}).get("start"), (win or {}).get("end"))
            return False
        from . import world_boss as wb
        opts = dict(self.s.get("world_boss") or {})
        runtime = self.s.get("_runtime_dir") or "runtime"
        dlog = wb.DamageLog(os.path.join(runtime, "world_boss_damage.json"))
        day = server_now(7).strftime("%Y-%m-%d")
        account = getattr(self.c, "_username", None) or "acc"
        # ts_bot tự chặn boss ngoài 12h–23h (GameClient._world_boss_event_open, giờ server VN cũ).
        # TS Realm mở boss từ 10h -> cho client dùng khung giờ của ts_realm thay vì giờ cứng đó.
        self.c._world_boss_event_open = lambda: in_window(self.window("world_boss"))
        # Đội hình boss người dùng chọn trong app: pet ra trận, skill đánh, buff
        try:
            from . import combat_rules, loadout
            loadout.apply(self.c, opts, rules_mod=combat_rules)
        except Exception as exc:
            log.warning("[%s] Boss TG: không áp được đội hình (%s) -> đánh tự động", account, exc)
        self._support(True)
        self.c.state.realm_mode = "boss"      # AI TS Manager + skill dame 1 mục tiêu cao nhất (combat_rules)
        try:
            ok, _why = wb.run(self.c, account, day, dlog, opts, cho_phep=self._cho_phep)
            return ok
        finally:
            self.c.state.realm_mode = None
            self._support(False)

    def pb_don(self):
        self._support(True)
        try:
            return self.c.do_daily_dungeon(cho_phep=self._cho_phep)
        finally:
            self._support(False)

    def pb_doi(self):
        level = int(self.s.get("team_dungeon_level", 50))
        self._support(True)
        try:
            return self.c.do_team_dungeon(level)
        finally:
            self._support(False)

    def _event(self, key):
        ev = getattr(self.config, "event_hom_nay", lambda k: self.config.EVENTS.get(k))(key)
        if not ev:
            raise RuntimeError("events.json của ts_bot không có event '%s'" % key)
        return ev

    def npc40(self):
        win = self.window("npc40")
        if not in_window(win):
            log.info("40 NPC: ngoài giờ (T2/T4/T6 %s–%s) -> bỏ qua", (win or {}).get("start"), (win or {}).get("end"))
            return False
        ev = self._event("npc_40")
        if not self.c.go_to_event(ev):
            log.warning("40 NPC: không vào được sân")
            return False
        if self._party_role() == "member":
            return self._follow("npc40", quest=True)
        self._form_party("40 NPC")
        from . import npc40_loop, npc40_progress
        max_consec = int((self.s.get("max_losses") or {}).get("npc40", 0) or 0)
        self.c._npc40_summary = None
        why = None
        point = tuple(ev["party_battle"]["point"])
        self._support(True)
        self.c.state.quest_mode = True
        self.c.state.realm_mode = "npc40"     # bật AI đánh theo TS Manager (combat_rules)
        pet_switched = self._loadout_on("npc40")
        try:
            t, res = npc40_loop.start(self.c, point, on_loss=lambda: None,
                                      before_repeat=self._heal_party,
                                      window_open=lambda: in_window(self.window("npc40")),
                                      max_consec_losses=max_consec)
            why = self._wait_thread(t)
            why = res.get("why") or why
            log.info("40 NPC: dừng — %s", why)
        finally:
            self.c.stop_npc40_loop()
            tang = npc40_progress.floors_cleared(self.c) or int(getattr(self.c, "_npc40_floor", 0) or 0)
            self.c._npc40_summary = {"floor": tang, "total": npc40_progress.TOTAL_FLOORS,
                                     "why": why or "dừng", "at": time.time()}
            log.info("40 NPC: XONG — đã qua %d/40 tầng, nhớ đi đổi Thắng Lệnh lấy thưởng", tang)
            self.c.state.quest_mode = False
            self.c.state.realm_mode = None
            self._loadout_off("npc40", pet_switched)
            self._support(False)
        return True

    def nhi_kieu(self):
        if not in_window(self.window("nhi_kieu")):
            log.info("Nhị Kiều: ngoài giờ (Chủ nhật 08:00–23:00) -> bỏ qua")
            return False
        ev = self._event("nhi_kieu")
        if not self.c.go_to_event(ev):
            from . import tower2k as tk      # bản APK chỉ tới sảnh 12921 -> tự đi cổng theo capture
            if not (getattr(self.c, "current_map", None) == tk.ENTRY_MAP and tk.enter_tower(self.c, self.stop)):
                log.warning("Nhị Kiều: không vào được tháp (đang ở map %s)", getattr(self.c, "current_map", None))
                return False
        if self._party_role() == "member":
            return self._follow("nhi_kieu")
        self._form_party("Nhị Kiều")
        max_losses = int((self.s.get("max_losses") or {}).get("nhi_kieu", 0) or 0)
        losses = {"n": 0, "last": False}
        done = threading.Event()

        def on_done(lost=False, ly_do="ket"):
            losses["last"] = bool(lost)
            if lost:
                losses["n"] += 1
            log.info("Nhị Kiều: dừng leo (%s, thua %d)", ly_do, losses["n"])
            done.set()

        self._support(True)
        self.c.state.realm_mode = "nhi_kieu"  # chọn bộ buff / skill Nhị Kiều (combat_rules)
        pet_switched = self._loadout_on("nhi_kieu")
        try:
            while not self.stop.is_set():
                done.clear()
                losses["last"] = False
                self.c._floor_crawl_started = False
                if not self.c.start_floor_crawl(ev, on_done=on_done, heal_party=self._heal_party):
                    return False
                why = self._wait_thread(getattr(self.c, "_floor_crawl_thread", None), "nhi_kieu")
                self.c.stop_floor_crawl()
                if why != "xong" or not losses["last"]:
                    break  # leo xong tháp / hết giờ / dừng
                if not in_window(self.window("nhi_kieu")):
                    break
                if max_losses and losses["n"] >= max_losses:
                    log.info("Nhị Kiều: thua đủ %d trận -> bỏ lượt hôm nay (như APK)", max_losses)
                    break
                if not self._in_tower(ev):
                    log.info("Nhị Kiều: thua và đã bị đưa ra khỏi tháp (map %s) -> hết lượt",
                             getattr(self.c, "current_map", None))
                    break
                log.info("Nhị Kiều: thua lần %d -> hồi đầy máu/mana rồi leo tiếp từ tầng đang đứng", losses["n"])
                self._heal_party()
                time.sleep(3)
        finally:
            self.c.stop_floor_crawl()
            self.c.state.realm_mode = None
            self._loadout_off("nhi_kieu", pet_switched)
            self._support(False)
        return True

    # ---- 2K theo đường đi tay (realm/tower2k.py) ----
    def tower2k(self):
        """Nút "Tập trung 2K": vào tháp, mời đội (tab bot + tên người ngoài), đủ thì leo hết tháp.

        settings["tower2k"]: names (tối đa 4 tên nhân vật), pet_mode "use" | "cart", max_fails (10),
        auto_start (đủ đội tự chạy), gather_timeout (giây, 0 = chờ tới khi đủ / bấm Chạy luôn)."""
        from . import tower2k as tk
        opts = dict(self.s.get("tower2k") or {})
        pet_mode = "cart" if opts.get("pet_mode") == "cart" else "use"
        st = {"phase": "gather", "state": "Đi tới điểm tập trung", "history": [], "members": [],
              "pet_mode": pet_mode, "max_fails": int(opts.get("max_fails") or tk.MAX_FAILS), "at": time.time()}
        self.c._tower2k = st
        self.c._tower2k_go = go = threading.Event()
        ev = self._event("nhi_kieu")
        member = self._party_role() == "member"
        if not self._tower2k_enter(ev, st):
            return False
        if pet_mode == "cart":
            st["state"] = "Cất võ tướng vào xe ngựa"
            tk.stash_all_pets(self.c, stop=self.stop)
            self._no_pet_loadout()
        if member:
            leader = (self.party or {}).get("leader")
            st.update(phase="member", state="Chờ đội trưởng %s mời rồi đi theo"
                      % (getattr(leader, "char_name", None) or "?"))
            self.party["out_grace"] = max(float(self.party.get("out_grace", 180)), 900.0)
            ok = self._follow("nhi_kieu")
            st.update(phase="done", state="Đội trưởng đã xong / dừng")
            return ok
        bots = [m for m in ((self.party or {}).get("members") or ()) if getattr(m, "running", False)]
        room = tk.PARTY_MAX - 1 - len(bots)
        names = [n for n in (opts.get("names") or []) if str(n or "").strip()]
        if len(names) > room:
            log.warning("2K: party tối đa 5 người -> bỏ bớt tên: %s", ", ".join(names[room:]))
            names = names[:max(0, room)]
        if bots:
            from . import party as _party
            _party.attach([self.c] + bots, self.c)
        self._support(True)
        self.c.state.realm_mode = "nhi_kieu"
        pet_switched = self._loadout_on("nhi_kieu")
        try:
            from . import party
            g = tk.Gather(self.c, names, bots, say=lambda m: log.info("[%s] %s" % (self.c._label, m)),
                          bots_first=opts.get("invite_order") == "bots_first")
            self._tower2k_gather(g, st, go, opts, bool(names or bots))
            if self.stop.is_set() or not self.c.running:
                st.update(phase="stopped", state="Dừng lúc đang tập trung")
                return False
            pp = ((self.s.get("loadouts") or {}).get("nhi_kieu") or {}).get("party_pets")
            if pet_mode == "use" and pp and not self.party and (party.summary(self.c) or {}).get("size", 1) > 1:
                self._arrange_party_pets("nhi_kieu", pp)   # chỉ có người ngoài: _loadout_on chưa xếp
            st.update(phase="run", state="Bắt đầu leo")
            done, why = tk.Climb(self.c, self.stop, heal_party=self._heal_party,
                                 max_fails=st["max_fails"], status=st,
                                 say=lambda m: log.info("[%s] %s" % (self.c._label, m))).run()
            if done:
                self._tower2k_disband(bots)
            return done
        finally:
            self.c.state.realm_mode = None
            self._loadout_off("nhi_kieu", pet_switched)
            self._support(False)

    def _tower2k_disband(self, bots):
        """Leo xong 2K (đã về Cửa Thành): giải tán tổ đội - các tab bot rời đội rồi đội trưởng rời."""
        time.sleep(2.0)
        for c in [b for b in bots if getattr(b, "running", False)] + [self.c]:
            try:
                c.leave_party()
                time.sleep(0.5)
            except Exception as exc:
                log.warning("2K: rời đội lỗi (%s): %s", getattr(c, "_label", "?"), exc)
        log.info("[%s] 2K: xong lượt -> đã về thành và giải tán tổ đội", self.c._label)

    def _tower2k_enter(self, ev, st):
        from . import tower2k as tk
        m = getattr(self.c, "current_map", None)
        if m in tk.tower_scenes() and m not in (tk.ENTRY_MAP, tk.EXIT_MAP):
            # Đang trong tháp (đã dừng giữa chừng) -> tập trung NGAY tầng này rồi leo tiếp từ đây,
            # không quay về điểm đầu. Party còn nguyên thì đủ đội luôn, chạy ngay.
            st.update(resume=m != tk.START_MAP, state="Tập trung tại %s" % tk.floor_label(m))
            log.info("[%s] 2K: đang ở %s -> tập trung và leo tiếp từ đây", self.c._label, tk.floor_label(m))
            return True
        seq0 = int(getattr(self.c, "realm_notice_seq", 0) or 0)
        # go_to_event của ts_bot chỉ chắc tới sảnh 12921 (bản APK thiếu cổng 12921->12922) ->
        # đứng ở sảnh rồi thì tự đi cổng theo capture. Đã ở sảnh sẵn thì khỏi chọn lại sự kiện.
        if m != tk.ENTRY_MAP and self.c.go_to_event(ev):
            return True
        if getattr(self.c, "current_map", None) == tk.ENTRY_MAP:
            st["state"] = "Đi cổng vào tháp"
            if tk.enter_tower(self.c, self.stop, since_seq=seq0):
                return True
        why = getattr(self.c, "_tk_round_why", None) or self._tower2k_enter_fail(seq0, m)
        st.update(phase="stopped", state="Không vào được tháp 2K: " + why)
        log.warning("2K: không vào được tháp: %s", why)
        return False

    def _tower2k_enter_fail(self, seq0, map_before):
        """Lý do thật khi vào tháp hỏng: server nói gì (thông báo hệ thống), đang ở map nào,
        ngoài giờ mở hay không. Trước đây luôn báo "chỉ mở Chủ nhật 08:00–23:00" dù đúng giờ."""
        from . import tower2k as tk
        said = [t for s, _, t in list(getattr(self.c, "realm_notices", None) or []) if s > seq0 and t.strip()]
        if said:
            return "server báo \"%s\"" % said[-1].strip()[:160]
        win = self.window("nhi_kieu")
        if not in_window(win):
            now = server_now((win or {}).get("utc_offset", 7))
            return "ngoài giờ mở (Chủ nhật %s–%s, giờ VN bot đang tính: %s)" % (
                (win or {}).get("start", "08:00"), (win or {}).get("end", "23:00"), now.strftime("%a %H:%M"))
        cur = getattr(self.c, "current_map", None)
        if getattr(self.c, "in_combat", None) and self.c.in_combat(idle_secs=2.0):
            return "đang kẹt trong trận (map %s), đánh xong rồi bấm lại" % cur
        if cur == tk.ENTRY_MAP:
            return "tới sảnh %s nhưng qua cổng vào tháp không được (chưa tới %s)" % (cur, tk.START_MAP)
        return "chọn sự kiện xong vẫn ở map %s (trước đó %s), chưa tới sảnh %s" % (
            cur, map_before, tk.ENTRY_MAP)

    def _no_pet_loadout(self):
        lo = self.s.setdefault("loadouts", {})
        nk = dict(lo.get("nhi_kieu") or {})
        nk.update(pet_id=0, party_pets=[], pet_skill=0, pet_buff=0)
        lo["nhi_kieu"] = nk

    def _tower2k_gather(self, g, st, go, opts, wait_people):
        from . import party, tower2k as tk
        auto = opts.get("auto_start", True) is not False
        limit = float(opts.get("gather_timeout") or 0)
        t0 = time.time()
        st["state"] = "Đang mời đội ở điểm tập trung"
        log.info("[%s] 2K: tập trung ở %s — chờ %s", self.c._label, tk.scene_name(self.c.current_map),
                 ", ".join([m["name"] for m in g.members()]) or "(đi một mình)")
        while not self.stop.is_set() and self.c.running:
            st["members"] = g.members()
            if not wait_people:
                break
            if g.full() and auto:
                log.info("[%s] 2K: đủ đội -> chạy", self.c._label)
                break
            if go.is_set():
                log.info("[%s] 2K: bấm Chạy luôn -> đi với %d người", self.c._label,
                         (party.summary(self.c) or {}).get("size", 1))
                break
            if limit and time.time() - t0 > limit:
                log.info("[%s] 2K: chờ quá %d giây -> đi với người đã vào", self.c._label, int(limit))
                break
            g.tick()
            time.sleep(1.0)
        st["members"] = g.members()

    # ---- đi farm quái (realm/farm.py) ----
    def farm(self):
        """Đi farm theo đội hình "Farm" trong app, ăn máu / mana theo setup tới khi bấm Dừng."""
        from . import farm as fm
        pets = (self.s.get("farm") or {}).get("pet_skills")
        if isinstance(pets, dict):          # skill từng pet chọn trong mục Farm, thay cho mục Skill võ tướng
            old = self.s.get("pet_skills"), getattr(self.c, "_realm_pet_skill_pref", None)
            self.s["pet_skills"] = self.c._realm_pet_skill_pref = {int(k): int(v) for k, v in pets.items() if int(v)}
            try:
                return self._farm(fm)
            finally:
                self.s["pet_skills"], self.c._realm_pet_skill_pref = old
        return self._farm(fm)

    def _farm(self, fm):
        self.c._farm = st = {}
        f = fm.Farm(self.c, self.s.get("farm"), self.stop, st)
        with f.takeover():
            self._support(True)
            self.c.state.realm_mode = "farm"
            pet_switched = self._loadout_on("farm")
            try:
                return f.run()
            except Exception as exc:
                st.update(why="lỗi: %s" % exc, state="Dừng: lỗi %s" % exc, at=time.time())
                raise
            finally:
                self.c.state.realm_mode = None
                self._loadout_off("farm", pet_switched)
                self._support(False)

    # ---- party ----
    def _heal_party(self):
        """Giữa 2 trận 40 NPC / Nhị Kiều: hồi đầy nhân vật, võ tướng đi theo, võ tướng phụ của mình
        và của các thành viên party (thành viên không tự hồi vì đang quest_mode)."""
        from . import party_heal
        members = (self.party or {}).get("members") if self._party_role() == "leader" else ()
        party_heal.heal_party(self.c, members or ())

    def _party_role(self):
        return (self.party or {}).get("role")

    def _form_party(self, what):
        """Đội trưởng: mời các tab thành viên (đã tới cùng map) vào đội trước khi mở trận."""
        if self._party_role() != "leader":
            return
        from . import party
        members = [m for m in (self.party.get("members") or ()) if getattr(m, "running", False)]
        if not members:
            return
        joined, left = party.form(self.c, members, timeout=float(self.party.get("timeout", 60)),
                                  stop=self.stop)
        log.info("%s: party %d/%d người vào đội%s", what, len(joined) + 1, len(members) + 1,
                 (" — chưa vào: %s" % ", ".join(left)) if left else "")

    def _follow(self, mode, quest=False):
        """Thành viên party: không tự mở trận, đi theo đội trưởng và đánh bằng AI của ``mode``
        (ưu tiên con nguy hiểm, chọn skill theo dame) cho tới khi đội trưởng chạy xong."""
        from . import party
        leader, done = self.party.get("leader"), self.party.get("done")
        log.info("%s: là thành viên party của %s -> đi theo, đánh hỗ trợ", mode, party._label(leader))
        self._support(True)
        self.c.state.quest_mode = bool(quest) or getattr(self.c.state, "quest_mode", False)
        self.c.state.realm_mode = mode
        pet_switched = self._loadout_on(mode)
        out_since = None
        try:
            while not self.stop.is_set() and self.c.running:
                if done is not None and done.is_set():
                    log.info("%s: đội trưởng đã xong -> thành viên dừng", mode)
                    break
                if leader is not None and not getattr(leader, "running", False):
                    log.info("%s: đội trưởng mất kết nối -> thành viên dừng", mode)
                    break
                if leader is not None and not party.in_party_with(leader, self.c):
                    out_since = out_since or time.time()
                    if time.time() - out_since > float(self.party.get("out_grace", 180)):
                        log.info("%s: ngoài đội quá lâu -> thành viên dừng", mode)
                        break
                else:
                    out_since = None
                time.sleep(2)
        finally:
            if quest:
                self.c.state.quest_mode = False
            self.c.state.realm_mode = None
            self._loadout_off(mode, pet_switched)
            self._support(False)
        return True

    def _in_tower(self, ev):
        """Còn đứng trong tháp Nhị Kiều không (dest_map..top_map). Thiếu dữ liệu thì coi như còn."""
        dest = int(ev.get("dest_map") or 0)
        top = int(((ev.get("party_battle") or {}).get("top_map")) or 0)
        try:
            m = int(getattr(self.c, "current_map", 0) or 0)
        except (TypeError, ValueError):
            return True
        if not (dest and top and m):
            return True
        return dest <= m <= top

    ALL = ("world_boss", "nhi_kieu", "npc40", "pb_don", "pb_doi", "tower2k", "farm")

    def run(self, names):
        for n in names:
            if self.stop.is_set():
                break
            if n not in self.ALL:
                log.warning("bỏ qua hoạt động lạ: %s", n)
                continue
            log.info("▶ %s", n)
            try:
                ok = getattr(self, n)()
                log.info("■ %s: %s", n, "xong" if ok else "không chạy / chưa xong")
            except Exception as exc:
                log.exception("■ %s lỗi: %s", n, exc)
