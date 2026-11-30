#!/usr/bin/env python3
"""
กำมือ / แบมือ Inspire FTP ทั้งสองข้าง (ใช้ตอนเก็บหุ่นยนต์)

ต้องเปิด driver มือไว้ก่อน:
    cd ~/inspire_hand_ws/inspire_hand_sdk/example && python3 Headless_driver_double.py

ตัวอย่าง:
    python3 hand_fist.py                 # กำมือ (ค่าเริ่มต้น)
    python3 hand_fist.py --open          # แบมือ
    python3 hand_fist.py --duration 3    # กำช้าลง

ลำดับมอเตอร์ angle_set: [ก้อย, นาง, กลาง, ชี้, งอนิ้วโป้ง, หมุนนิ้วโป้ง]
ค่า 0 = งอ/กำ, 1000 = เหยียด/แบ
"""
import argparse
import time

from unitree_sdk2py.core.channel import ChannelPublisher, ChannelSubscriber, ChannelFactoryInitialize
from inspire_sdkpy import inspire_dds, inspire_hand_defaut

TOPIC_CMD = {"l": "rt/inspire_hand/ctrl/l", "r": "rt/inspire_hand/ctrl/r"}
TOPIC_STATE = {"l": "rt/inspire_hand/state/l", "r": "rt/inspire_hand/state/r"}

OPEN = [1000, 1000, 1000, 1000, 1000, 1000]
# กำนิ้วทั้งสี่ก่อน (นิ้วโป้งยังเหยียด) แล้วค่อยพับนิ้วโป้งทับ — ตามลำดับใน dds_publish.py ของผู้ผลิต
FIST_STAGE1 = [0, 0, 0, 0, 1000, 1000]
FIST_STAGE2 = [0, 0, 0, 0, 0, 1000]

RATE_HZ = 50


def read_state(subs, timeout=2.0):
    """อ่านมุมปัจจุบันของแต่ละมือ ถ้าอ่านไม่ได้คืน None"""
    state = {}
    t0 = time.time()
    while time.time() - t0 < timeout and len(state) < len(subs):
        for side, sub in subs.items():
            if side in state:
                continue
            msg = sub.Read(0.2)  # Read() แบบไม่ใส่ timeout จะค้างรอไปเรื่อย ๆ
            if msg is not None and len(msg.angle_act) == 6:
                state[side] = [int(a) for a in msg.angle_act]
    return state


def send(pubs, targets):
    for side, pub in pubs.items():
        cmd = inspire_hand_defaut.get_inspire_hand_ctrl()
        cmd.angle_set = [int(v) for v in targets[side]]
        cmd.mode = 0b0001  # angle control
        pub.Write(cmd)


def ramp(pubs, start, goal, duration):
    """ค่อย ๆ ไล่มุมจาก start ไป goal ในเวลา duration วินาที"""
    steps = max(1, int(duration * RATE_HZ))
    for i in range(1, steps + 1):
        a = i / steps
        targets = {s: [round(p + (goal[k] - p) * a) for k, p in enumerate(start[s])] for s in pubs}
        send(pubs, targets)
        time.sleep(1.0 / RATE_HZ)
    return {s: list(goal) for s in pubs}


def main():
    ap = argparse.ArgumentParser(description="กำ/แบ มือ Inspire FTP")
    ap.add_argument("--open", action="store_true", help="แบมือแทนการกำ")
    ap.add_argument("--side", choices=["both", "l", "r"], default="both", help="เลือกมือ")
    ap.add_argument("--duration", type=float, default=1.5, help="เวลาแต่ละช่วง (วินาที)")
    ap.add_argument("--network-interface", default="enp109s0", help="interface DDS (ใส่ none = default)")
    args = ap.parse_args()

    if args.network_interface.lower() == "none":
        ChannelFactoryInitialize(0)
    else:
        ChannelFactoryInitialize(0, args.network_interface)

    sides = ["l", "r"] if args.side == "both" else [args.side]
    pubs, subs = {}, {}
    for s in sides:
        pubs[s] = ChannelPublisher(TOPIC_CMD[s], inspire_dds.inspire_hand_ctrl)
        pubs[s].Init()
        subs[s] = ChannelSubscriber(TOPIC_STATE[s], inspire_dds.inspire_hand_state)
        subs[s].Init()

    state = read_state(subs)
    for s in sides:
        if s not in state:
            print(f"⚠️  ไม่ได้รับ state มือ {s} (driver เปิดอยู่ไหม?) — จะเริ่มจากท่าแบมือ")
            state[s] = list(OPEN)
    print("มุมปัจจุบัน:", state)

    if args.open:
        print("✋ กำลังแบมือ...")
        # ยกนิ้วโป้งออกก่อน แล้วค่อยเหยียดนิ้วอื่น (กลับลำดับของการกำ)
        state = ramp(pubs, state, FIST_STAGE1, args.duration)
        ramp(pubs, state, OPEN, args.duration)
    else:
        print("✊ กำลังกำมือ...")
        state = ramp(pubs, state, FIST_STAGE1, args.duration)
        ramp(pubs, state, FIST_STAGE2, args.duration)

    time.sleep(0.5)
    print("มุมสุดท้าย:", read_state(subs, timeout=1.0))
    print("เสร็จแล้ว ✅")


if __name__ == "__main__":
    main()
