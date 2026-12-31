"""Cầu nối cho app Android (Chaquopy). Mỗi tab trên app = một ``Session`` = một tài khoản.

Java gọi các hàm cấp module, mọi giá trị trả về là chuỗi JSON để Java đọc dễ:
    init(runtime_dir)                 -> {"ok": true, "servers": [...]}
    login(tab, user, pw, server)      -> {"ok": true}  (chạy nền; xem status)
    run(tab, features_json, opts_json)-> {"ok": true}  features: ["world_boss","npc40","nhi_kieu",...]
    run_party(leader_tab, member_tabs_json, features_json, opts_json) -> 40 NPC / Nhị Kiều theo party
    form_party(leader_tab, member_tabs_json) -> chỉ lập đội (mời các tab cùng map), chạy nền
    tower2k(leader_tab, member_tabs_json, opts_json) -> nút "Tập trung 2K" (mời tab + tên người ngoài, đủ thì leo)
    farm_maps()                       -> danh sách bãi quái để chọn ở mục Farm
    tower2k_go(tab)                   -> đang tập trung: chạy luôn với người đã vào đội
    realm_party_status()              -> {"ok": true, "tabs": [{tab, user, char, map, busy, leader, members}]}
    stop(tab) / logout(tab)
    status(tab)                       -> {"state": ..., "char": ..., "map": ..., "task": ...}
    logs(tab, since)                  -> {"next": n, "lines": [...]}
    bag_list(tab)                     -> {"ok": true, "items": [{tid, name, qty, stacks}]}
    combine(tab, opts_json)           -> {"ok": true}  opts: {tid, qty, rounds, slots, decompose, keep_bonus, keep_level} (chạy nền)
    lohk_start/lohk_status/lohk_stop  -> Lò Hoàng Kim TS Legend (realm/lohk_api.py, kết nối riêng)
    soul_load/soul_bag/soul_start/...  -> Hồn TS Legend: túi hồn, ghép, khoá (realm/soul_api.py)
    pb_start/pb_status/pb_stop/pb_list -> phó bản đơn TS Legend: quét/đánh + mua lượt (realm/pb_api.py)
    ltk_start/ltk_status/ltk_stop/ltk_go/ltk_tabs -> 2K TS Legend: tập trung đội + leo tháp (realm/ltk_api.py)
    boss_start/boss_status/boss_stop/boss_done_today -> Boss / Ải / event TS Legend, ⏩ chạy lần lượt nhiều event (realm/boss_api.py)
    week_start/week_status/week_stop/week_go -> 📅 PB tuần thường (phòng) rồi liền PB tuần đặc biệt (realm/week_api.py)
    party_start/party_status/party_stop/party_go -> 👥 Tổ đội TS Legend: chỉ lập đội ở nhà Cửu Sỏi (realm/party_api.py)
    vpn_status/vpn_new_file/vpn_target -> chế độ 📡 Game thật (VPN chỉ đọc, realm/vpn_tap.py)
    lg_roster/lg_rules_set/lg_deploy/lg_live_set -> đội hình xuất trận + rule AUTO từng đơn vị TS Legend (realm/rules_api.py)
    inv_state/inv_icons/inv_equip/inv_apply -> 🎒 túi đồ + 👕 tủ đồ (thay bộ) TS Legend (realm/items_api.py)
Chạy được cả trên máy tính (test) nếu đã ``bootstrap.prepare``.
"""
from __future__ import annotations

import collections
import json
import logging
import os
import threading
import time

log = logging.getLogger("bot")

_SETTINGS = {
    "server": "ts_realm",
    "rules": {},
    "team_dungeon_level": 50,
    "max_losses": {"npc40": 3, "nhi_kieu": 3},
    "world_boss": {"use_tickets": True, "damage_goal": 5000000, "ticket_ids": [46629, 46614]},
}
_SESSIONS = {}
_LOCK = threading.Lock()
_INIT = {"done": False}
MAX_LINES = 600
LOG_FILE_MAX = 5 * 1024 * 1024


