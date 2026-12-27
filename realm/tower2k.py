"""2K (Nhị Kiều) theo đúng đường người chơi đi tay: tập trung đội ở đầu tháp rồi leo hết 32 tầng.

Lấy từ capture 29/11 15:03–16:09 (PCAPdroid, party 4 người, 12921 -> 12959 -> về 12061):

* Vào tháp: C:077-003 ``03 00 01 00`` (chọn sự kiện) -> 12921 Tháp Luyện -> cổng -> 12922 Thông Đạo.
  Ngay chỗ hiện ra ở 12922 người chơi mời đội (C:013-007 [entity]) rồi mới đi tiếp -> đây là điểm
  tập trung. Server chỉ cho mời người đang đứng cùng map và nhìn thấy nhau.
* Mỗi tầng: đi tới điểm (C:006-001) -> C:020-008 [idx] -> thoại -> đánh; xong 3 trận thì C:020-008
  [idx cổng] lên tầng. Đường đi + idx từng tầng nằm ở realm/tower2k_route.py (sinh từ capture).
* Tầng chốt 12934 / 12939 / 12949 / 12954 không có cổng: đánh boss xong nói chuyện NPC
  C:032-002 ``02 00 08`` + C:020-001 [npc u16] -> thoại -> server hỏi (resultType 6) -> C:020-009 [mã]
  -> sang tầng sau. 12959 (tầng cuối) cũng vậy nhưng NPC đưa cả đội về 12061 Cửa Thành (thế giới hiện đại).
* Không dùng pet: thu võ tướng đi theo (C:019-002) rồi cất từng ô vào xe ngựa C:015-010 [ô]
  (server trả lại S:015-008 bớt 1 con mỗi lần, ô không dồn lại).
* Đi party: 10 ô trận trừ số người = số ô võ tướng, chia đều, dư thì người đứng trước được thêm
  (party 3: 3/2/2, party 4: 2/2/1/1 — đếm từ roster trận S:011-005 của 2 capture).
"""
from __future__ import annotations

import logging
import math
import re
import struct
import threading
import time
import unicodedata

log = logging.getLogger("bot")

START_MAP = 12922          # điểm tập trung: vừa vào Thông Đạo
ENTRY_MAP = 12921          # Tháp Luyện (sảnh trước cổng)
EXIT_MAP = 12061           # Cửa Thành — NPC tầng cuối đưa về đây
PARTY_MAX = 5
FIELD_SLOTS = 10           # 2 hàng x 5 ô của phe mình
MAX_FAILS = 10
OPEN_TRIES = 3             # điểm chưa đánh mà không ra trận: làm lại tại chỗ từng này lần
OPEN_GAP = 3.0             # giây chờ giữa 2 lần
TEAM_WAIT = 15.0           # giây chờ cả đội hiện ở map mới sau khi qua cổng (capture: người chậm nhất ~2,7 s)
GATE_TIMEOUT = 25.0        # cổng bình thường mở sau 4-5 giây; 60 giây chỉ phí khi còn quái sót
STEP_LEN = 140             # client TS Realm đi ~140 đơn vị mỗi gói C:006-001
STEP_GAP = 0.45            # capture: một gói đi mỗi ~0.42 giây (0 = test, không chờ)
WALK_SPEED = 330.0         # đơn vị/giây, đo từ capture 29/11 (trung vị 332)
STEP_LEAD = 1.0            # chờ đúng thời gian đi hết đoạn (nhanh hơn người thật dễ bị server nghi)
INVITE_GAP = 6.0


# ---------------------------------------------------------------- tuyến đường
def route():
    from .tower2k_route import ROUTE
    return ROUTE


def tower_scenes():
    return {f["scene"] for f in route()} | {EXIT_MAP}


def climb_floors():
    """Các tầng phải leo (bỏ sảnh 12921: vào tháp do go_to_event của ts_bot lo)."""
    return [f for f in route() if f["scene"] != ENTRY_MAP]


def floor_no(scene):
    """(số tầng, tổng số tầng). 12922/12923 là khu vào = tầng 0; 12924 = tầng 1 như ts_bot."""
    floors = [f["scene"] for f in climb_floors() if f["scene"] > 12923]
    n = floors.index(scene) + 1 if scene in floors else 0
    return n, len(floors)


def scene_name(scene):
    try:
        from train_bot import config
        return config.scene_name(scene) or str(scene)
    except Exception:
        return str(scene)


def floor_label(scene):
    n, total = floor_no(scene)
    nm = scene_name(scene)
    return ("Tầng %d/%d · %s" % (n, total, nm)) if n else ("Khu vào · %s" % nm)


# ---------------------------------------------------------------- võ tướng khi đi party
def pets_per_member(n_players):
    """Số võ tướng mỗi người ra trận theo thứ tự trong đội (đội trưởng trước)."""
    n = max(1, min(PARTY_MAX, int(n_players or 1)))
    free = FIELD_SLOTS - n
    base, extra = divmod(free, n)
    return [base + (1 if i < extra else 0) for i in range(n)]


def own_pets_in_battle(client):
    """Số võ tướng của mình đang có trong trận (đếm theo master_id ở roster trận)."""
    tracker = getattr(client, "battle_tracker", None)
    me = bytes(getattr(client, "self_entity", b"") or b"")
    if tracker is None or not me:
        return None
    n = 0
    for u in list((getattr(tracker, "units", None) or {}).values()):
        if getattr(u, "role_kind", None) == 4 and bytes(getattr(u, "master_id", b"") or b"") == me:
            n += 1
    return n


def carried_pets(client):
    """[(ô, mã võ tướng)] đang mang theo (S:015-008, realm/pet_order.py)."""
    if getattr(client, "_realm_pet_count", None) == 0:
        return []
    return list(getattr(client, "_realm_pet_slots", None) or ())


