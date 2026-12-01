import streamlit as st
import streamlit.components.v1 as components
import firebase_admin
from firebase_admin import credentials, firestore
import json
import time
import pandas as pd
from datetime import timedelta

# --- ตั้งค่าจำนวนเตียงสูงสุด (ต้องตรงกับฝั่งแอปคนไข้ app.py) ---
MAX_BED = 20

# --- ฟังก์ชันเล่นเสียงแจ้งเตือน (ติ๊ง-หน่อง 2 ชุดติดกัน) ---
def play_alert_sound(sound_enabled: bool):
    # เปลี่ยนสีพื้นหลังของหน้า Dashboard ทั้งหน้าให้เป็นสีแดงอ่อนๆ เมื่อมีเคสค้าง
    st.markdown("""
        <style>
            .stApp {
                background-color: #ffebee;
            }
        </style>
    """, unsafe_allow_html=True)
    st.warning("🚨 มีคนไข้เรียกพยาบาล! โปรดตรวจสอบและกดปุ่มรับทราบด้านล่าง")

    if sound_enabled:
        # ใช้ timestamp ปัจจุบันเพื่อให้ Streamlit รันสคริปต์เสียงใหม่ทุกรอบที่ยังค้างอยู่
        unique_tick = int(time.time() * 1000)
        sound_js = f"""
        <div id="ping-{unique_tick}"></div>
        <script>
        (function() {{
            const AudioCtx = window.AudioContext || window.webkitAudioContext;
            if (!AudioCtx) return;
            const ctx = new AudioCtx();
            if (ctx.state === 'suspended') {{
                ctx.resume().catch(() => {{}});
            }}

            function playTone(freq, startTime, duration) {{
                const osc = ctx.createOscillator();
                const gain = ctx.createGain();
                osc.type = 'sine';
                osc.frequency.setValueAtTime(freq, startTime);

                gain.gain.setValueAtTime(0.001, startTime);
                gain.gain.exponentialRampToValueAtTime(0.5, startTime + 0.02);
                gain.gain.exponentialRampToValueAtTime(0.001, startTime + duration);

                osc.connect(gain);
                gain.connect(ctx.destination);
                osc.start(startTime);
                osc.stop(startTime + duration + 0.02);
            }}

            const now = ctx.currentTime + 0.05;

            // ชุดที่ 1: ติ๊ง - หน่อง
            playTone(880, now, 0.22);
            playTone(659.25, now + 0.22, 0.35);

            // เว้นจังหวะสั้นๆ แล้วต่อชุดที่ 2: ติ๊ง - หน่อง
            const secondStart = now + 0.85;
            playTone(880, secondStart, 0.22);
            playTone(659.25, secondStart + 0.22, 0.35);
        }})();
        </script>
        """
        components.html(sound_js, height=0, width=0)


# --- เชื่อมต่อ Firebase ---
if not firebase_admin._apps:
    try:
        key_dict = json.loads(st.secrets["FIREBASE"])
    except:
        key_dict = st.secrets["FIREBASE"]

    cred = credentials.Certificate(dict(key_dict))
    firebase_admin.initialize_app(cred)

db = firestore.client()

# --- ระบบล็อกอินพยาบาล ---
if "nurse_logged_in" not in st.session_state:
    st.session_state["nurse_logged_in"] = False

if not st.session_state["nurse_logged_in"]:
    st.title("🔐 เข้าสู่ระบบสำหรับพยาบาล")
    password = st.text_input("รหัสผ่าน:", type="password")
    if st.button("เข้าสู่ระบบ"):
        if password == "Idealist49":
            st.session_state["nurse_logged_in"] = True
            st.rerun()
        else:
            st.error("รหัสผ่านไม่ถูกต้อง!")
    st.stop()

# --- Dashboard พยาบาล ---
if "sound_enabled" not in st.session_state:
    st.session_state["sound_enabled"] = False

col_title, col_sound = st.columns([3, 1])
with col_title:
    st.title("🏥 ศูนย์บัญชาการพยาบาล - NexCall Dashboard")
with col_sound:
    st.write("")  # จัดระยะให้ปุ่มตรงกับหัวข้อ
    if not st.session_state["sound_enabled"]:
        if st.button("🔇 กดเปิดเสียงแจ้งเตือน", type="primary", use_container_width=True):
            st.session_state["sound_enabled"] = True
            st.rerun()
    else:
        if st.button("🔊 เปิดเสียงอยู่ (ปิดเสียง)", use_container_width=True):
            st.session_state["sound_enabled"] = False
            st.rerun()

if not st.session_state["sound_enabled"]:
    st.info("💡 แนะนำ: กรุณากดปุ่ม **'กดเปิดเสียงแจ้งเตือน'** มุมขวาบน 1 ครั้งเพื่อให้ระบบส่งเสียงติ๊ง-หน่องเมื่อมีคนไข้เรียก")