class _RingHandler(logging.Handler):
    """Gom log về từng phiên: dòng có ``[label]`` hoặc phát ra từ thread của phiên đó."""

    def emit(self, record):
        try:
            msg = self.format(record)
        except Exception:
            return
        tname = record.threadName or ""
        for s in list(_SESSIONS.values()):
            if s.owns(msg, tname):
                s.add_line(msg)


def _json(obj):
    return json.dumps(obj, ensure_ascii=False)


def init(runtime_dir, settings_json=None):
    """Gọi một lần khi app mở. Gắn luật đánh vào train_bot.combat."""
    if settings_json:
        try:
            _SETTINGS.update(json.loads(settings_json))
        except ValueError:
            pass
    _SETTINGS["runtime_dir"] = _SETTINGS["_runtime_dir"] = runtime_dir
    os.makedirs(runtime_dir, exist_ok=True)
    if not _INIT["done"]:
        from train_bot import combat
        from .combat_rules import install
        install(combat, _SETTINGS.get("rules"))
        h = _RingHandler()
        h.setFormatter(logging.Formatter("%(asctime)s %(message)s", "%H:%M:%S"))
        logging.getLogger("bot").addHandler(h)
        logging.getLogger("bot").setLevel(logging.INFO)
        _INIT["done"] = True
    return _json({"ok": True, "servers": servers()})


def servers():
    from train_bot import config
    from .realm_login import REALM_SERVERS
    return list(REALM_SERVERS) + sorted((getattr(config, "SERVERS", None) or {}).keys())


