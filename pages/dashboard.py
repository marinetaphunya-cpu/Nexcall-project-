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
AUDIO_URL = "https://raw.githubusercontent.com/marinetaphunya-cpu/Nexcall-project-/main/alert.mp3"


def run_parent_loop_audio(should_play: bool, trigger_key: str):
    """
    ฝังตัวเล่นเสียงไว้ที่หน้าหลัก (window.parent) เพื่อไม่ให้ถูกลบทิ้งตอน st.rerun()
    ซ่อนตัวเล่นทั้งหมด (ไม่โชว์แถบเสียงบนหน้าจอ) เล่นวนซ้ำ (loop) จนกว่า should_play == False
    """
    play_js_bool = "true" if should_play else "false"
    html_code = f"""
    <div id="sync-{trigger_key}" style="display:none;"></div>
    <script>
    (function() {{
        const shouldPlay = {play_js_bool};
        const audioSrc = "{AUDIO_URL}";
        const targetWin = window.parent || window;
        const targetDoc = targetWin.document;

        let player = targetDoc.getElementById("nexcall-parent-audio");
        if (!player) {{
            player = targetDoc.createElement("audio");
            player.id = "nexcall-parent-audio";
            player.src = audioSrc;
            player.loop = true;
            player.playsInline = true;
            player.preload = "auto";
            player.style.display = "none";
            targetDoc.body.appendChild(player);
        }}

        if (player.src !== audioSrc) {{
            player.src = audioSrc;
        }}
        player.loop = true;

        if (shouldPlay) {{
            if (player.paused) {{
                const p = player.play();
                if (p !== undefined) {{
                    p.catch(function(err) {{
                        console.log("Safari blocked autoplay:", err);
                    }});
                }}
            }}
        }} else {{
            if (!player.paused) {{
                player.pause();
            }}
            player.currentTime = 0;
        }}
    }})();
    </script>
    """
    components.html(html_code, height=0, width=0)


# --- เชื่อมต่อ Firebase ---
if not firebase_admin._apps:
    try:
        key_dict = json.loads(st.secrets["FIREBASE"])
    except Exception:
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
if "prev_unacked_count" not in st.session_state:
    st.session_state["prev_unacked_count"] = 0

col_title, col_sound = st.columns([3, 1])
with col_title:
    st.title("🏥 ศูนย์บัญชาการพยาบาล - NexCall Dashboard")
with col_sound:
    st.write("")
    if not st.session_state["sound_enabled"]:
        if st.button("🔇 กดเปิดเสียงแจ้งเตือน", type="primary", use_container_width=True):
            st.session_state["sound_enabled"] = True
            st.rerun()
    else:
        if st.button("🔊 เปิดเสียงอยู่ (ปิดเสียง)", use_container_width=True):
            st.session_state["sound_enabled"] = False
            st.rerun()

if not st.session_state["sound_enabled"]:
    st.info("💡 แนะนำ: กดปุ่ม **'กดเปิดเสียงแจ้งเตือน'** มุมขวาบน 1 ครั้งตอนเริ่มเวร เพื่อให้ระบบพร้อมแจ้งเตือนเมื่อมีคนไข้เรียก")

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

unacked_count = len(unacked_docs)
has_unacked = unacked_count > 0
new_case_arrived = unacked_count > st.session_state["prev_unacked_count"]
st.session_state["prev_unacked_count"] = unacked_count

should_play_sound = bool(st.session_state["sound_enabled"] and has_unacked)

if has_unacked:
    st.markdown("""
        <style>
            .stApp {
                background-color: #ffebee;
            }
        </style>
    """, unsafe_allow_html=True)

    if new_case_arrived:
        st.error(f"🆕🚨 มีข้อความเรียกใหม่เข้ามา {unacked_count} รายการ! กรุณาตรวจสอบและกดรับทราบ")
    else:
        st.warning(f"🚨 มีคนไข้รอรับทราบ {unacked_count} รายการ! โปรดตรวจสอบและกดปุ่มรับทราบด้านล่าง")

# ซิงก์เสียงบนหน้าหลัก (ซ่อนแถบเสียง 100% และเล่นวนซ้ำจนกว่าจะกดรับทราบ)
audio_signature = f"{int(should_play_sound)}_{unacked_count}_{int(time.time() // 5)}"
run_parent_loop_audio(should_play_sound, audio_signature)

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
