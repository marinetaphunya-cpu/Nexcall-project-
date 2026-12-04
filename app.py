import streamlit as st
import streamlit.components.v1 as components
import firebase_admin
from firebase_admin import credentials, firestore
import json
import requests
import datetime
import base64
from pathlib import Path

# --- ตั้งค่าจำนวนเตียงสูงสุดในวอร์ด ---
MAX_BED = 20  # ปรับตัวเลขนี้ได้ตามจำนวนเตียงจริงของวอร์ด
AUDIO_URL = "https://raw.githubusercontent.com/marinetaphunya-cpu/Nexcall-project-/main/alert.mp3"

# --- ตั้งค่า PWA (ฝังไอคอนจาก IMG_9845.jpeg เป็น Base64 ให้ iPad ดึงใช้ได้ทันที) ---
CACHE_BUST = "v=3"
ICON_PATH = Path(__file__).parent / "IMG_9845.jpeg"
ICON_FALLBACK_URL = f"https://raw.githubusercontent.com/marinetaphunya-cpu/Nexcall-project-/main/IMG_9845.jpeg?{CACHE_BUST}"
MANIFEST_URL = f"https://raw.githubusercontent.com/marinetaphunya-cpu/Nexcall-project-/main/manifest.json?{CACHE_BUST}"


def get_icon_data_uri() -> str:
    """อ่านไฟล์ IMG_9845.jpeg ใน repo แล้วแปลงเป็น data:image/jpeg;base64,..."""
    try:
        if ICON_PATH.exists():
            b64 = base64.b64encode(ICON_PATH.read_bytes()).decode("utf-8")
            return f"data:image/jpeg;base64,{b64}"
    except Exception:
        pass
    return ICON_FALLBACK_URL


ICON_SRC = get_icon_data_uri()

# --- รายชื่อตัวอักษร (ทับศัพท์ไทย) ใช้แทนชื่อคนไข้ตามลำดับเตียง ---
# เตียง 1 = คุณเอ, เตียง 2 = คุณบี, เตียง 3 = คุณซี, ... ไปเรื่อยๆ จนครบ MAX_BED
LETTER_NAMES = [
    "เอ", "บี", "ซี", "ดี", "อี", "เอฟ", "จี", "เอช", "ไอ", "เจ",
    "เค", "แอล", "เอ็ม", "เอ็น", "โอ", "พี", "คิว", "อาร์", "เอส", "ที"
]


def inject_pwa_head():
    """ฝัง manifest และแท็ก PWA ลงใน <head> ของหน้าเว็บหลักเพื่อให้กดเพิ่มลงหน้าจอโฮมได้"""
    safe_icon_src = json.dumps(ICON_SRC)
    safe_manifest_url = json.dumps(MANIFEST_URL)

    html_code = f"""
    <script>
    (function() {{
        const targetWin = window.parent || window;
        const targetDoc = targetWin.document;
        const head = targetDoc.head;
        if (!head) return;

        const iconHref = {safe_icon_src};
        const manifestHref = {safe_manifest_url};

        function replaceAllTags(selector, tagName, attrs) {{
            head.querySelectorAll(selector).forEach(function(node) {{
                node.remove();
            }});
            const el = targetDoc.createElement(tagName);
            Object.entries(attrs).forEach(function([k, v]) {{
                el.setAttribute(k, v);
            }});
            head.appendChild(el);
        }}

        replaceAllTags('link[rel="manifest"]', 'link', {{ rel: 'manifest', href: manifestHref }});
        replaceAllTags('link[rel="apple-touch-icon"]', 'link', {{ rel: 'apple-touch-icon', href: iconHref }});
        replaceAllTags('link[rel="apple-touch-icon-precomposed"]', 'link', {{ rel: 'apple-touch-icon-precomposed', href: iconHref }});
        replaceAllTags('link[rel="icon"]', 'link', {{ rel: 'icon', href: iconHref }});
        replaceAllTags('meta[name="apple-mobile-web-app-capable"]', 'meta', {{ name: 'apple-mobile-web-app-capable', content: 'yes' }});
        replaceAllTags('meta[name="mobile-web-app-capable"]', 'meta', {{ name: 'mobile-web-app-capable', content: 'yes' }});
        replaceAllTags('meta[name="apple-mobile-web-app-status-bar-style"]', 'meta', {{ name: 'apple-mobile-web-app-status-bar-style', content: 'default' }});
        replaceAllTags('meta[name="apple-mobile-web-app-title"]', 'meta', {{ name: 'apple-mobile-web-app-title', content: 'NexCall' }});
        replaceAllTags('meta[name="theme-color"]', 'meta', {{ name: 'theme-color', content: '#0d9488' }});
    }})();
    </script>
    """
    components.html(html_code, height=0, width=0)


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