class Session:
    def __init__(self, tab):
        self.tab = str(tab)
        self.thread_prefix = "realm-%s" % self.tab
        self.label = None
        self.client = None
        self.state = "offline"      # offline | logging_in | online | running | error
        self.error = ""
        self.task = ""
        self.stop_event = threading.Event()
        self.worker = None
        self.lines = collections.deque(maxlen=MAX_LINES)
        self.total = 0
        self._llock = threading.Lock()
        self.view = None
        self.stage = None
        self.wb_settings = {}
        self.combine_info = None
        self.note = ""              # dòng nhật ký quan trọng gần nhất, hiện trên app

    def owns(self, msg, tname):
        """Dòng log thuộc phiên này: thread của phiên, hoặc có ``[user]`` / ``[tên nhân vật]``."""
        if tname.startswith(self.thread_prefix):
            return True
        names = {self.label, getattr(self.client, "_label", None), getattr(self.client, "char_name", None)}
        return any(n and ("[%s]" % n) in msg for n in names)

    def log_path(self):
        d = os.path.join(_SETTINGS.get("runtime_dir") or "runtime", "logs")
        return os.path.join(d, "tab_%s.log" % self.tab)

    NOTE_KEYS = ("2K", "Farm", "40 NPC", "Nhị Kiều", "Party", "party", "Xếp võ tướng", "▶", "■", "Boss TG", "Lỗi", "lỗi",
                 "Xong lượt chạy", "Đã bấm dừng")

    def add_line(self, line):
        with self._llock:
            self.lines.append(line)
            self.total += 1
            if any(k in line for k in self.NOTE_KEYS):
                self.note = line
            # Nhật ký đầy đủ chỉ ghi ra file (nút "Xuất nhật ký"), không hiện trên màn hình nữa.
            try:
                path = self.log_path()
                os.makedirs(os.path.dirname(path), exist_ok=True)
                if os.path.exists(path) and os.path.getsize(path) > LOG_FILE_MAX:
                    os.replace(path, path + ".1")
                with open(path, "a", encoding="utf-8") as f:
                    f.write(line + "\n")
            except OSError:
                pass

    def say(self, msg):
        self.add_line(time.strftime("%H:%M:%S ") + msg)

    # ---- đăng nhập ----
    def login(self, username, password, server):
        if self.state in ("logging_in", "running"):
            return {"ok": False, "error": "đang bận"}
        self.label = username
        self.cancel = threading.Event()
        cancel = self.cancel
        self.state, self.error = "logging_in", ""
        self.say("Đang đăng nhập %s (%s)..." % (username, server))

        def work():
            try:
                import train_bot
                from train_bot import config
                from .main import connect
                settings = dict(_SETTINGS, server=server)
                c = connect(train_bot, config, settings,
                            {"username": username, "password": password, "label": username,
                             "cancel": cancel})
                if cancel.is_set():
                    from .main import _drop
                    _drop(c)
                    return
                self.client = c
                try:
                    from .battle_view import BattleView
                    self.view = BattleView(c)
                except Exception as exc:          # bảng trạng thái hỏng không được chặn đăng nhập
                    self.view = None
                    self.say("Không bật được bảng trạng thái trận: %s" % exc)
                try:
                    from .battle_stage import BattleStage
                    self.stage = BattleStage(c)
                except Exception as exc:
                    self.stage = None
                    self.say("Không bật được sân đấu: %s" % exc)
                self.state = "online"
                self.say("Đã vào game: %s" % (getattr(self.client, "char_name", None) or username))
            except BaseException as exc:      # SystemExit từ connect/LoginGuard
                self.client = None
                if cancel.is_set():
                    return
                self.state, self.error = "error", str(exc)
                self.say("Đăng nhập lỗi: %s" % exc)

        threading.Thread(target=work, daemon=True, name=self.thread_prefix + "-login").start()
        return {"ok": True}

    def logout(self):
        was_logging_in = self.state == "logging_in"
        cancel = getattr(self, "cancel", None)
        if cancel is not None:
            cancel.set()          # dừng vòng đăng nhập / thử lại đang chạy
        self.stop()
        c, self.client = self.client, None
        if c is not None:
            try:
                c.running = False
                c.close()
            except Exception:
                pass
        self.view = None
        self.stage = None
        self.state, self.task = "offline", ""
        self.say("Đã huỷ đăng nhập" if was_logging_in else "Đã đăng xuất")
        return {"ok": True}

    # ---- chạy hoạt động ----
    def run(self, features, opts, party=None, on_end=None):
        if self.client is None or not self.client.running:
            return {"ok": False, "error": "chưa đăng nhập"}
        if self.worker is not None and self.worker.is_alive():
            return {"ok": False, "error": "đang chạy %s" % self.task}
        settings = json.loads(json.dumps(_SETTINGS))
        for k in ("world_boss", "max_losses"):
            if isinstance(opts.get(k), dict):
                settings.setdefault(k, {}).update(opts[k])
        if isinstance(opts.get("loadouts"), dict):   # đội hình 40 NPC / Nhị Kiều chọn trong app
            settings["loadouts"] = dict(opts["loadouts"])
        if isinstance(opts.get("tower2k"), dict):         # 2K: tên người ngoài, pet, số lần thua
            settings["tower2k"] = dict(opts["tower2k"])
        if isinstance(opts.get("farm"), dict):            # đi farm: map, bãi, ngưỡng ăn máu / mana (realm/farm.py)
            settings["farm"] = dict(opts["farm"])
        if "team_dungeon_level" in opts:
            settings["team_dungeon_level"] = int(opts["team_dungeon_level"])
        if isinstance(opts.get("pet_skills"), dict):     # skill mặc định từng võ tướng (app)
            prefs = {}
            for k, v in opts["pet_skills"].items():
                try:
                    if int(v):
                        prefs[int(k)] = int(v)
                except (TypeError, ValueError):
                    pass
            settings["pet_skills"] = prefs
            self.client._realm_pet_skill_pref = prefs
        self.wb_settings = dict(settings.get("world_boss") or {})
        self.stop_event = threading.Event()

        def work():
            from train_bot import config
            from .features import Runner
            self.state = "running"
            try:
                r = Runner(self.client, config, settings, self.stop_event, party=party)
                for name in features:
                    if self.stop_event.is_set():
                        break
                    self.task = name
                    r.run([name])
            except Exception as exc:
                self.say("Lỗi: %s" % exc)
            finally:
                self.task = ""
                self.state = "online" if (self.client is not None and self.client.running) else "offline"
                self.say("Xong lượt chạy")
                if on_end is not None:
                    on_end()

        self.worker = threading.Thread(target=work, daemon=True, name=self.thread_prefix + "-run")
        self.worker.start()
        return {"ok": True}

    # ---- hợp vật phẩm ----
    def bag_list(self):
        if self.client is None or not self.client.running:
            return {"ok": False, "error": "chưa đăng nhập"}
        from . import combine
        return {"ok": True, "items": combine.bag_list(self.client)}

    def combine(self, opts):
        if self.client is None or not self.client.running:
            return {"ok": False, "error": "chưa đăng nhập"}
        if self.worker is not None and self.worker.is_alive():
            return {"ok": False, "error": "đang chạy %s" % self.task}
        from . import combine
        tid, qty = int(opts.get("tid") or 0), int(opts.get("qty") or 0)
        rounds, n_slots = int(opts.get("rounds") or 0), int(opts.get("slots") or combine.MAX_SLOTS)
        err = None if tid else "chưa chọn vật phẩm"
        err = err or combine.check(self.client, tid, qty, n_slots)
        if err:
            return {"ok": False, "error": err}
        self.stop_event = threading.Event()
        self.combine_info = {"tid": tid, "done": 0, "rounds": rounds, "running": True}

        def progress(p):
            self.combine_info = dict(p, running=True)

        def work():
            self.state, self.task = "running", "combine"
            try:
                r = combine.run(self.client, tid, qty, rounds, self.stop_event, n_slots, progress=progress,
                                auto_decompose=bool(opts.get("decompose", True)),
                                keep_bonus=int(opts.get("keep_bonus", 27) or 0),
                                keep_level=int(opts.get("keep_level", 0) or 0))
                self.combine_info = dict(self.combine_info or {}, running=False, **r)
                self.say("Hợp vật phẩm: %s — %d lần" % (r.get("why"), r.get("done", 0)))
            except Exception as exc:
                self.combine_info = dict(self.combine_info or {}, running=False, why="lỗi: %s" % exc)
                self.say("Lỗi hợp vật phẩm: %s" % exc)
            finally:
                self.task = ""
                self.state = "online" if (self.client is not None and self.client.running) else "offline"

        self.worker = threading.Thread(target=work, daemon=True, name=self.thread_prefix + "-combine")
        self.worker.start()
        return {"ok": True}

    def stop(self):
        self.stop_event.set()
        c = self.client
        if c is not None:
            for fn in ("stop_npc40_loop", "stop_floor_crawl"):
                try:
                    getattr(c, fn)()
                except Exception:
                    pass
        if self.worker is not None and self.worker.is_alive():
            self.say("Đã bấm dừng — xong trận đang đánh thì dừng")
        return {"ok": True}

    def status(self):
        c = self.client
        if c is not None and not c.running and self.state in ("online", "running"):
            self.state = "offline"
            self.error = "mất kết nối"
        out = {"state": self.state, "error": self.error, "task": self.task, "user": self.label,
               "note": self.note}
        if c is not None:
            try:
                from . import party
                out["party"] = party.summary(c)
            except Exception:
                pass
            out.update(char=getattr(c, "char_name", None), map=getattr(c, "current_map", None),
                       boss=[getattr(c, "world_boss_count", None), getattr(c, "world_boss_max", None)])
            out["wb"] = self._wb_summary(c)
            if self.combine_info:
                out["combine"] = self.combine_info
            try:
                from .npc40_progress import floors_cleared
                out["npc40"] = {"floor": floors_cleared(c) or int(getattr(c, "_npc40_floor", 0) or 0),
                                "done": getattr(c, "_npc40_summary", None)}
            except Exception:
                pass
            tk = self._tower2k_summary(c)
            if tk:
                out["tower2k"] = tk
            try:
                from . import farm
                out["farm"] = farm.summary(c, running=self.worker is not None and self.worker.is_alive()
                                           and self.task == "farm")
            except Exception:
                pass
            try:
                from .loadout import loadout
                out["loadout"] = loadout(c)
            except Exception:
                pass
            if self.view is not None:
                try:
                    out["battle"] = self.view.snapshot()
                except Exception:
                    pass
        return out

    def _tower2k_summary(self, c):
        """Trạng thái 2K cho app: giai đoạn, tầng, thành viên, số võ tướng ra trận."""
        st = getattr(c, "_tower2k", None)
        if not st:
            return None
        from . import party, tower2k as tk
        out = {k: v for k, v in st.items() if k != "history"}
        out["history"] = list(st.get("history") or [])[-8:]
        size = (party.summary(c) or {}).get("size", 1)
        per = tk.pets_per_member(size)
        out["party_size"] = size
        out["pets_per"] = per
        out["running"] = bool(self.worker is not None and self.worker.is_alive() and self.task == "tower2k")
        n = tk.own_pets_in_battle(c) if getattr(c.state, "in_battle", False) else None
        if n is not None and n >= 0 and (getattr(c.state, "in_battle", False)):
            st["pets_seen"] = n
        out["pets_seen"] = st.get("pets_seen")
        out["carried"] = len(tk.carried_pets(c))
        return out

    def _wb_summary(self, c):
        """Dame boss hôm nay (bot tự cộng), mục tiêu, số vé đang có trong túi."""
        opts = dict(_SETTINGS.get("world_boss") or {})
        opts.update(self.wb_settings or {})
        ids = [int(x) for x in (opts.get("ticket_ids") or (46629, 46614))]
        tickets = {}
        for tid, cnt in list((getattr(c, "bag_slots", None) or {}).values()):
            if int(tid) in ids:
                tickets[int(tid)] = tickets.get(int(tid), 0) + int(cnt)
        today = None
        try:
            from .features import server_now
            from .world_boss import DamageLog
            runtime = _SETTINGS.get("_runtime_dir") or _SETTINGS.get("runtime_dir") or "runtime"
            dlog = DamageLog(os.path.join(runtime, "world_boss_damage.json"))
            from .world_boss import today_damage
            today = today_damage(c, dlog, getattr(c, "_username", None) or "acc",
                                 server_now(7).strftime("%Y-%m-%d"))
        except Exception:
            pass
        return {"today": today, "goal": int(opts.get("damage_goal") or 5000000),
                "tickets": sum(tickets.values()), "tickets_by_id": {str(k): v for k, v in tickets.items()}}

    def export_log(self):
        """Gom file nhật ký (cũ + mới) thành một file để app chép ra thư mục Download."""
        path = self.log_path()
        out = os.path.join(os.path.dirname(path), "export_tab_%s.log" % self.tab)
        try:
            with open(out, "w", encoding="utf-8") as w:
                for p in (path + ".1", path):
                    if os.path.exists(p):
                        with open(p, encoding="utf-8") as r:
                            w.write(r.read())
            return {"ok": True, "path": out, "name": "tsrealm_%s_%s.log" % (
                (self.label or "tab%s" % self.tab).split("@")[0], time.strftime("%Y%m%d_%H%M%S"))}
        except OSError as exc:
            return {"ok": False, "error": str(exc)}

    def logs(self, since):
        with self._llock:
            first = self.total - len(self.lines)
            start = max(int(since), first)
            lines = list(self.lines)[start - first:]
            return {"next": self.total, "lines": lines}


