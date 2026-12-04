import streamlit as st
import streamlit.components.v1 as components
import firebase_admin
from firebase_admin import credentials, firestore
import json
import time
import io
import base64
import pandas as pd
from datetime import timedelta
from gtts import gTTS

# --- ตั้งค่าจำนวนเตียงสูงสุด (ต้องตรงกับฝั่งแอปคนไข้ app.py) ---
MAX_BED = 20
AUDIO_URL = "https://raw.githubusercontent.com/marinetaphunya-cpu/Nexcall-project-/main/alert.mp3"


@st.cache_data(show_spinner=False, ttl=3600)
def generate_thai_tts_data_uri(text: str) -> str:
    """แปลงข้อความภาษาไทยเป็นข้อมูล MP3 (Data URI) ในหน่วยความจำโดยไม่ต้องเก็บไฟล์ใน Firebase"""
    if not text or not text.strip():
        return ""
    tts = gTTS(text=text.strip(), lang="th", slow=False)
    mp3_fp = io.BytesIO()
    tts.write_to_fp(mp3_fp)
    mp3_fp.seek(0)
    b64_str = base64.b64encode(mp3_fp.read()).decode("utf-8")
    return f"data:audio/mp3;base64,{b64_str}"


def play_chime_and_tts_mp3(should_play: bool, tts_data_uri: str, trigger_key: str, repeat_times: int = 2):
    """
    ใช้ <audio> บนหน้าหลัก (window.parent) ตัวเดียวกับที่เล่น alert.mp3 ผ่านบน iPad
    ลำดับต่อ 1 รอบ: เล่น alert.mp3 2 ครั้ง -> เล่นเสียงอ่านภาษาไทย (MP3) 1 ครั้ง
    วนซ้ำครบ repeat_times (2 รอบ) และหยุดทันทีเมื่อกดรับทราบหรือ should_play == False
    """
    play_js_bool = "true" if should_play else "false"
    safe_tts_uri = json.dumps(tts_data_uri)
    safe_key = json.dumps(trigger_key, ensure_ascii=False)

    html_code = f"""
    <div id="nexcall-audio-bridge" style="display:none;"></div>
    <script>
    (function() {{
        const shouldPlay = {play_js_bool};
        const chimeSrc = "{AUDIO_URL}";
        const ttsSrc = {safe_tts_uri};
        const currentKey = {safe_key};
        const maxRepeats = {repeat_times};

        const targetWin = window.parent || window;
        const targetDoc = targetWin.document;

        function clearTimers() {{
            if (targetWin.__nexcallTimers && Array.isArray(targetWin.__nexcallTimers)) {{
                targetWin.__nexcallTimers.forEach(function(t) {{
                    clearTimeout(t);
                }});
            }}
            targetWin.__nexcallTimers = [];
        }}

        function scheduleTimer(fn, delayMs) {{
            const id = setTimeout(fn, delayMs);
            targetWin.__nexcallTimers.push(id);
            return id;
        }}

        function stopAllAlerts() {{
            targetWin.__nexcallAlertActive = false;
            targetWin.__nexcallCurrentKey = "";
            clearTimers();

            const existingAudio = targetDoc.getElementById("nexcall-chime-audio");
            if (existingAudio) {{
                existingAudio.onended = null;
                existingAudio.onerror = null;
                existingAudio.pause();
                existingAudio.currentTime = 0;
            }}
        }}

        if (!shouldPlay || !ttsSrc) {{
            stopAllAlerts();
            return;
        }}

        // ถ้ากำลังเล่นรายการเดิมอยู่แล้ว ไม่ต้องเริ่มใหม่ซ้ำ
        if (targetWin.__nexcallAlertActive && targetWin.__nexcallCurrentKey === currentKey) {{
            return;
        }}

        stopAllAlerts();
        targetWin.__nexcallAlertActive = true;
        targetWin.__nexcallCurrentKey = currentKey;

        let audio = targetDoc.getElementById("nexcall-chime-audio");
        if (!audio) {{
            audio = targetDoc.createElement("audio");
            audio.id = "nexcall-chime-audio";
            audio.preload = "auto";
            audio.playsInline = true;
            audio.style.display = "none";
            targetDoc.body.appendChild(audio);
        }}

        function playSingleSource(srcUrl, onDone) {{
            if (!targetWin.__nexcallAlertActive || !srcUrl) {{
                onDone();
                return;
            }}

            audio.onended = null;
            audio.onerror = null;
            audio.pause();
            audio.src = srcUrl;
            audio.currentTime = 0;

            let finished = false;
            function doneOnce() {{
                if (!finished) {{
                    finished = true;
                    audio.onended = null;
                    audio.onerror = null;
                    onDone();
                }}
            }}

            audio.onended = doneOnce;
            audio.onerror = doneOnce;

            const p = audio.play();
            if (p !== undefined) {{
                p.catch(function(err) {{
                    console.log("Audio play error:", err);
                    doneOnce();
                }});
            }}
        }}

        function runCycle(currentRound) {{
            if (!targetWin.__nexcallAlertActive || currentRound > maxRepeats) {{
                stopAllAlerts();
                return;
            }}

            // 1. ดังติ๊งต่อง ครั้งที่ 1
            playSingleSource(chimeSrc, function() {{
                if (!targetWin.__nexcallAlertActive) return;

                scheduleTimer(function() {{
                    if (!targetWin.__nexcallAlertActive) return;

                    // 2. ดังติ๊งต่อง ครั้งที่ 2
                    playSingleSource(chimeSrc, function() {{
                        if (!targetWin.__nexcallAlertActive) return;

                        scheduleTimer(function() {{
                            if (!targetWin.__nexcallAlertActive) return;

                            // 3. เล่นเสียงอ่านภาษาไทย (ชื่อเตียง + ข้อความ)
                            playSingleSource(ttsSrc, function() {{
                                if (!targetWin.__nexcallAlertActive) return;

                                if (currentRound < maxRepeats) {{
                                    scheduleTimer(function() {{
                                        runCycle(currentRound + 1);
                                    }}, 700);
                                }} else {{
                                    stopAllAlerts();
                                }}
                            }});
                        }}, 250);
                    }});
                }}, 250);
            }});
        }}

        runCycle(1);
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
if "auto_refresh" not in st.session_state:
    st.session_state["auto_refresh"] = True
if "show_stats" not in st.session_state:
    st.session_state["show_stats"] = False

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
            play_chime_and_tts_mp3(False, "", "muted", repeat_times=2)
            st.rerun()

if not st.session_state["sound_enabled"]:
    st.info("💡 แนะนำ: กดปุ่ม **'กดเปิดเสียงแจ้งเตือน'** มุมขวาบน 1 ครั้งตอนเริ่มเวร เพื่อให้ระบบพร้อมแจ้งเตือนเมื่อมีคนไข้เรียก")

calls_ref = db.collection("nurse_calls").order_by("timestamp", direction=firestore.Query.DESCENDING).limit(200)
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

# เล่นเสียงติ๊งต่อง 2 ครั้ง -> ตามด้วยเสียงอ่านภาษาไทย MP3 วนซ้ำ 2 รอบ
if should_play_sound and unacked_docs:
    latest_pending = unacked_docs[0]
    bed_name = str(latest_pending.get("bed_id") or latest_pending.get("patient_name") or "ไม่ระบุเตียง").strip()
    msg_detail = str(latest_pending.get("message") or "เรียกพยาบาล").strip()
    announcement_text = f"{bed_name} {msg_detail}"
    alert_key = f"{latest_pending['_doc_id']}_{bed_name}_{msg_detail}"

    try:
        tts_uri = generate_thai_tts_data_uri(announcement_text)
    except Exception as e:
        st.warning(f"ไม่สามารถสร้างเสียงอ่านได้ชั่วคราว: {e}")
        tts_uri = ""

    play_chime_and_tts_mp3(True, tts_uri, alert_key, repeat_times=2)
else:
    play_chime_and_tts_mp3(False, "", "stop_alert", repeat_times=2)

df_export = pd.DataFrame()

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
                    play_chime_and_tts_mp3(False, "", f"acked_{pending['_doc_id']}", repeat_times=2)
                    st.rerun()

    df_raw = pd.DataFrame(calls)
    df_export = df_raw.drop(columns=["_doc_id"], errors="ignore").copy()

    if "timestamp" in df_export.columns:
        df_export["timestamp_thai"] = pd.to_datetime(df_export["timestamp"]) + timedelta(hours=7)
        df_export["timestamp_str"] = df_export["timestamp_thai"].dt.strftime("%d/%m/%Y %H:%M:%S")
    else:
        df_export["timestamp_str"] = ""

    df_display = df_export.drop(columns=["timestamp", "timestamp_thai"], errors="ignore").head(20).copy()
    if "timestamp_str" in df_display.columns:
        df_display["timestamp"] = df_display.pop("timestamp_str")

    def highlight_replied(row):
        status_val = str(row.get("status", "")).strip().lower()
        is_acked = row.get("acknowledged", False) is True

        if status_val == "waiting" and not is_acked:
            return ["background-color: #fce4ec"] * len(row)
        elif status_val == "acknowledged" or is_acked:
            return ["background-color: #fff9c4"] * len(row)
        else:
            return ["background-color: #e1bee7"] * len(row)

    st.subheader("สถานะเตียงในวอร์ด (20 รายการล่าสุด)")
    st.dataframe(df_display.style.apply(highlight_replied, axis=1), use_container_width=True)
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
        play_chime_and_tts_mp3(False, "", f"replied_{doc.id}", repeat_times=2)
        st.success(f"ตอบกลับ {target_bed_str} เรียบร้อยแล้วค่ะ!")
        st.rerun()
    else:
        st.warning(f"ไม่พบรายการของ {target_bed_str} ค่ะ")

# --- แสดงส่วนสถิติเฉพาะเมื่อกดปุ่ม "ดูสถิติ" ---
if st.session_state["show_stats"] and not df_export.empty:
    st.divider()
    st.subheader("📊 สรุปสถิติความต้องการผู้ป่วย (สำหรับติดตามและนำเสนอผลงาน)")

    total_calls = len(df_export)
    top_need = (
        df_export["message"].fillna("ไม่ระบุ").astype(str).mode()[0]
        if "message" in df_export.columns and not df_export.empty
        else "-"
    )
    top_bed = (
        df_export["bed_id"].fillna("ไม่ระบุ").astype(str).mode()[0]
        if "bed_id" in df_export.columns and not df_export.empty
        else "-"
    )
    acked_ratio = (
        round(((total_calls - unacked_count) / total_calls) * 100, 1)
        if total_calls > 0
        else 0.0
    )

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("จำนวนการเรียกทั้งหมด", f"{total_calls} ครั้ง")
    m2.metric("ความต้องการที่พบบ่อยสุด", top_need)
    m3.metric("เตียงที่เรียกบ่อยสุด", top_bed)
    m4.metric("อัตราการรับทราบ/ตอบกลับ", f"{acked_ratio}%")

    g1, g2 = st.columns(2)
    with g1:
        st.markdown("**สัดส่วนความต้องการของผู้ป่วย**")
        if "message" in df_export.columns:
            need_counts = df_export["message"].fillna("ไม่ระบุ").astype(str).value_counts()
            st.bar_chart(need_counts)

    with g2:
        st.markdown("**สัดส่วนระดับความเร่งด่วน (Triage)**")
        if "urgency" in df_export.columns:
            urgency_counts = df_export["urgency"].fillna("ไม่ระบุ").astype(str).value_counts()
            st.bar_chart(urgency_counts)

    csv_data = df_export.drop(columns=["timestamp", "timestamp_thai"], errors="ignore").to_csv(index=False).encode("utf-8-sig")
    st.download_button(
        label="📥 ดาวน์โหลดข้อมูลสถิติ (CSV)",
        data=csv_data,
        file_name="nexcall_ward_statistics.csv",
        mime="text/csv"
    )
elif st.session_state["show_stats"] and df_export.empty:
    st.info("ยังไม่มีข้อมูลสถิติให้แสดงครับ")

# --- แถวล่างสุด: ปุ่มเดิมอยู่ซ้าย ปุ่ม "ดูสถิติ" อยู่ใต้สุดขวามือ ---
col_ref1, col_ref2, col_stats_btn = st.columns([1.2, 2.3, 1.3])
with col_ref1:
    if st.button("🔁 อัปเดตข้อมูล", use_container_width=True):
        st.rerun()
with col_ref2:
    st.session_state["auto_refresh"] = st.checkbox("รีเฟรชอัตโนมัติทุก 6 วินาที", value=st.session_state["auto_refresh"])
with col_stats_btn:
    stats_btn_label = "🔼 ซ่อนสถิติ" if st.session_state["show_stats"] else "📊 ดูสถิติ"
    if st.button(stats_btn_label, use_container_width=True):
        st.session_state["show_stats"] = not st.session_state["show_stats"]
        st.rerun()

if st.session_state["auto_refresh"]:
    time.sleep(6)
    st.rerun()