# ดึงข้อมูลพร้อมเก็บ Document ID ไว้ใช้กดรับทราบ
calls_ref = db.collection('nurse_calls').order_by("timestamp", direction=firestore.Query.DESCENDING).limit(20)
docs_snapshot = list(calls_ref.stream())

calls = []
unacked_docs = []  # เก็บรายการที่ยังไม่รับทราบและยังไม่ตอบกลับ

for doc in docs_snapshot:
    item = doc.to_dict()
    item["_doc_id"] = doc.id
    calls.append(item)

    reply_val = str(item.get("reply_message", "")).strip().lower()
    is_unreplied = (item.get("reply_message") is None) or (reply_val in ["", "none", "nan"])
    is_acked = item.get("acknowledged", False) is True

    # ถ้ายังไม่ตอบกลับ และยังไม่กดรับทราบ -> ถือว่าต้องส่งเสียงเตือน
    if is_unreplied and not is_acked:
        unacked_docs.append(item)

if calls:
    # ตรวจสอบว่ามีเคสที่ยังไม่รับทราบหรือไม่ (ถ้ามี -> เปลี่ยนจอแดง + เล่นเสียงติ๊งหน่อง)
    if len(unacked_docs) > 0:
        play_alert_sound(st.session_state["sound_enabled"])

        # --- ส่วนปุ่มกดรับทราบด่วน (กดปุ๊บเสียงหยุดปั๊บ) ---
        st.subheader("🔔 รายการรอรับทราบ (กดรับทราบเพื่อหยุดเสียง)")
        for pending in unacked_docs:
            bed_name = pending.get("bed_id", "ไม่ระบุเตียง")
            msg_detail = pending.get("message") or pending.get("request") or pending.get("need") or "เรียกพยาบาล"
            c1, c2 = st.columns([3, 1])
            with c1:
                st.error(f"**{bed_name}** : {msg_detail}")
            with c2:
                if st.button(f"✅ รับทราบ ({bed_name})", key=f"ack_{pending['_doc_id']}", type="primary", use_container_width=True):
                    db.collection('nurse_calls').document(pending["_doc_id"]).update({
                        "acknowledged": True
                    })
                    st.rerun()

    df = pd.DataFrame(calls)

    # ซ่อนคอลัมน์ _doc_id ไม่ให้รกตาราง
    if '_doc_id' in df.columns:
        df = df.drop(columns=['_doc_id'])

    # จัดการเวลา
    if 'timestamp' in df.columns:
        df['timestamp'] = pd.to_datetime(df['timestamp']) + timedelta(hours=7)
        df['timestamp'] = df['timestamp'].dt.strftime('%d/%m/%Y %H:%M:%S')

    def highlight_replied(row):
        val = row.get('reply_message')
        val_str = str(val).strip()
        is_acked = row.get('acknowledged', False) is True
        if val_str == "" or val_str.lower() == "none" or val_str.lower() == "nan":
            if is_acked:
                return ['background-color: #fff9c4'] * len(row)  # สีเหลืองอ่อน = รับทราบแล้ว รอตอบกลับ
            return ['background-color: #fce4ec'] * len(row)      # สีชมพู = ยังไม่รับทราบ
        else:
            return ['background-color: #e1bee7'] * len(row)      # สีม่วงอ่อน = ตอบกลับแล้ว

    st.subheader("สถานะเตียงในวอร์ด (ล่าสุด)")
    st.dataframe(df.style.apply(highlight_replied, axis=1), use_container_width=True)
else:
    st.info("ยังไม่มีคำขอเข้ามาในระบบ")

st.divider()
st.subheader("💬 ระบบตอบกลับคนไข้")
target_bed = st.number_input("ระบุเลขเตียง (ใส่เลข):", min_value=1, max_value=MAX_BED, step=1)
reply_text = st.text_input("พิมพ์ข้อความตอบกลับ:")

if st.button("ส่งข้อความ"):
    target_bed_str = f"เตียง{target_bed}"
    pending_ref = db.collection('nurse_calls')\
                    .where("bed_id", "==", target_bed_str)\
                    .order_by("timestamp", direction=firestore.Query.DESCENDING)\
                    .limit(1)

    docs = list(pending_ref.stream())
    if docs:
        doc = docs[0]
        if doc.to_dict().get("reply_message") is None:
            db.collection('nurse_calls').document(doc.id).update({
                "reply_message": reply_text,
                "acknowledged": True
            })
            st.success(f"ตอบกลับ {target_bed_str} เรียบร้อยแล้วค่ะ!")
            st.rerun()
        else:
            st.warning(f"{target_bed_str} ได้รับการตอบกลับไปแล้วค่ะ")
    else:
        st.warning(f"ไม่พบรายการของ {target_bed_str} ค่ะ")

if st.button('🔁 อัปเดตข้อมูล'):
    st.rerun()

time.sleep(5)
st.rerun()