def _session(tab):
    with _LOCK:
        s = _SESSIONS.get(str(tab))
        if s is None:
            s = _SESSIONS[str(tab)] = Session(tab)
        return s


def login(tab, username, password, server):
    return _json(_session(tab).login(username, password, server))


def logout(tab):
    return _json(_session(tab).logout())


def close_tab(tab):
    s = _SESSIONS.pop(str(tab), None)
    if s is not None:
        s.logout()
    return _json({"ok": True})


def run(tab, features_json, opts_json="{}"):
    return _json(_session(tab).run(json.loads(features_json), json.loads(opts_json or "{}")))


PARTY_FEATURES = ("npc40", "nhi_kieu")


def run_party(leader_tab, member_tabs_json, features_json, opts_json="{}"):
    out = _run_party(leader_tab, member_tabs_json, features_json, opts_json)
    r = json.loads(out)
    if not r.get("ok"):
        _session(leader_tab).say("Party: không chạy được — %s" % r.get("error"))
    return out


def _run_party(leader_tab, member_tabs_json, features_json, opts_json="{}"):
    """Chạy 40 NPC / Nhị Kiều theo party: tab ``leader_tab`` làm đội trưởng (mở trận), các tab trong
    ``member_tabs_json`` (JSON list) đi theo. Mọi tab phải đang đăng nhập và rảnh."""
    features = [f for f in json.loads(features_json or "[]") if f in PARTY_FEATURES]
    opts = json.loads(opts_json or "{}")
    per_tab = opts.pop("_tabs", None) or {}       # đội hình riêng của từng tab thành viên
    if not features:
        return _json({"ok": False, "error": "party chỉ chạy 40 NPC / Nhị Kiều"})
    from .features import DEFAULT_WINDOWS, in_window
    wins = dict(DEFAULT_WINDOWS, **(_SETTINGS.get("windows") or {}))
    open_now = [f for f in features if in_window(wins.get(f))]
    if not open_now:
        return _json({"ok": False, "error": "Ngoài giờ: " + "; ".join(
            "%s %s–%s %s" % ({"npc40": "40 NPC", "nhi_kieu": "Nhị Kiều"}[f], (wins.get(f) or {}).get("start"),
                             (wins.get(f) or {}).get("end"), _days(wins.get(f))) for f in features)
            + ". Bấm 'Chỉ lập party' để thử lập đội trước."})
    lead = _session(leader_tab)
    mems = [_session(t) for t in json.loads(member_tabs_json or "[]") if str(t) != str(leader_tab)]
    for s in [lead] + mems:
        if s.client is None or not s.client.running:
            return _json({"ok": False, "error": "tab %s chưa đăng nhập" % s.tab})
        if s.worker is not None and s.worker.is_alive():
            return _json({"ok": False, "error": "tab %s đang chạy %s" % (s.tab, s.task)})
    if not mems:
        return _json({"ok": False, "error": "chưa chọn thành viên"})
    done = threading.Event()
    member_clients = [s.client for s in mems]
    for s in mems:
        r = s.run(features, per_tab.get(s.tab) or opts,
                  party={"role": "member", "leader": lead.client, "done": done})
        if not r.get("ok"):
            done.set()
            return _json(r)
    r = lead.run(features, opts, party={"role": "leader", "members": member_clients}, on_end=done.set)
    if not r.get("ok"):
        done.set()
    else:
        lead.say("Party: đội trưởng, %d thành viên (%s)" % (len(mems), ", ".join(s.label for s in mems)))
    return _json(r)


