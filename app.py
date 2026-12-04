import streamlit as st
import streamlit.components.v1 as components
import firebase_admin
from firebase_admin import credentials, firestore
import json
import requests
import datetime

# --- ตั้งค่าจำนวนเตียงสูงสุดในวอร์ด ---
MAX_BED = 20  # ปรับตัวเลขนี้ได้ตามจำนวนเตียงจริงของวอร์ด
AUDIO_URL = "https://raw.githubusercontent.com/marinetaphunya-cpu/Nexcall-project-/main/alert.mp3"

# --- รายชื่อตัวอักษร (ทับศัพท์ไทย) ใช้แทนชื่อคนไข้ตามลำดับเตียง ---
# เตียง 1 = คุณเอ, เตียง 2 = คุณบี, เตียง 3 = คุณซี, ... ไปเรื่อยๆ จนครบ MAX_BED
LETTER_NAMES = [
    "เอ", "บี", "ซี", "ดี", "อี", "เอฟ", "จี", "เอช", "ไอ", "เจ",
    "เค", "แอล", "เอ็ม", "เอ็น", "โอ", "พี", "คิว", "อาร์", "เอส", "ที"
]


def get_patient_name(bed_num: int) -> str:
    idx = bed_num - 1
    if 0 <= idx < len(LETTER_NAMES):
        return f"คุณ{LETTER_NAMES[idx]}"
    return f"คุณเตียง {bed_num}"  # เผื่อกรณีเตียงเกินรายชื่อที่เตรียมไว้


def play_patient_sound_twice(should_play: bool, trigger_id: str):
    """
    เล่นเสียง alert.mp3 แบบซ่อนตัวเล่น (เบื้องหลัง) จำนวน 2 รอบ
    เมื่อพยาบาลกดรับทราบ หรือส่งข้อความตอบกลับ
    """
    play_js = "true" if should_play else "false"
    html_code = f"""
    <div id="pt-sound-{trigger_id}" style="display:none;width:0;height:0;"></div>
    <script>
    (function() {{
        const shouldPlay = {play_js};
        if (!shouldPlay) return;

        const targetWin = window.parent || window;
        const targetDoc = targetWin.document;
        const maxPlays = 2;

        let player = targetDoc.getElementById("nexcall-patient-audio");
        if (!player) {{
            player = targetDoc.createElement("audio");
            player.id = "nexcall-patient-audio";
            player.playsInline = true;
            player.preload = "auto";
            player.style.display = "none";
            targetDoc.body.appendChild(player);
        }}

        player.loop = false;
        player.src = "{AUDIO_URL}";
        player.currentTime = 0;

        let playCount = 0;
        player.onended = function() {{
            playCount += 1;
            if (playCount < maxPlays) {{
                player.currentTime = 0;
                const nextP = player.play();
                if (nextP !== undefined) {{
                    nextP.catch(function() {{}});
                }}
            }} else {{
                player.onended = null;
            }}
        }};

        const p = player.play();
        if (p !== undefined) {{
            p.catch(function(err) {{
                console.log("Patient audio blocked by browser:", err);
            }});
        }}
    }})();
    </script>
    """
    components.html(html_code, height=0, width=0)