def stash_all_pets(client, stop=None, say=None):
    """Cất hết võ tướng vào xe ngựa như capture: các ô khác trước, thu pet đi theo rồi cất nốt.
    Trả số con còn mang theo (0 = xong)."""
    say = say or log.info
    label = getattr(client, "_label", "")
    slots = carried_pets(client)
    if not slots:
        return 0
    if getattr(getattr(client, "state", None), "in_battle", False):
        client._wait_combat_clear(idle=2.0, cap=120.0)
    follow = int(getattr(client.state, "active_pet_id", 0) or 0)
    follow_slots = [s for s, p in slots if p == follow]
    order = [s for s, p in slots if p != follow]
    for s in order:
        if stop is not None and stop.is_set():
            break
        client.send(0x0F, b"\x0a\x00" + bytes([s & 0xFF]))
        time.sleep(0.6)
    if follow_slots and not (stop is not None and stop.is_set()):
        client.send(0x13, b"\x02\x00")          # C:019-002 thu võ tướng đi theo
        time.sleep(1.2)
        for s in follow_slots:
            client.send(0x0F, b"\x0a\x00" + bytes([s & 0xFF]))
            time.sleep(0.8)
    time.sleep(1.0)
    left = len(carried_pets(client))
    say("[%s] 2K: đã cất %d võ tướng vào xe ngựa%s" % (label, len(slots) - left,
                                                       (", còn %d con chưa cất được" % left) if left else ""))
    return left


def patch_client(cls):
    """Đếm số võ tướng mang theo kể cả khi = 0 (pet_order chỉ giữ danh sách khi có con)."""
    if getattr(cls, "_realm_tower2k_patched", False):
        return
    orig = cls._dispatch

    def _dispatch(self, opcode, pkt):
        try:
            if opcode == 0x0F and len(pkt) >= 10 and pkt[7:9] == b"\x08\x00":
                self._realm_pet_count = pkt[9]
                if pkt[9] == 0:
                    self._realm_pet_slots = []
        except Exception:
            pass
        ret = orig(self, opcode, pkt)
        if opcode == 0x14:
            try:
                _track_dialog(self, pkt)
            except Exception:
                pass
        if opcode == 0xE0 and len(pkt) >= 9 and pkt[7:9] == b"\x13\x00":
            self._tk_menu = (time.time(), bytes(pkt[7:]))      # menu NPC Bắc Đẩu Tinh Quân (S:224-019)
        if opcode == 0x03:
            try:
                _remember_appear(self, pkt)
            except Exception:
                pass
        return ret

    cls._dispatch = _dispatch
    cls._realm_tower2k_patched = True


def _track_dialog(client, pkt):
    """Ghi mốc thoại 0x14 khi đang trong tháp 2K.

    ``floor_crawl._fight_one`` biết điểm còn quái nhờ ``_last_dialog_evt`` đổi sau khi gửi
    0x14 ``08 00 idx``. ts_bot chỉ ghi mốc này khi ``in_team_dungeon()`` - bản trong app giờ đọc
    map thật và chỉ nhận 4 map PB đội (62002/62011-13) -> ở 129xx không bao giờ ghi -> bot tưởng
    điểm nào cũng hết quái, đi qua hết mà không đánh trận nào (log 29/11 18:00–18:10, kẹt tầng 15).
    Không sửa ``in_team_dungeon`` vì nó còn quyết định dịch chuyển / thoát PB."""
    if len(pkt) < 9 or getattr(client, "current_map", None) not in tower_scenes():
        return
    sub = bytes(pkt[7:9])
    trace = client.__dict__.setdefault("_tk_trace", [])
    trace.append((time.time(), bytes(pkt[7:31]).hex()))
    del trace[:-24]
    if sub in (b"\x01\x00", b"\x10\x00", b"\x0d\x00"):
        client._last_dialog_evt = time.time()
        if sub == b"\x01\x00" and len(pkt) >= 14:
            client._tk_page_type = pkt[13]          # loại trang thoại (5 = chờ cả đội vào trận boss)
            client._tk_page_at = time.time()
            client._tk_dialog_open = True
        elif sub == b"\x0d\x00":
            client._tk_dialog_open = False          # server đóng thoại
    elif sub == b"\x08\x00" and len(pkt) >= 10 and pkt[9] in (0x03, 0x04):
        client._genuine_end_seen = time.time()


def wait_team(client, scene, since, stop=None, timeout=TEAM_WAIT):
    """Sau khi qua cổng: chờ mọi thành viên trong đội hiện ở ``scene`` (S:003-000 PlayerAppear tới sau
    ``since``) rồi mới đi. Capture 29/11: tới map mới thì 2 người hiện sau ~1 s, người ngoài sau ~2,7 s.
    Đội trưởng đi trước một đoạn thì người vào sau phải chạy đuổi (người dùng báo 03/12).
    Trả danh sách tên còn thiếu khi hết giờ (rỗng = đủ)."""
    me = bytes(getattr(client, "self_entity", b"") or b"")
    want = [e for e in party_order(client) if e != me]
    if not want:
        return []
    t0 = time.time()
    while True:
        seen = getattr(client, "_tk_appear", None) or {}
        miss = [e for e in want if not (e in seen and seen[e][0] == scene and seen[e][1] >= since - 1.0)]
        if not miss or time.time() - t0 >= timeout or not client.running or (stop is not None and stop.is_set()):
            names = getattr(client, "_realm_names", None) or {}
            return [names.get(e) or e.hex()[:8] for e in miss]
        if int(getattr(client, "current_map", 0) or 0) != int(scene):
            return []
        time.sleep(0.25)


def dialog_trace(client, since):
    """Các gói 0x14 server gửi từ mốc ``since`` (để log biết vì sao điểm quái không ra trận)."""
    got = [("+%.1fs %s" % (t - since, h)) for t, h in list(getattr(client, "_tk_trace", None) or ()) if t >= since]
    return " | ".join(got) or "(không có gói 0x14 nào)"


BOSS_WAIT = 120.0          # giây chờ tối đa ở trang "chờ đồng đội" trước trận boss
BOSS_PRESS_GAP = 2.0
AFTER_WAIT = 60.0          # giây chờ tối đa để đóng thoại sau trận (animation hoá rồng...)


