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


def play_chime_and_tts(should_play: bool, announcement_text: str, trigger_key: str, repeat_times: int = 2):
    """
    ฝังตัวเล่นเสียงไว้ที่หน้าหลัก (window.parent) เพื่อไม่ให้ถูกลบทิ้งตอน st.rerun()
    ลำดับการทำงานต่อ 1 รอบ: เล่น alert.mp3 2 ครั้ง -> อ่านข้อความ (ชื่อเตียง + ข้อความ) ด้วยเสียง AI
    วนซ้ำตามจำนวน repeat_times (ค่าเริ่มต้น 2 รอบ) และหยุดเมื่อ should_play == False หรือกดรับทราบ
    """
    play_js_bool = "true" if should_play else "false"
    safe_text = json.dumps(announcement_text, ensure_ascii=False)
    safe_key = json.dumps(trigger_key, ensure_ascii=False)

    html_code = f"""
    <div id="nexcall-audio-bridge" style="display:none;"></div>
    <script>
    (function() {{
        const shouldPlay = {play_js_bool};
        const audioSrc = "{AUDIO_URL}";
        const textToSpeak = {safe_text};
        const currentKey = {safe_key};
        const maxRepeats = {repeat_times};

        const targetWin = window.parent || window;
        const targetDoc = targetWin.document;
        const synth = targetWin.speechSynthesis;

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

            if (synth) {{
                synth.cancel();
            }}

            const existingAudio = targetDoc.getElementById("nexcall-chime-audio");
            if (existingAudio) {{
                existingAudio.onended = null;
                existingAudio.pause();
                existingAudio.currentTime = 0;
            }}
        }}

        if (!shouldPlay || !textToSpeak) {{
            stopAllAlerts();
            return;
        }}

        // ถ้ากำลังเล่นรายการเดิมอยู่แล้ว ไม่ต้องเริ่มใหม่ซ้ำให้สะดุด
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
            audio.src = audioSrc;
            audio.preload = "auto";
            audio.playsInline = true;
            audio.style.display = "none";
            targetDoc.body.appendChild(audio);
        }}

        function playChimeCount(timesLeft, onDone) {{
            if (!targetWin.__nexcallAlertActive || timesLeft <= 0) {{
                onDone();
                return;
            }}

            audio.onended = null;
            audio.pause();
            audio.currentTime = 0;

            audio.onended = function() {{
                audio.onended = null;
                scheduleTimer(function() {{
                    playChimeCount(timesLeft - 1, onDone);
                }}, 250);
            }};

            const p = audio.play();
            if (p !== undefined) {{
                p.catch(function(err) {{
                    console.log("Audio play blocked or failed:", err);
                    onDone();
                }});
            }}
        }}

        function speakText(text, onDone) {{
            if (!targetWin.__nexcallAlertActive || !synth) {{
                onDone();
                return;
            }}

            synth.cancel();
            const utter = new SpeechSynthesisUtterance(text);
            utter.lang = "th-TH";
            utter.rate = 1.0;
            utter.pitch = 1.0;

            let finished = false;
            function doneOnce() {{
                if (!finished) {{
                    finished = true;
                    onDone();
                }}
            }}

            utter.onend = doneOnce;
            utter.onerror = doneOnce;

            // สำรองเผื่อบางเบราว์เซอร์ไม่ยิง onend บน iPad/Safari
            const fallbackMs = Math.max(3000, text.length * 140);
            scheduleTimer(doneOnce, fallbackMs);

            synth.speak(utter);
        }}

        function runCycle(currentRound) {{
            if (!targetWin.__nexcallAlertActive || currentRound > maxRepeats) {{
                stopAllAlerts();
                return;
            }}

            // รอบที่ currentRound: ดังติ๊งต่อง 2 ครั้ง -> ตามด้วยเสียง AI อ่านชื่อเตียงและข้อความ
            playChimeCount(2, function() {{
                if (!targetWin.__nexcallAlertActive) return;

                scheduleTimer(function() {{
                    if (!targetWin.__nexcallAlertActive) return;

                    speakText(textToSpeak, function() {{
                        if (!targetWin.__nexcallAlertActive) return;

                        if (currentRound < maxRepeats) {{
                            scheduleTimer(function() {{
                                runCycle(currentRound + 1);
                            }}, 700);
                        }} else {{
                            stopAllAlerts();
                        }}
                    }});
                }}, 200);
            }});
        }}

        runCycle(1);
    }})();
    </script>
    """
    components.html(html_code, height=0, width=0)


def unlock_audio_on_parent():
    """ปลดล็อกสิทธิ์เสียงและ TTS บนหน้าหลักตอนกดปุ่มเปิดเสียง"""
    html_code = """
    <script>
    (function() {
        const targetWin = window.parent || window;
        const synth = targetWin.speechSynthesis;
        if (synth) {
            const warmup = new SpeechSynthesisUtterance(" ");
            warmup.lang = "th-TH";
            warmup.volume = 0;
            synth.speak(warmup);
        }
    })();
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

col_title, col_sound = st.columns([3, 1])
with col_title:
    st.title("🏥 ศูนย์บัญชาการพยาบาล - NexCall Dashboard")
with col_sound:
    st.write("")
    if not st.session_state["sound_enabled"]:
        if st.button("🔇 กดเปิดเสียงแจ้งเตือน", type="primary", use_container_width=True):
            st.session_state["sound_enabled"] = True
            unlock_audio_on_parent()
            st.rerun()
    else:
        if st.button("🔊 เปิดเสียงอยู่ (ปิดเสียง)", use_container_width=True):
            st.session_state["sound_enabled"] = False
            play_chime_and_tts(False, "", "muted", repeat_times=2)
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

# เล่นเสียงติ๊งต่อง 2 ครั้ง -> ตามด้วยเสียง AI อ่านชื่อเตียงและข้อความ วนซ้ำ 2 รอบ
if should_play_sound and unacked_docs:
    latest_pending = unacked_docs[0]
    bed_name = str(latest_pending.get("bed_id") or latest_pending.get("patient_name") or "ไม่ระบุเตียง").strip()
    msg_detail = str(latest_pending.get("message") or "เรียกพยาบาล").strip()
    announcement_text = f"{bed_name} {msg_detail}"
    alert_key = f"{latest_pending['_doc_id']}_{bed_name}_{msg_detail}"
    play_chime_and_tts(True, announcement_text, alert_key, repeat_times=2)
else:
    play_chime_and_tts(False, "", "stop_alert", repeat_times=2)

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
                    play_chime_and_tts(False, "", f"acked_{pending['_doc_id']}", repeat_times=2)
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
        play_chime_and_tts(False, "", f"replied_{doc.id}", repeat_times=2)
        st.success(f"ตอบกลับ {target_bed_str} เรียบร้อยแล้วค่ะ!")
        st.rerun()
    else:
        st.warning(f"ไม่พบรายการของ {target_bed_str} ค่ะ")

col_ref1, col_ref2 = st.columns([1, 2])
with col_ref1:
    if st.button("🔁 อัปเดตข้อมูล", use_container_width=True):
        st.rerun()
with col_ref2:
    st.session_state["auto_refresh"] = st.checkbox("รีเฟรชอัตโนมัติทุก 6 วินาที", value=st.session_state["auto_refresh"])

if st.session_state["auto_refresh"]:
    time.sleep(6)
    st.rerun()