def tower2k(leader_tab, member_tabs_json="[]", opts_json="{}"):
    """Nút "Tập trung 2K": tab ``leader_tab`` vào tháp, mời các tab trong ``member_tabs_json`` + các tên
    người ngoài trong opts["tower2k"]["names"], đủ đội thì leo. Các tab thành viên tự vào tháp, nhận
    lời mời và đi theo."""
    opts = json.loads(opts_json or "{}")
    per_tab = opts.pop("_tabs", None) or {}
    lead = _session(leader_tab)
    mems = [_session(t) for t in json.loads(member_tabs_json or "[]") if str(t) != str(leader_tab)]
    for s in [lead] + mems:
        if s.client is None or not s.client.running:
            return _json({"ok": False, "error": "tab %s chưa đăng nhập" % s.tab})
        if s.worker is not None and s.worker.is_alive():
            return _json({"ok": False, "error": "tab %s đang chạy %s" % (s.tab, s.task)})
    names = [n for n in ((opts.get("tower2k") or {}).get("names") or []) if str(n or "").strip()]
    if len(mems) + len(names) > 4:
        return _json({"ok": False, "error": "party tối đa 5 người: bớt tab hoặc tên (đang %d + %d)"
                      % (len(mems), len(names))})
    if not mems:
        r = lead.run(["tower2k"], opts)
        if r.get("ok"):
            lead.say("2K: tập trung — mời %s" % (", ".join(names) or "không ai (đi một mình)"))
        return _json(r)
    done = threading.Event()
    member_opts = dict(opts)
    for s in mems:
        o = dict(per_tab.get(s.tab) or member_opts)
        o["tower2k"] = dict(opts.get("tower2k") or {}, names=[])
        r = s.run(["tower2k"], o, party={"role": "member", "leader": lead.client, "done": done})
        if not r.get("ok"):
            done.set()
            return _json(r)
    r = lead.run(["tower2k"], opts, party={"role": "leader", "members": [s.client for s in mems]},
                 on_end=done.set)
    if not r.get("ok"):
        done.set()
    else:
        lead.say("2K: tập trung — tab bot %s%s" % (", ".join(s.label or s.tab for s in mems),
                                                   (" + người ngoài " + ", ".join(names)) if names else ""))
    return _json(r)