def close_dialog(client, stop=None, wait=AFTER_WAIT, gap=BOSS_PRESS_GAP, say=None):
    """Bấm 0x14 ``06 00`` tới khi server đóng thoại (S 0x14 ``0d 00``) hoặc vào trận.

    Capture 12939: thắng Long Thái Tử (bản người, idx 3) xong server mở trang thoại và chạy
    animation hoá rồng; người chơi đứng ~17 s mới bấm được trang tiếp -> ``0d 00`` đóng thoại,
    rồi mới đi tới idx 2 đánh bản rồng. ts_bot chỉ bấm thoại tổng kết tới khi im 1.5 s nên có thể
    bỏ đi lúc thoại vẫn mở -> gửi idx kế lúc thoại đang mở thì server lờ đi / đá ra.
    Trả True nếu thoại đã đóng."""
    t0 = time.time()
    told = False
    while (getattr(client, "_tk_dialog_open", False) and client.running
           and getattr(client, "current_map", None) in tower_scenes()):
        if client.state.in_battle or (stop is not None and stop.is_set()):
            return False
        if time.time() - t0 >= wait:
            log.info("2K: thoại sau trận vẫn mở sau %ds -> đi tiếp", int(wait))
            return False
        if not told and time.time() - t0 >= gap * 2:
            told = True
            log.info("2K: thoại sau trận còn mở (animation?) -> chờ rồi bấm tiếp")
            if say:
                say("Chờ thoại/animation sau trận")
        client.send(0x14, b"\x06\x00")
        time.sleep(gap)
    return True


def dialog_until_battle(client, cap_n=15, gap=0.7):
    """Thay ``client._dialog_until_battle`` khi leo tháp: bấm thoại tới khi vào trận.

    Trận boss (Long Thái Tử… - idx 2 ở 12934 / 12939 trong capture) có trang thoại loại 5
    (``01 00 | 00 00 00 | trang | 05 ...``): server chờ CẢ ĐỘI bấm đồng ý vào trận. Capture: người
    chơi đứng ở trang này 16 s (12934) và 30 s (12939) rồi mới sang trang sau -> vào trận.
    ts_bot chỉ bấm 15 lần (~13 s) rồi bỏ -> đồng đội vào trận hết còn bot đã bỏ đi, kẹt luôn
    (log 29/11 tối). Ở trang loại 5 thì bấm chậm (2 s/lần) và chờ tới ``BOSS_WAIT`` giây."""
    import random
    t0 = time.time()
    presses = 0
    while client.running:
        if client.state.in_battle or getattr(client, "_genuine_end_seen", 0) > t0:
            return True
        waiting = (getattr(client, "_tk_page_type", None) == 5
                   and getattr(client, "_tk_page_at", 0) >= t0 - 1
                   and time.time() - t0 < BOSS_WAIT)
        if not waiting and presses >= cap_n:
            break
        client.send(0x14, b"\x06\x00")
        presses += 1
        time.sleep(BOSS_PRESS_GAP if waiting else max(0.2, gap + random.uniform(-0.15, 0.4)))
    return bool(client.state.in_battle)


def parse_appear_name(pkt):
    """S:003-000 PlayerAppear -> (entity, tên, scene) hoặc None.

    TS Realm ghi tên bằng UTF-8: ``body[46]`` = số byte, ngay sau là tên (capture 29/11:
    ``08 56 c3 b4 20 4b e1 bb b5`` = "Vô Kỵ"). ts_bot đọc UTF-16LE nên ra chữ rác ("썖₴…") hoặc
    bỏ luôn -> mời theo tên không bao giờ thấy ai (lỗi app 29/11 17:41)."""
    if len(pkt) < 7 + 48 or pkt[6] != 0x03 or pkt[7:9] != b"\x00\x00":
        return None
    body = pkt[7:]
    n = body[46]
    if not 0 < n <= 64 or 47 + n > len(body):
        return None
    try:
        name = bytes(body[47:47 + n]).decode("utf-8")
    except UnicodeDecodeError:
        return None
    if not name.strip() or not name.isprintable():
        return None
    return bytes(body[2:10]), name, int.from_bytes(body[21:23], "little")


def _remember_appear(client, pkt):
    got = parse_appear_name(pkt)
    if got is None:
        return
    ent, name, scene = got
    client.__dict__.setdefault("_tk_appear", {})[ent] = (scene, time.time())
    seen = getattr(client, "_realm_names", None)
    if seen is None:
        seen = client._realm_names = {}
    seen[ent] = name
    remember = getattr(client, "_remember_entity_name", None)
    if remember is not None:
        remember(ent, name, "0x03", scene_id=scene, nearby=True)
    else:
        client.entity_names.setdefault(ent, set()).add(name)
    if ent == bytes(getattr(client, "self_entity", b"") or b"") and getattr(client, "char_name", None) != name:
        client.char_name = name            # ts_bot đọc UTF-16 -> tên mình cũng sai ("ጂ")


def own_side_dead(client):
    """Nhân vật (và võ tướng xuất trận nếu có) của mình đều 0 HP."""
    st = getattr(client, "state", None)
    ch = getattr(st, "char", None)
    if ch is None or not getattr(ch, "hp_max", 0):
        return False
    if getattr(ch, "hp", 1) > 0:
        return False
    pet = getattr(st, "pet", None)
    return not (pet is not None and getattr(pet, "hp_max", 0) and getattr(pet, "hp", 0) > 0)


def nearby_names(client, limit=6):
    """Tên người chơi bot đang thấy quanh map hiện tại (để gợi ý khi gõ sai tên)."""
    me = bytes(getattr(client, "self_entity", b"") or b"")
    out = {name for ent, name in list((getattr(client, "_realm_names", None) or {}).items())
           if bytes(ent) != me and _visible(client, bytes(ent))}
    return sorted(out)[:limit]


def install(client_module):
    cls = getattr(client_module, "GameClient", None)
    if cls is not None:
        patch_client(cls)


# ---------------------------------------------------------------- tập trung đội
def norm(name):
    return unicodedata.normalize("NFC", str(name or "").replace("\ufeff", "")).strip().casefold()