def render_large_mic_widget(target_input_label: str = "ระบุเพิ่มเติม:"):
    """
    ปุ่มไมค์ขนาดใหญ่ เห็นชัด กดแล้วพูดภาษาไทย และเติมข้อความลงช่องพิมพ์อัตโนมัติ
    """
    label_json = json.dumps(target_input_label, ensure_ascii=False)
    html_code = f"""
    <style>
        .nexcall-mic-wrap {{
            display: flex;
            flex-direction: column;
            gap: 8px;
            margin: 6px 0 10px 0;
            font-family: sans-serif;
        }}
        .nexcall-mic-btn {{
            width: 100%;
            min-height: 64px;
            border: none;
            border-radius: 16px;
            background: linear-gradient(135deg, #0d9488, #0f766e);
            color: #ffffff;
            font-size: 20px;
            font-weight: 700;
            display: flex;
            align-items: center;
            justify-content: center;
            gap: 10px;
            cursor: pointer;
            box-shadow: 0 4px 12px rgba(13, 148, 136, 0.28);
            transition: transform 0.12s ease, background 0.15s ease;
            -webkit-tap-highlight-color: transparent;
        }}
        .nexcall-mic-btn:active {{
            transform: scale(0.98);
        }}
        .nexcall-mic-btn.listening {{
            background: linear-gradient(135deg, #dc2626, #b91c1c);
            box-shadow: 0 4px 14px rgba(220, 38, 38, 0.35);
        }}
        .nexcall-mic-status {{
            font-size: 14px;
            color: #334155;
            background: #f1f5f9;
            padding: 8px 12px;
            border-radius: 10px;
            min-height: 20px;
        }}
    </style>
    <div class="nexcall-mic-wrap">
        <button type="button" id="nexcall-big-mic-btn" class="nexcall-mic-btn">
            <span style="font-size: 26px;">🎙️</span>
            <span id="nexcall-mic-label">กดปุ่มไมค์แล้วพูดได้เลย</span>
        </button>
        <div id="nexcall-mic-status" class="nexcall-mic-status">
            พร้อมรับเสียงภาษาไทย — กดปุ่มใหญ่ด้านบนแล้วพูดข้อความที่ต้องการ
        </div>
    </div>

    <script>
    (function() {{
        const targetWin = window.parent || window;
        const targetDoc = targetWin.document;
        const inputLabelText = {label_json};

        const btn = document.getElementById("nexcall-big-mic-btn");
        const labelEl = document.getElementById("nexcall-mic-label");
        const statusEl = document.getElementById("nexcall-mic-status");

        const SpeechRecognition = targetWin.SpeechRecognition || targetWin.webkitSpeechRecognition || window.SpeechRecognition || window.webkitSpeechRecognition;

        function setStreamlitInputValue(spokenText) {{
            if (!spokenText) return;
            const inputs = Array.from(targetDoc.querySelectorAll('input[type="text"]'));
            let matchedInput = null;

            for (const el of inputs) {{
                const ariaLabel = el.getAttribute("aria-label") || "";
                const containerText = el.closest('[data-testid="stTextInput"]')?.innerText || "";
                if (ariaLabel.includes(inputLabelText) || containerText.includes(inputLabelText)) {{
                    matchedInput = el;
                    break;
                }}
            }}

            if (!matchedInput && inputs.length > 0) {{
                matchedInput = inputs[inputs.length - 1];
            }}

            if (matchedInput) {{
                const nativeSetter = Object.getOwnPropertyDescriptor(targetWin.HTMLInputElement.prototype, "value")?.set;
                if (nativeSetter) {{
                    nativeSetter.call(matchedInput, spokenText);
                }} else {{
                    matchedInput.value = spokenText;
                }}
                matchedInput.dispatchEvent(new Event("input", {{ bubbles: true }}));
                matchedInput.dispatchEvent(new Event("change", {{ bubbles: true }}));
                matchedInput.focus();
            }}
        }}

        if (!SpeechRecognition) {{
            btn.disabled = true;
            btn.style.background = "#94a3b8";
            labelEl.textContent = "เบราว์เซอร์นี้ไม่รองรับไมค์พูดเป็นข้อความ";
            statusEl.textContent = "แนะนำให้เปิดผ่าน Google Chrome หรือ Safari เวอร์ชันล่าสุด แล้วพิมพ์ลงช่องด้านล่างแทนได้ครับ";
            return;
        }}

        let recognition = null;
        let isListening = false;

        btn.addEventListener("click", function() {{
            if (isListening && recognition) {{
                recognition.stop();
                return;
            }}

            recognition = new SpeechRecognition();
            recognition.lang = "th-TH";
            recognition.interimResults = true;
            recognition.maxAlternatives = 1;

            recognition.onstart = function() {{
                isListening = true;
                btn.classList.add("listening");
                labelEl.textContent = "กำลังฟัง... กดอีกครั้งเพื่อหยุด";
                statusEl.textContent = "กำลังฟังเสียงภาษาไทย พูดได้เลยครับ...";
            }};

            recognition.onresult = function(event) {{
                let transcript = "";
                for (let i = 0; i < event.results.length; i++) {{
                    transcript += event.results[i][0].transcript;
                }}
                transcript = transcript.trim();
                if (transcript) {{
                    setStreamlitInputValue(transcript);
                    statusEl.textContent = 'แปลงเป็นข้อความแล้ว: "' + transcript + '" — ตรวจสอบแล้วกดปุ่มส่งข้อมูลได้เลย';
                }}
            }};

            recognition.onerror = function(event) {{
                let errMsg = "เกิดข้อผิดพลาดในการใช้ไมค์ (" + event.error + ")";
                if (event.error === "not-allowed" || event.error === "service-not-allowed") {{
                    errMsg = "กรุณาอนุญาตการเข้าถึงไมโครโฟนในเบราว์เซอร์ก่อนใช้งานครับ";
                }} else if (event.error === "no-speech") {{
                    errMsg = "ไม่ได้ยินเสียงพูด ลองกดปุ่มไมค์แล้วพูดใหม่อีกครั้งครับ";
                }}
                statusEl.textContent = errMsg;
            }};

            recognition.onend = function() {{
                isListening = false;
                btn.classList.remove("listening");
                labelEl.textContent = "กดปุ่มไมค์แล้วพูดได้เลย";
            }};

            try {{
                recognition.start();
            }} catch (e) {{
                isListening = false;
                btn.classList.remove("listening");
                labelEl.textContent = "กดปุ่มไมค์แล้วพูดได้เลย";
                statusEl.textContent = "ไม่สามารถเริ่มฟังเสียงได้ ลองกดใหม่อีกครั้งครับ";
            }}
        }});
    }})();
    </script>
    """
    components.html(html_code, height=125)