def farm_maps():
    """Danh sách bãi quái cho mục Farm: {"ok", "maps": [{id, name, group, spots, lo, hi, soul}]} xếp theo cấp."""
    try:
        from . import farm_map
        return _json({"ok": True, "maps": farm_map.maps()})
    except Exception as exc:
        return _json({"ok": False, "error": str(exc)})


def tower2k_go(tab):
    """Đang tập trung 2K: không chờ thêm ai, chạy luôn với những người đã vào đội."""
    c = _session(tab).client
    ev = getattr(c, "_tower2k_go", None) if c is not None else None
    if ev is None:
        return _json({"ok": False, "error": "chưa bấm Tập trung 2K"})
    ev.set()
    return _json({"ok": True})


_DAY = ("T2", "T3", "T4", "T5", "T6", "T7", "CN")


def _days(win):
    d = (win or {}).get("days")
    return "(" + "/".join(_DAY[i] for i in d) + ")" if d else "(hằng ngày)"


def form_party(leader_tab, member_tabs_json):
    """Chỉ lập đội (không chạy hoạt động): đội trưởng mời các tab đang đứng cùng map. Chạy nền."""
    lead = _session(leader_tab)
    mems = [_session(t) for t in json.loads(member_tabs_json or "[]") if str(t) != str(leader_tab)]
    for s in [lead] + mems:
        if s.client is None or not s.client.running:
            return _json({"ok": False, "error": "tab %s chưa đăng nhập" % s.tab})
    if not mems:
        return _json({"ok": False, "error": "chưa chọn thành viên"})

    def work():
        from . import party
        try:
            joined, left = party.form(lead.client, [s.client for s in mems], say=lead.say)
            lead.say("Party: %d/%d người trong đội%s" % (len(joined) + 1, len(mems) + 1,
                                                       (" — chưa vào: %s (phải đứng cùng map với đội trưởng)"
                                                        % ", ".join(left)) if left else ""))
        except Exception as exc:
            lead.say("Party lỗi: %s" % exc)

    threading.Thread(target=work, daemon=True, name=lead.thread_prefix + "-party").start()
    return _json({"ok": True})