def find_entity(client, name):
    """Entity của người chơi tên ``name`` mà mình đã thấy quanh map (S:003-000 / S:039-009)."""
    want = norm(name)
    if not want:
        return None
    for ent, names in list((getattr(client, "entity_names", None) or {}).items()):
        if any(norm(n) == want for n in names):
            return bytes(ent)
    return None


def _party_entities(client):
    out = {bytes(e) for e in (getattr(client, "party_members", None) or []) if e}
    lead = getattr(client, "party_leader", None)
    if lead:
        out.add(bytes(lead))
    return out


def _visible(client, ent):
    try:
        ok, _why = client._entity_is_visible_on_current_scene(ent)
        return ok
    except Exception:
        return True


ORDER_WAIT = 40.0          # giây chờ người đang được mời đồng ý rồi mới mời người kế


def party_order(client):
    """Entity trong đội theo đúng thứ tự server gửi (đội trưởng đứng đầu)."""
    members = [bytes(e) for e in (getattr(client, "party_members", None) or []) if e]
    lead = getattr(client, "party_leader", None)
    if lead and bytes(lead) not in members:
        members.insert(0, bytes(lead))
    return members


class Gather:
    """Đội trưởng mời các tab bot + người ngoài (theo tên) tới khi đủ, hoặc bấm 'Chạy luôn'.

    Mời LẦN LƯỢT: vị trí trong đội = thứ tự vào đội, và người đứng trước được ra nhiều võ tướng
    hơn (capture 29/11: 2/2/1/1; đội trưởng cất pet thì người vào đầu tiên lên 3). Nên chỉ mời
    người kế khi người trước đã vào (hoặc chờ quá ``ORDER_WAIT`` giây). Ai chưa tới điểm tập
    trung / không thấy thì tạm bỏ qua, mời người sau để khỏi kẹt cả đội.
    ``bots_first``: tab bot trước rồi tới tên người ngoài (ô 1 -> 4); mặc định người ngoài trước."""

    def __init__(self, client, names=(), bots=(), say=None, bots_first=False):
        self.c = client
        self.names = [n.strip() for n in names if str(n or "").strip()]
        self.bots = list(bots)
        self.say = say or log.info
        self.bots_first = bool(bots_first)
        self._last = {}
        self._first = {}

    def _targets(self):
        """[(kind, tên, entity|None, mời được không, bot|None)] theo thứ tự muốn vào đội."""
        here = getattr(self.c, "current_map", None)
        bots, outs = [], []
        for b in self.bots:
            ent = bytes(getattr(b, "self_entity", b"") or b"") or None
            nm = getattr(b, "char_name", None) or getattr(b, "_label", "?")
            ok = bool(ent) and getattr(b, "running", False) and getattr(b, "current_map", None) == here
            bots.append(("bot", nm, ent, ok, b))
        for nm in self.names:
            ent = find_entity(self.c, nm)
            outs.append(("ngoài", nm, ent, ent is not None and _visible(self.c, ent), None))
        return bots + outs if self.bots_first else outs + bots

    def members(self):
        """[{name, kind, state, ok, pos}] theo thứ tự mời, để hiện trên app."""
        order = party_order(self.c)
        inside = set(order) | _party_entities(self.c)
        out = []
        for kind, nm, ent, ok, b in self._targets():
            pos = None
            if ent and ent in inside:
                pos = order.index(ent) + 1 if ent in order else None
                st = "đã vào đội" + (" · vị trí %d" % pos if pos else "")
            elif kind == "bot":
                if not getattr(b, "running", False):
                    st = "mất kết nối"
                elif not ok:
                    st = "đang tới điểm tập trung (map %s)" % getattr(b, "current_map", "?")
                else:
                    st = "đã mời, chờ vào" if ent in self._last else "chờ tới lượt mời"
            elif ent is None:
                st = "chưa thấy quanh đây (chưa tới điểm tập trung / sai tên)"
                near = nearby_names(self.c)
                if near:
                    st += " · bot đang thấy: " + ", ".join(near)
            elif not ok:
                st = "không đứng cùng map"
            else:
                st = "đã mời, chờ đồng ý" if ent in self._last else "chờ tới lượt mời"
            note = getattr(self.c, "invite_note", None)
            note = note(ent) if (note and ent and not st.startswith("đã vào đội")) else None
            if note:
                st += " · server báo: " + note
            out.append({"name": nm, "kind": kind, "state": st, "ok": st.startswith("đã vào đội"),
                        "pos": pos})
        return out

    def full(self):
        return all(m["ok"] for m in self.members())

    def tick(self):
        """Mời người kế tiếp theo thứ tự (mỗi lời mời cách ``INVITE_GAP`` giây)."""
        inside = _party_entities(self.c)
        now = time.time()
        for _kind, nm, ent, ok, _b in self._targets():
            if ent is not None and ent in inside:
                continue
            if not ok:
                continue                  # chưa tới / không thấy -> mời người sau, khỏi kẹt cả đội
            if len(inside) >= PARTY_MAX:
                break
            first = self._first.setdefault(ent, now)
            if now - self._last.get(ent, 0) >= INVITE_GAP:
                self._last[ent] = now
                self.say("2K: mời %s vào đội" % nm)
                self.c.invite_entity(ent)
                time.sleep(0.8)
            if now - first < ORDER_WAIT:
                break                     # chờ người này vào rồi mới mời người kế (giữ đúng vị trí)


# ---------------------------------------------------------------- đi đường / tương tác
def _active(client, stop):
    return client.running and not stop.is_set()


def nearest_step(steps, pos):
    """Leo tiếp giữa tầng: (bước, điểm k) có điểm đường gần chỗ đang đứng nhất -> đi từ đó, khỏi quay về đầu
    tầng. Hoà thì lấy bước sau (đường các bước nối nhau: cuối bước i = đầu bước i+1). Không biết vị trí -> (0, 0)."""
    if not pos:
        return 0, 0
    best, bi, bk = None, 0, 0
    for i, s in enumerate(steps):
        for k, p in enumerate(s.get("path") or ()):
            d = math.hypot(p[0] - pos[0], p[1] - pos[1])
            if best is None or d <= best:
                best, bi, bk = d, i, k
    return bi, bk


