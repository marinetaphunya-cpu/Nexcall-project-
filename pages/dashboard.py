import streamlit as st
import streamlit.components.v1 as components
import firebase_admin
from firebase_admin import credentials, firestore
import json
import time
import base64
import pandas as pd
from datetime import timedelta

MAX_BED = 20
AUDIO_FILE = "alert.mp3"


@st.cache_data
def get_audio_base64(file_path: str):
    with open(file_path, "rb") as f:
        return base64.b64encode(f.read()).decode("utf-8")


def render_loop_audio(should_play: bool, force_play_nonce: int):
    if not should_play:
        return

    try:
        audio_b64 = get_audio_base64(AUDIO_FILE)
    except FileNotFoundError:
        st.caption(f"⚠️ ไม่พบไฟล์ {AUDIO_FILE} ในโฟลเดอร์หลักของโปรเจกต์")
        return

    html_code = f"""
    <div id="nexcall-audio-box-{force_play_nonce}" style="margin: 4px 0;">
        <audio id="nexcall-player" src="data:audio/mp3;base64,{audio_b64}" loop playsinline autoplay controls style="height: 32px; width: 100%; max-width: 320px;"></audio>
    </div>
    <script>
    (function() {{
        const player = document.getElementById("nexcall-player");
        if (player) {{
            player.loop = true;
            const promise = player.play();
            if (promise !== undefined) {{
                promise.catch(() => {{}});
            }}
        }}
    }})();
    </script>
    """
    components.html(html_code, height=44)


if not firebase_admin._apps:
    try:
        key_dict = json.loads(st.secrets["FIREBASE"])
    except Exception:
        key_dict = st.secrets["FIREBASE"]

    cred = credentials.Certificate(dict(key_dict))
    firebase_admin.initialize_app(cred)

db = firestore.client()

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

if "sound_enabled" not in st.session_state:
    st.session_state["sound_enabled"] = False
if "audio_nonce" not in st.session_state:
    st.session_state["audio_nonce"] = 0

col_title, col_sound = st.columns([3, 1])
with col_title:
    st.title("🏥 ศูนย์บัญชาการพยาบาล - NexCall Dashboard")
with col_sound:
    st.write("")
    if not st.session_state["sound_enabled"]:
        if st.button("🔇 กดเปิดเสียงแจ้งเตือน", type="primary", use_container_width=True):
            st.session_state["sound_enabled"] = True
            st.session_state["audio_nonce"] += 1
            st.rerun()
    else:
        if st.button("🔊 เปิดเสียงอยู่ (ปิดเสียง)", use_container_width=True):
            st.session_state["sound_enabled"] = False
            st.rerun()
        if st.button("▶️ เล่นเสียงเตือนตอนนี้", use_container_width=True):
            st.session_state["audio_nonce"] += 1
            st.rerun()

if not st.session_state["sound_enabled"]:
    st.info("💡 กรุณากดปุ่ม **'กดเปิดเสียงแจ้งเตือน'** 1 ครั้งเพื่อให้ระบบเล่นเสียงเมื่อมีคนไข้เรียก")

calls_ref = db.collection("nurse_calls").order_by("timestamp", direction=firestore.Query.DESCENDING).limit(20)
docs_snapshot = list(calls_ref.stream())

calls = []
unacked_docs = []

for doc in docs_snapshot:
    item = doc.to_dict()
    item["_doc_id"] = doc.id
    calls.append(item)

    status_val = str(item.get("status", "")).strip().lower()
    is_acked = item.get("acknowledged", False) is True

    if status_val == "waiting" and not is_acked:
        unacked_docs.append(item)

has_unacked = len(unacked_docs) > 0
should_play_sound = bool(st.session_state["sound_enabled"] and has_unacked)

if has_unacked:
    st.markdown("""
        <style>
            .stApp {
                background-color: #ffebee;
            }
        </style>
    """, unsafe_allow_html=True)
    st.warning("🚨 มีคนไข้เรียกพยาบาล! โปรดตรวจสอบและกดปุ่มรับทราบด้านล่าง")
    render_loop_audio(should_play_sound, st.session_state["audio_nonce"])

if calls:
    if has_unacked:
        st.subheader("🔔 รายการรอรับทราบ (กดรับทราบเพื่อหยุดเสียง)")
        for pending in unacked_docs:
            bed_name = pending.get("bed_id") or pending.get("patient_name") or "คนไข้"
            patient_name = pending.get("patient_name", "")
            msg_detail = pending.get("message") or "เรียกพยาบาล"
            urgency = pending.get("urgency", "")

            label_text = (
                f"**{bed_name}** ({patient_name}) [{urgency}] : {msg_detail}"
                if patient_name and patient_name != bed_name
                else f"**{bed_name}** [{urgency}] : {msg_detail}"
            )

            c1, c2 = st.columns([3, 1])
            with c1:
                st.error(label_text)
            with c2:
                if st.button("✅ รับทราบ", key=f"ack_{pending['_doc_id']}", type="primary", use_container_width=True):
                    db.collection("nurse_calls").document(pending["_doc_id"]).update({
                        "acknowledged": True,
                        "status": "acknowledged"
                    })
                    st.rerun()

    df = pd.DataFrame(calls)

    if "_doc_id" in df.columns:
        df = df.drop(columns=["_doc_id"])

    if "timestamp" in df.columns:
        df["timestamp"] = pd.to_datetime(df["timestamp"]) + timedelta(hours=7)
        df["timestamp"] = df["timestamp"].dt.strftime("%d/%m/%Y %H:%M:%S")

    def highlight_replied(row):
        status_val = str(row.get("status", "")).strip().lower()
        is_acked = row.get("acknowledged", False) is True

        if status_val == "waiting" and not is_acked:
            return ["background-color: #fce4ec"] * len(row)
        elif status_val == "acknowledged" or is_acked:
            return ["background-color: #fff9c4"] * len(row)
        else:
            return ["background-color: #e1bee7"] * len(row)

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
    pending_ref = (
        db.collection("nurse_calls")
        .where("bed_id", "==", target_bed_str)
        .order_by("timestamp", direction=firestore.Query.DESCENDING)
        .limit(1)
    )

    docs = list(pending_ref.stream())
    if docs:
        doc = docs[0]
        db.collection("nurse_calls").document(doc.id).update({
            "reply_message": reply_text,
            "acknowledged": True,
            "status": "replied"
        })
        st.success(f"ตอบกลับ {target_bed_str} เรียบร้อยแล้วค่ะ!")
        st.rerun()
    else:
        st.warning(f"ไม่พบรายการของ {target_bed_str} ค่ะ")

if st.button("🔁 อัปเดตข้อมูล"):
    st.rerun()

time.sleep(5)
st.rerun()