# --- เชื่อมต่อ Firebase ---
if not firebase_admin._apps:
    key_dict = st.secrets["FIREBASE"]
    if isinstance(key_dict, str):
        key_dict = json.loads(key_dict)
    cred = credentials.Certificate(dict(key_dict))
    firebase_admin.initialize_app(cred)

db = firestore.client()


# --- ฟังก์ชัน ---
def save_to_firestore(bed, name, urgency, message):
    data = {
        "bed_id": bed,
        "patient_name": name,
        "urgency": urgency,
        "message": message,
        "timestamp": datetime.datetime.now(),
        "status": "waiting",
        "reply_message": None,
        "acknowledged": False
    }
    db.collection('nurse_calls').add(data)


# --- หน้าจอหลัก ---
st.title("NexCall - ระบบแจ้งเตือนพยาบาล")

# ให้พิมพ์/เลือกหมายเลขเตียงได้เอง แทนการผูกชื่อคนไข้ตายตัว
bed_number = st.number_input(
    "กรุณาระบุหมายเลขเตียง:",
    min_value=1,
    max_value=MAX_BED,
    step=1,
    value=1
)
select_bed = f"เตียง{bed_number}"
patient_name = get_patient_name(bed_number)
st.info(f"ผู้ป่วย: {patient_name} ({select_bed})")

# 1. ตรวจสอบสถานะและข้อความจากพยาบาล
calls_ref = (
    db.collection('nurse_calls')
    .where("bed_id", "==", select_bed)
    .order_by("timestamp", direction=firestore.Query.DESCENDING)
    .limit(1)
)
last_call = next(calls_ref.stream(), None)

if last_call:
    call_data = last_call.to_dict()
    status_val = str(call_data.get("status", "")).strip().lower()
    reply_msg = str(call_data.get("reply_message", "") or "").strip()
    is_acked = call_data.get("acknowledged", False) is True

    if reply_msg:
        st.success(f"พยาบาลตอบกลับมาว่า: {reply_msg}")
    elif status_val == "acknowledged" or is_acked:
        st.success("✅ พยาบาลรับทราบคำขอแล้วค่ะ กำลังดำเนินการ")
    else:
        st.info("⏳ ระบบได้รับคำขอแล้ว กำลังรอพยาบาลตรวจสอบนะคะ...")

    if reply_msg or status_val in ("acknowledged", "replied") or is_acked:
        event_key = f"{last_call.id}_{status_val}_{reply_msg}"
        last_played_key = st.session_state.get("last_patient_sound_key")
        should_play_twice = event_key != last_played_key
        st.session_state["last_patient_sound_key"] = event_key

        play_patient_sound_twice(
            should_play=should_play_twice,
            trigger_id=f"{event_key}_{int(datetime.datetime.now().timestamp())}"
        )

# 2. ระบบ Triage & ส่งข้อมูล
st.subheader("ระดับความด่วน")
urgency = st.radio("เลือกความเร่งด่วน:", ["🟢 ปกติ(รอได้)", "🟡 กึ่งด่วน", "🔴 ฉุกเฉิน"])
option = st.radio("ความต้องการ:", ["ขอน้ำ", "ขอห้องน้ำ", "ขอยาแก้ปวด", "อื่นๆ (พิมพ์ข้อความ)"])

# แสดงปุ่มไมค์ขนาดใหญ่ + ช่องพิมพ์ข้อความเพื่อให้พูดแล้วแปลงลงช่องได้ทันที
render_large_mic_widget(target_input_label="ระบุเพิ่มเติม:")
message = st.text_input("ระบุเพิ่มเติม:") if option == "อื่นๆ (พิมพ์ข้อความ)" else option

if st.button("ส่งข้อมูล", type="primary"):
    final_message = message.strip() if isinstance(message, str) else str(message)
    if not final_message:
        st.warning("กรุณาเลือกความต้องการ พูดผ่านไมค์ หรือพิมพ์ข้อความก่อนกดส่งครับ")
    else:
        full_msg = f"{urgency}\n🔔 แจ้งเตือนจาก {select_bed}\n👤 ผู้ป่วย: {patient_name}\n💬: {final_message}"

        try:
            requests.post(
                f"https://api.telegram.org/bot{st.secrets['TELEGRAM']['TOKEN']}/sendMessage",
                params={'chat_id': st.secrets['TELEGRAM']['CHAT_ID'], 'text': full_msg}
            )
            save_to_firestore(select_bed, patient_name, urgency, final_message)
            st.success("ส่งคำขอเรียบร้อยแล้วค่ะ!")
            st.rerun()
        except Exception as e:
            st.error(f"เกิดข้อผิดพลาดในการส่งข้อมูล: {e}")

st.divider()
if st.button("🔄 อัปเดตสถานะการตอบกลับ"):
    st.rerun()