def resample(start, path, step=STEP_LEN):
    """Gộp đường đi thành các điểm cách đều ~``step`` dọc theo đường gấp khúc.

    Capture có nhiều điểm sát nhau (5–40 đơn vị, 102/477 gói) do người chơi đổi hướng; gửi
    từng điểm rồi chờ cố định 0.45 s thì nhân vật đi một mẩu rồi đứng -> bot đi khựng."""
    pts = [tuple(p) for p in (path or ())]
    if not pts:
        return []
    out, cur, acc = [], (tuple(start) if start else pts[0]), 0.0
    for nxt in pts:
        seg = math.hypot(nxt[0] - cur[0], nxt[1] - cur[1])
        while seg > 0 and acc + seg >= step:
            k = (step - acc) / seg
            cur = (cur[0] + (nxt[0] - cur[0]) * k, cur[1] + (nxt[1] - cur[1]) * k)
            out.append((int(round(cur[0])), int(round(cur[1]))))
            seg = math.hypot(nxt[0] - cur[0], nxt[1] - cur[1])
            acc = 0.0
        acc += seg
        cur = nxt
    end = (int(pts[-1][0]), int(pts[-1][1]))
    if not out or out[-1] != end:
        out.append(end)
    return out


def walk(client, path, stop):
    """Đi lại đường người chơi đã đi: điểm cách đều ~``STEP_LEN``, chờ đúng thời gian nhân vật
    đi hết đoạn (tốc độ đo từ capture ~330 đơn vị/giây) rồi gửi điểm kế -> đi liền, không khựng."""
    go = getattr(client, "tap_walk", None)      # TS Legend 2.7 (realm/tap_2k.py): đi bằng cần gạt trong game
    if go is not None:
        return go(path, stop)
    cur = getattr(client, "pos", None)
    m0 = getattr(client, "current_map", None)
    for px, py in resample(cur, path):
        if not _active(client, stop):
            return False
        if m0 is not None and getattr(client, "current_map", None) != m0:
            # đã sang tầng khác giữa đường (đi vào cổng): KHÔNG gửi tiếp điểm của tầng cũ — server dịch nhân vật
            # tới toạ độ đó trên tầng mới, xuyên tường (capture 2K Legend 12/12: (170,1610) -> (770,230), 1505px)
            return True
        if getattr(client.state, "in_battle", False):
            client._wait_combat_clear(idle=3.0, cap=300.0)
            cur = getattr(client, "pos", None) or cur
        d = math.hypot(px - cur[0], py - cur[1]) if cur else STEP_LEN
        client.move_to(px, py)
        cur = (px, py)
        time.sleep(max(0.08, d / WALK_SPEED * STEP_LEAD) if STEP_GAP else 0)
    time.sleep(0.25 if STEP_GAP else 0)
    return True


def talk_npc(client, npc, code, to, stop, timeout=45.0):
    """Nói chuyện NPC chuyển tầng: 032-002 + 020-001 [npc] -> bấm thoại -> 020-009 [code] -> đổi map."""
    go = getattr(client, "tap_npc", None)       # TS Legend 2.7 (realm/tap_2k.py)
    if go is not None:
        return go(npc, to, stop)
    start = client.current_map
    if getattr(client.state, "in_battle", False) or client.in_combat(idle_secs=1.5):
        client._wait_combat_clear(idle=3.0, cap=300.0)
    client._in_scene_gate = True
    client._gate_choice_pending = False
    answered = 0
    try:
        client.send(0x20, b"\x02\x00\x08")
        time.sleep(0.3)
        client.send(0x14, b"\x01\x00" + struct.pack("<H", int(npc)))
        t0 = time.time()
        last_press = time.time()
        while _active(client, stop) and time.time() - t0 < timeout:
            cm = client.current_map
            if cm is not None and cm != start:
                client.pos = None
                try:
                    client.scene_resume()
                except Exception:
                    pass
                return cm == to if to else True
            if getattr(client, "_gate_choice_pending", False):
                client._gate_choice_pending = False
                time.sleep(1.0)                 # người thật đọc câu hỏi ~2 giây rồi mới chọn
                client.send(0x14, b"\x09\x00" + bytes([int(code) & 0xFF]))
                answered += 1
                last_press = time.time()
                time.sleep(1.5)
                continue
            if getattr(client.state, "in_battle", False):
                client._wait_combat_clear(idle=3.0, cap=300.0)
                continue
            if getattr(client, "event_dang_mo", False):
                client.send(0x14, b"\x06\x00")
                last_press = time.time()
                time.sleep(0.6)
                continue
            if time.time() - last_press > 8.0 and answered == 0:
                return False                    # NPC không mở thoại (đứng xa / chưa đánh xong)
            time.sleep(0.3)
        return False
    finally:
        client._in_scene_gate = False


def enter_gate(client, step, stop):
    path = step.get("path") or []
    x, y = (path[-1] if path else (client.pos or (0, 0)))
    client._in_scene_gate = True
    try:
        return bool(client._enter_gate(int(x), int(y), int(step["idx"]), timeout=GATE_TIMEOUT,
                                       expected_map=step.get("to")))
    finally:
        client._in_scene_gate = False


ROUND_RE = re.compile(r"lượt\s*(\d+)\s*/\s*(\d+)\s*\(tầng\s*(\d+)\s*/\s*(\d+)", re.I)
RESET_NPC = 1                       # Bắc Đẩu Tinh Quân ở sảnh 12921 (capture 03/12 16:36)
RESET_PICK = bytes.fromhex("130001020201")   # C:224-019 chọn "Đi lại từ đầu" (đúng byte capture)


def round_state(client, since_seq=0):
    """(lượt, số lượt, tầng, số tầng) từ thông báo vào sảnh: "Bạn đang ở lượt 1/2 (tầng 33/33, ...".
    None nếu chưa thấy (đã đứng sẵn ở sảnh, không chọn sự kiện lại)."""
    for seq, _t, text in reversed(list(getattr(client, "realm_notices", None) or [])):
        if seq <= since_seq:
            break
        m = ROUND_RE.search(text or "")
        if m:
            return tuple(int(x) for x in m.groups())
    return None