def render_circle_mic_widget(target_input_label: str = "ระบุเพิ่มเติม:"):
    """
    ปุ่มไมค์วงกลมขนาดกะทัดรัด มีไอคอนไมค์อยู่ตรงกลาง อยู่ใต้กล่องข้อความ
    กดแล้วพูดภาษาไทย และเติมข้อความลงช่องพิมพ์อัตโนมัติ
    """
    label_json = json.dumps(target_input_label, ensure_ascii=False)
    html_code = f"""
    <style>
        .nexcall-circle-mic-box {{
            display: flex;
            align-items: center;
            gap: 10px;
            padding: 4px 2px;
            font-family: sans-serif;
        }}
        .nexcall-circle-mic-btn {{
            width: 48px;
            height: 48px;
            min-width: 48px;
            min-height: 48px;
            border-radius: 50%;
            border: none;
            background: #0d9488;
            color: #ffffff;
            display: inline-flex;
            align-items: center;
            justify-content: center;
            cursor: pointer;
            box-shadow: 0 3px 8px rgba(13, 148, 136, 0.28);
            transition: transform 0.12s ease, background-color 0.15s ease;
            -webkit-tap-highlight-color: transparent;
            padding: 0;
        }}
        .nexcall-circle-mic-btn:active {{
            transform: scale(0.94);
        }}
        .nexcall-circle-mic-btn.listening {{
            background: #dc2626;
            box-shadow: 0 3px 10px rgba(220, 38, 38, 0.35);
            animation: pulseRing 1.2s infinite;
        }}
        @keyframes pulseRing {{
            0% {{ box-shadow: 0 0 0 0 rgba(220, 38, 38, 0.45); }}
            70% {{ box-shadow: 0 0 0 9px rgba(220, 38, 38, 0); }}
            100% {{ box-shadow: 0 0 0 0 rgba(220, 38, 38, 0); }}
        }}
        .nexcall-circle-mic-btn svg {{
            width: 22px;
            height: 22px;
            fill: currentColor;
        }}
        .nexcall-circle-mic-hint {{
            font-size: 13px;
            color: #475569;
            line-height: 1.35;
        }}
    </style>

    <div class="nexcall-circle-mic-box">
        <button type="button" id="nexcall-circle-mic-btn" class="nexcall-circle-mic-btn" title="กดเพื่อพูดไมค์" aria-label="กดเพื่อพูดไมค์">
            <svg viewBox="0 0 24 24" aria-hidden="true">
                <path d="M12 14a3 3 0 0 0 3-3V5a3 3 0 0 0-6 0v6a3 3 0 0 0 3 3zm5-3a5 5 0 0 1-10 0H5a7 7 0 0 0 6 6.92V21h2v-3.08A7 7 0 0 0 19 11h-2z"/>
            </svg>
        </button>
        <div id="nexcall-circle-mic-hint" class="nexcall-circle-mic-hint">
            กดปุ่มไมค์เพื่อพูดเป็นข้อความ
        </div>
    </div>

    <script>
    (function() {{
        const targetWin = window.parent || window;
        const targetDoc = targetWin.document;
        const inputLabelText = {label_json};

        const btn = document.getElementById("nexcall-circle-mic-btn");
        const hintEl = document.getElementById("nexcall-circle-mic-hint");

        const SpeechRecognition =
            targetWin.SpeechRecognition ||
            targetWin.webkitSpeechRecognition ||
            window.SpeechRecognition ||
            window.webkitSpeechRecognition;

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
            hintEl.textContent = "เบราว์เซอร์นี้ไม่รองรับการพูดไมค์ สามารถพิมพ์ลงช่องด้านบนได้ตามปกติ";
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
                hintEl.textContent = "กำลังฟัง... พูดได้เลย (กดอีกครั้งเพื่อหยุด)";
            }};

            recognition.onresult = function(event) {{
                let transcript = "";
                for (let i = 0; i < event.results.length; i++) {{
                    transcript += event.results[i][0].transcript;
                }}
                transcript = transcript.trim();
                if (transcript) {{
                    setStreamlitInputValue(transcript);
                    hintEl.textContent = 'แปลงข้อความแล้ว: "' + transcript + '"';
                }}
            }};

            recognition.onerror = function(event) {{
                let errMsg = "ใช้งานไมค์ไม่ได้ (" + event.error + ")";
                if (event.error === "not-allowed" || event.error === "service-not-allowed") {{
                    errMsg = "กรุณาอนุญาตการใช้ไมโครโฟนในเบราว์เซอร์ก่อนครับ";
                }} else if (event.error === "no-speech") {{
                    errMsg = "ไม่ได้ยินเสียง ลองกดไมค์แล้วพูดใหม่อีกครั้งครับ";
                }}
                hintEl.textContent = errMsg;
            }};

            recognition.onend = function() {{
                isListening = false;
                btn.classList.remove("listening");
                if (hintEl.textContent.startsWith("กำลังฟัง")) {{
                    hintEl.textContent = "กดปุ่มไมค์เพื่อพูดเป็นข้อความ";
                }}
            }};

            try {{
                recognition.start();
            }} catch (e) {{
                isListening = false;
                btn.classList.remove("listening");
                hintEl.textContent = "เริ่มฟังเสียงไม่ได้ ลองกดใหม่อีกครั้งครับ";
            }}
        }});
    }})();
    </script>
    """
    components.html(html_code, height=62)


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
inject_pwa_head()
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

if option == "อื่นๆ (พิมพ์ข้อความ)":
    message = st.text_input("ระบุเพิ่มเติม:")
    render_circle_mic_widget(target_input_label="ระบุเพิ่มเติม:")
else:
    message = option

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