def realm_party_status():
    """TS Realm (khác ``party_status`` của 👥 Tổ đội TS Legend import bên dưới, trùng tên là bị đè). Danh sách tab đang đăng nhập (để app chọn đội trưởng / thành viên) và đội hiện tại."""
    from . import party
    with _LOCK:
        items = list(_SESSIONS.items())
    out = []
    for tab, s in items:
        c = s.client
        if c is None or not getattr(c, "running", False):
            continue
        out.append({"tab": tab, "user": s.label, "char": getattr(c, "char_name", None),
                    "map": getattr(c, "current_map", None), "busy": bool(s.worker and s.worker.is_alive()),
                    "leader": party._label_entity(c, getattr(c, "party_leader", None)),
                    "members": len(getattr(c, "party_members", None) or [])})
    return _json({"ok": True, "tabs": out})


def stop(tab):
    return _json(_session(tab).stop())


def status(tab):
    return _json(_session(tab).status())


def battle_stage(tab, since=0):
    """Tab Sân đấu: các ô trong trận + sự kiện mới hơn ``since`` (chỉ đọc)."""
    stage = getattr(_session(tab), "stage", None)
    if stage is None:
        return _json({"ok": False, "units": [], "events": [], "seq": 0, "active": False})
    return _json(stage.poll(since))