def reset_round(client, stop=None, wait=6.0):
    """Nói chuyện NPC đầu cổng, chọn "Đi lại từ đầu" (dùng lượt 2). Capture 03/12 16:36:
    C:032-002 ``02 00 08`` + C:020-001 ``01 00 01 00`` -> S:224-019 menu (2 lựa chọn) -> C:224-019
    ``13 00 01 02 02 01`` -> thông báo "Đã sang lượt 2/2, tiến độ về tầng 1". True nếu đã sang lượt mới."""
    t0 = time.time()
    seq0 = int(getattr(client, "realm_notice_seq", 0) or 0)
    client.send(0x20, b"\x02\x00\x08")
    time.sleep(0.3)
    client.send(0x14, b"\x01\x00" + struct.pack("<H", RESET_NPC))
    while time.time() - t0 < wait and _active(client, stop):
        menu = getattr(client, "_tk_menu", None)
        if menu and menu[0] >= t0:
            break
        time.sleep(0.2)
    else:
        log.warning("2K: NPC đầu cổng không mở menu đi lại -> đi cổng như thường")
        return False
    if "Đi lại".encode("utf-8") not in menu[1]:
        log.warning("2K: menu NPC không có \"Đi lại từ đầu\" -> không chọn gì")
        return False
    time.sleep(1.0)                      # người thật đọc menu vài giây rồi mới bấm
    client.send(0xE0, RESET_PICK)
    t1 = time.time()
    while time.time() - t1 < 10.0 and _active(client, stop):
        said = [t for s, _, t in list(getattr(client, "realm_notices", None) or []) if s > seq0]
        if any("Đã sang lượt" in t for t in said):
            log.info("2K: đã reset sang lượt mới ở NPC đầu cổng")
            return True
        time.sleep(0.3)
    log.warning("2K: chọn \"Đi lại từ đầu\" mà không thấy server báo sang lượt mới")
    return False


def prepare_round(client, stop=None, since_seq=0):
    """Trước khi đi cổng: lượt đang đi đã leo hết thì reset ở NPC để đi lượt kế; hết lượt trong tuần thì
    trả lý do dừng (chuỗi). None = cứ đi cổng."""
    got = round_state(client, since_seq)
    if not got:
        return None
    rnd, rmax, floor, fmax = got
    if floor < fmax:
        log.info("2K: đang ở lượt %d/%d, tới tầng %d/%d -> đi tiếp lượt này", rnd, rmax, floor, fmax)
        return None
    if rnd >= rmax:
        return "đã đi hết %d/%d lượt 2K tuần này (tầng %d/%d)" % (rnd, rmax, floor, fmax)
    log.info("2K: lượt %d/%d đã leo hết %d/%d tầng -> reset ở NPC để đi lượt %d", rnd, rmax, floor, fmax, rnd + 1)
    if not reset_round(client, stop):
        return "lượt %d đã leo hết, reset ở NPC đầu cổng không được" % rnd
    return None


def enter_tower(client, stop=None, tries=2, since_seq=None):
    """Sảnh 12921 -> điểm tập trung 12922 theo đúng capture 29/11.

    ``go_to_event`` của ts_bot chỉ đưa tới sảnh: bản APK không có cổng 12921->12922 trong
    world_nav và events.json không có ``steps`` -> báo "CHUA TOI" ngay (log máy 29/11 17:26).
    Cổng này có đoạn phim: C 0x14 ``08 00 02 00`` -> S 0x14 01 (thoại) -> bấm 0x14 ``06 00``
    ~8 lần -> S 0x14 ``0d 00`` -> S 0x14 ``07 00`` -> đổi map. Đúng việc ``_event_gate`` làm;
    không dùng ``_enter_gate`` thường (gửi 0x14 04 giữa phim -> server kick)."""
    if getattr(client, "current_map", None) == START_MAP:
        return True
    if getattr(client, "current_map", None) != ENTRY_MAP:
        return False
    step = next(s for s in route()[0]["steps"] if s.get("to") == START_MAP)
    x, y = step["path"][-1]
    client._tk_round_why = None
    if since_seq is not None:
        why = prepare_round(client, stop, since_seq)
        if why:
            client._tk_round_why = why
            return False
    for _ in range(max(1, tries)):
        if not _active(client, stop):
            return False
        walk(client, step["path"], stop)
        gate = getattr(client, "_event_gate", None)
        try:
            if gate is not None:
                ok = gate(int(x), int(y), int(step["idx"]), START_MAP)
            else:
                ok = client._enter_gate(int(x), int(y), int(step["idx"]), timeout=60.0, expected_map=START_MAP)
        except Exception as exc:
            log.warning("2K: lỗi qua cổng vào tháp: %s", exc)
            ok = False
        if ok or client.current_map == START_MAP:
            fix_pos(client, ENTRY_MAP, stop)
            return True
        if client.current_map != ENTRY_MAP:
            return False
        time.sleep(2.0)
    return client.current_map == START_MAP


def fix_pos(client, prev_scene, stop, fallback=None):
    try:
        from train_bot import floor_crawl
        floor_crawl._fix_pos_after_gate(client, prev_scene, stop)
    except Exception:
        pass
    if client.pos is None and fallback:
        client.pos = tuple(fallback)