def export_log(tab):
    return _json(_session(tab).export_log())


def logs(tab, since=0):
    return _json(_session(tab).logs(since))


def bag_list(tab):
    return _json(_session(tab).bag_list())


def combine(tab, opts_json="{}"):
    return _json(_session(tab).combine(json.loads(opts_json or "{}")))


from .lohk_api import lohk_logout, lohk_prizes, lohk_start, lohk_status, lohk_stop, lohk_topup  # noqa: E402,F401  (tab Lật ô TS Legend)
from .soul_api import (soul_auto, soul_bag, soul_catalog, soul_draw, soul_export, soul_import, soul_load, soul_lock,  # noqa: E402,F401
                       soul_logout, soul_protect, soul_start, soul_status, soul_stop)  # (tab Hồn TS Legend)
from .pb_api import pb_list, pb_start, pb_status, pb_stop  # noqa: E402,F401  (tab PB đơn TS Legend)
from .ltk_api import ltk_go, ltk_start, ltk_status, ltk_stop, ltk_tabs  # noqa: E402,F401  (tab 2K TS Legend)
from .boss_api import boss_done_today, boss_start, boss_status, boss_stop  # noqa: E402,F401  (tab Boss / Ải TS Legend, ⏩ chạy lần lượt)
from .party_api import party_go, party_start, party_status, party_stop  # noqa: E402,F401  (tab 👥 Tổ đội TS Legend)
from .week_api import week_go, week_start, week_status, week_stop  # noqa: E402,F401  (tab 📅 PB tuần TS Legend)
from .daily_api import daily_claim, daily_start, daily_status, daily_stop  # noqa: E402,F401  (tab 📋 Daily TS Legend)
from .legend_gifts import gift_auto, gift_now, gift_status  # noqa: E402,F401  (🎁 quà bạn bè + thư, tab 📋 Daily)
from .event_schedule import event_schedule  # noqa: E402,F401  (📆 lịch hoạt động theo server TS Legend)
from .spin_api import spin_buy, spin_open, spin_prizes, spin_start, spin_status, spin_stop  # noqa: E402,F401  (🎡 Vòng Quay TS Legend)
from .rules_api import lg_deploy, lg_live_set, lg_roster, lg_rules_set  # noqa: E402,F401  (đội hình + rule AUTO TS Legend)
from .items_api import inv_apply, inv_equip, inv_icons, inv_state  # noqa: E402,F401  (🎒 Rương + 👕 Tủ đồ TS Legend)
from .vpn_tap import legend_export, vpn_auto, vpn_layout, vpn_new_file, vpn_overlay, vpn_setup_keys, vpn_status, vpn_tap_daily, vpn_target  # noqa: E402,F401  (chế độ 📡 Game thật · VPN)


def busy_count():
    return sum(1 for s in _SESSIONS.values() if s.state in ("online", "running", "logging_in"))