# ---------------------------------------------------------------- leo tháp
class Climb:
    """Leo từ tầng đang đứng tới hết tháp rồi về 12061. ``status`` là dict app đọc mỗi giây."""

    def __init__(self, client, stop, heal_party=None, max_fails=MAX_FAILS, status=None, say=None):
        self.c = client
        self.stop = stop
        self.heal = heal_party
        self.max_fails = max(1, int(max_fails or MAX_FAILS))
        self.st = status if status is not None else {}
        self.say = say or log.info
        self.st.setdefault("history", [])

    def _set(self, **kw):
        self.st.update(kw)
        self.st["at"] = time.time()

    def _floor_done(self, scene, t0, fights):
        h = self.st.setdefault("history", [])
        h.append({"scene": scene, "label": floor_label(scene), "fights": fights,
                  "secs": int(time.time() - t0)})
        del h[:-40]

    def _lost_check(self):
        m = getattr(self.c, "current_map", None)
        return m is not None and m not in tower_scenes()

    def _fight(self, step):
        """Đánh 1 điểm. ``_fight_one`` đoán thua bằng ``state.allies`` - ở TS Realm danh sách này
        rỗng sau trận ("party song 0/0" cả log 29/11) nên trận thua cũng ra "won". Đọc thêm HP
        nhân vật + võ tướng của mình NGAY trước lúc hồi máu: cả hai 0 HP = coi như thua."""
        seen = {}

        def heal():
            seen["dead"] = own_side_dead(self.c)
            if self.heal is not None:
                self.heal()
            else:
                self.c.heal_full(force=True)
        fight_one = getattr(self.c, "fight_one", None)      # TS Legend (realm/legend_tower2k.py) tự đánh trận
        if fight_one is not None:
            res = fight_one(int(step["idx"]), self.stop, heal, self._lost_check)
        else:
            from train_bot import floor_crawl
            res = floor_crawl._fight_one(self.c, int(step["idx"]), self.stop, heal, self._lost_check)
        if res is not None:
            close_dialog(self.c, self.stop, say=lambda t: self._set(state=t))
        if res == "won" and seen.get("dead"):
            log.info("2K: idx %d - nhân vật + võ tướng đều 0 HP sau trận -> tính là THUA", step["idx"])
            return "lost"
        return res

    def _open_fight(self, step, tries):
        """Đánh 1 điểm; không ra trận thì gửi lại chuỗi "đã vào map" (0x0c 01 + 0x14 06), đi lại điểm đó
        rồi bấm lại. Log 01/12: vừa lên tầng 4/7/8/10/11/15 điểm đầu hụt (điểm sau không mở vì điểm đầu
        chưa đánh), đi cổng hụt 71 giây rồi quay lại thì vào trận ngay. Gốc chưa rõ: tầng 11 không qua
        chuỗi cổng (0x0c 01) mà bấm lại vẫn được, nên có thể chỉ cần bấm lại."""
        c = self.c
        for n in range(1, max(1, tries) + 1):
            t0 = time.time()
            res = self._fight(step)
            if res is not None or not _active(c, self.stop):
                return res
            log.info("2K: map %s điểm idx %d không ra trận (lần %d/%d) gói 0x14: %s", c.current_map,
                     step["idx"], n, tries, dialog_trace(c, t0))
            if n >= tries or getattr(c.state, "in_battle", False):
                return None
            self._set(state="Điểm quái chưa mở — bấm lại %d/%d" % (n + 1, tries))
            time.sleep(OPEN_GAP if STEP_GAP else 0)
            if getattr(c.state, "in_battle", False):
                return None
            resume = getattr(c, "scene_resume", None)
            if resume is not None:
                resume()
            walk(c, (step.get("path") or [])[-2:], self.stop)
        return None

    def run(self):
        c = self.c
        self._fresh = False            # tầng này do chính lượt chạy này leo lên (chưa ai đánh điểm nào)
        floors = climb_floors()
        by_scene = {f["scene"]: f for f in floors}
        c.flee_mode = False
        c.state.quest_mode = True
        c._team_dungeon_until = time.time() + 3600
        c._dialog_until_battle = lambda cap_n=15, gap=0.7: dialog_until_battle(c, cap_n, gap)
        why = "dừng"
        try:
            while _active(c, self.stop):
                scene = int(c.current_map or 0)
                if scene == EXIT_MAP and self.st.get("floor_no"):
                    why = "xong"
                    break
                f = by_scene.get(scene)
                if f is None:
                    why = "đang ở map %s, không phải tầng 2K" % scene
                    break
                c._team_dungeon_until = time.time() + 3600
                res = self._do_floor(f)
                if res == "final":
                    why = "xong"
                    self._stay = True
                    break
                if res != "next":
                    why = res
                    break
                self._fresh = True
                self._arrived = time.time()
                if c.current_map == EXIT_MAP:
                    why = "xong"
                    break
        finally:
            c.state.quest_mode = False
            c._team_dungeon_until = 0.0
            c.__dict__.pop("_dialog_until_battle", None)
            if not c.running:
                why = "mất kết nối"
        done = why == "xong"
        fin = "đã mở Nam / Bắc Đẩu Tinh Quân, đứng tại chỗ" if getattr(self, "_stay", False) \
            else "đã về %s" % scene_name(EXIT_MAP)
        self._set(phase="done" if done else "stopped", why=why,
                  state=("✅ Xong 2K, %s" % fin) if done else ("Dừng: %s" % why))
        self.say("2K: %s" % (("XONG — %s" % fin) if done else ("dừng — %s" % why)))
        return done, why

    def _do_floor(self, f):
        c = self.c
        scene = f["scene"]
        steps = f["steps"]
        fights_total = sum(1 for s in steps if s["act"] == "fight")
        n, total = floor_no(scene)
        t0 = time.time()
        won = 0
        self._set(phase="run", scene=scene, floor_no=n, floors=total, name=scene_name(scene),
                  label=floor_label(scene), fights=fights_total, won=0, fails=0, max_fails=self.max_fails,
                  state="Đang leo")
        self.say("2K: %s (%d) — %d trận" % (floor_label(scene), scene, fights_total))
        fails = 0
        redo = 0                 # lần đánh lại vì "điểm sau không mở" (không reset khi thắng)
        last_won = None
        fresh = bool(getattr(self, "_fresh", False))
        if fresh and getattr(self, "_arrived", None):
            self._set(state="Chờ cả đội qua cổng")
            late = wait_team(c, scene, self._arrived, self.stop)
            if late:
                log.info("2K: %s chờ %ds vẫn chưa thấy %s ở map mới -> đi tiếp", floor_label(scene),
                         int(TEAM_WAIT), ", ".join(late))
        beaten = set()           # idx đã thắng trên tầng này
        early = 0                # lần quay lại vì chưa đánh đủ mà đã tới cổng
        i = 0
        cut = {}                 # bước -> đi từ điểm thứ k của đường (leo tiếp giữa tầng)
        if not fresh and self.st.get("resume"):     # bấm chạy khi đã đứng giữa tầng (không phải vừa vào tháp)
            self.st["resume"] = False
            i, k = nearest_step(steps, getattr(c, "pos", None))
            if i or k:
                cut[i] = k
                self.say("2K: %s leo tiếp từ chỗ đang đứng -> đi thẳng tới %s, không quay về đầu tầng"
                         % (floor_label(scene), ("trận idx %d" % steps[i]["idx"]) if steps[i]["act"] == "fight"
                            else "cổng lên tầng"))
        while i < len(steps):
            if not _active(c, self.stop):
                return "đã bấm dừng" if self.stop.is_set() else "mất kết nối"
            step = steps[i]
            act = step["act"]
            if act == "fight":
                self._set(state="Đi tới trận %d/%d" % (won + 1, fights_total))
                walk(c, (step.get("path") or [])[cut.pop(i, 0):], self.stop)
                self._set(state="⚔ Đánh trận %d/%d" % (won + 1, fights_total))
                need = fresh and step["idx"] not in beaten
                # chỉ điểm ĐẦU của tầng mới thử nhiều lần: nó không mở thì điểm sau cũng vậy
                tries = OPEN_TRIES if need and not beaten and not any(x["act"] == "fight" for x in steps[:i]) else 1
                res = self._open_fight(step, tries)
                if res == "lost":
                    fails += 1
                    self._set(fails=fails, state="Thua trận %d/%d — thử lại %d/%d"
                              % (won + 1, fights_total, fails, self.max_fails))
                    self.say("2K: %s thua trận (idx %d) — lần %d/%d" % (floor_label(scene), step["idx"],
                                                                      fails, self.max_fails))
                    if self._lost_check():
                        return "bị đưa ra khỏi tháp"
                    if fails >= self.max_fails:
                        self._set(state="Thua %d lần ở %s — đứng tại chỗ" % (fails, floor_label(scene)))
                        return "thua %d lần liền ở %s, đứng tại chỗ" % (fails, floor_label(scene))
                    if self.heal is not None:
                        self.heal()
                    time.sleep(3)
                    continue                     # đánh lại đúng trận này
                if res == "won":
                    won += 1
                    fails = 0
                    last_won = i
                    beaten.add(step["idx"])
                    self._set(won=won, fails=0)
                elif res is None:
                    prev = steps[i - 1] if i > 0 else None
                    if prev is not None and prev["act"] == "fight" and last_won == i - 1:
                        # Quái theo thứ tự: điểm sau không mở = điểm trước chưa chết thật (thua
                        # mà không biết) -> quay lại đánh điểm trước, khỏi đi tới cổng rồi mới biết.
                        redo += 1
                        won = max(0, won - 1)
                        beaten.discard(prev["idx"])
                        last_won = None
                        self._set(won=won, fails=redo, state="Trận trước chưa qua — đánh lại %d/%d"
                                  % (redo, self.max_fails))
                        self.say("2K: %s idx %d chưa mở -> idx %d trước đó chưa thắng thật, đánh lại (%d/%d)"
                                 % (floor_label(scene), step["idx"], prev["idx"], redo, self.max_fails))
                        if redo >= self.max_fails:
                            self._set(state="Thua %d lần ở %s — đứng tại chỗ" % (redo, floor_label(scene)))
                            return "thua %d lần liền ở %s, đứng tại chỗ" % (redo, floor_label(scene))
                        if self.heal is not None:
                            self.heal()
                        i -= 1
                        continue
                    log.info("2K: %s điểm idx %d không ra trận (server không mở thoại) -> bỏ qua",
                             floor_label(scene), step["idx"])
                i += 1
                continue
            # gate / npc: sang tầng sau
            to = step.get("to")
            if fresh and fights_total and not beaten and early < 2:
                early += 1
                self.say("2K: %s chưa đánh được trận nào -> quay lại điểm đầu, không ra cổng (%d/2)"
                         % (floor_label(scene), early))
                i, last_won = 0, None
                time.sleep(OPEN_GAP if STEP_GAP else 0)
                continue
            fin = getattr(c, "finish_last_floor", None)
            if to == EXIT_MAP and fin is not None:
                # TS Legend: tầng cuối không nhờ NPC đưa về thành — mở thoại boss cho hiện Nam / Bắc Đẩu Tinh
                # Quân (nhận quà) rồi đứng tại chỗ
                self._set(state="Mở thoại boss tầng cuối (Nam / Bắc Đẩu Tinh Quân)")
                ok = fin(steps, beaten)
                self._floor_done(scene, t0, won)
                return "final" if ok else "đánh xong boss tầng cuối nhưng không mở được thoại boss"
            self._set(state="Lên tầng sau" if to != EXIT_MAP else "Về %s" % scene_name(EXIT_MAP))
            walk(c, (step.get("path") or [])[cut.pop(i, 0):], self.stop)
            if c.current_map != scene:
                break
            ok = enter_gate(c, step, self.stop) if act == "gate" else talk_npc(
                c, step["npc"], step.get("code", 30), to, self.stop)
            if ok or (c.current_map not in (None, scene)):
                nxt = next((g for g in route() if g["scene"] == c.current_map), None)
                first = (nxt["steps"][0].get("path") or [None])[0] if nxt and nxt["steps"] else None
                fix_pos(c, scene, self.stop, fallback=first)
                self._floor_done(scene, t0, won)
                return "next"
            fails += 1
            self._set(fails=fails, state="Không qua được tầng — thử lại %d/%d" % (fails, self.max_fails))
            self.say("2K: %s không qua được (%s) — lần %d/%d, đánh lại các điểm còn sót"
                     % (floor_label(scene), act, fails, self.max_fails))
            if fails >= self.max_fails:
                return "kẹt ở %s %d lần, đứng tại chỗ" % (floor_label(scene), fails)
            i, last_won = 0, None                                # còn quái sót -> đi lại cả tầng (trận đã đánh tự bỏ qua)
            time.sleep(2)
        if c.current_map != scene and c.current_map is not None:
            self._floor_done(scene, t0, won)
            return "next"
        return "hết bước ở %s mà chưa lên tầng" % floor_label(scene)
