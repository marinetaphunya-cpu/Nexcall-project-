import streamlit as st
import firebase_admin
from firebase_admin import credentials, firestore
import json
import requests
import datetime  # เพิ่มตัวนี้เข้ามาเพื่อใช้งานเรื่องเวลา

# --- ตั้งค่าจำนวนเตียงสูงสุดในวอร์ด ---
MAX_BED = 20  # ปรับตัวเลขนี้ได้ตามจำนวนเตียงจริงของวอร์ด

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
        "reply_message": None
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
calls_ref = db.collection('nurse_calls').where("bed_id", "==", select_bed).order_by("timestamp", direction=firestore.Query.DESCENDING).limit(1)
last_call = next(calls_ref.stream(), None)

if last_call:
    call_data = last_call.to_dict()
    if call_data.get('reply_message'):
        st.success(f"พยาบาลตอบกลับมาว่า: {call_data['reply_message']}")
    else:
        st.info("⏳ ระบบได้รับคำขอแล้ว กำลังรอพยาบาลตรวจสอบนะคะ...")

# 2. ระบบ Triage & ส่งข้อมูล
st.subheader("ระดับความด่วน")
urgency = st.radio("เลือกความเร่งด่วน:", ["🟢 ปกติ(รอได้)", "🟡 กึ่งด่วน", "🔴 ฉุกเฉิน"])
option = st.radio("ความต้องการ:", ["ขอน้ำ", "ขอห้องน้ำ", "ขอยาแก้ปวด", "อื่นๆ (พิมพ์ข้อความ)"])
message = st.text_input("ระบุเพิ่มเติม:") if option == "อื่นๆ (พิมพ์ข้อความ)" else option

if st.button("ส่งข้อมูล"):
    full_msg = f"{urgency}\n🔔 แจ้งเตือนจาก {select_bed}\n👤 ผู้ป่วย: {patient_name}\n💬: {message}"

    try:
        requests.post(
            f"https://api.telegram.org/bot{st.secrets['TELEGRAM']['TOKEN']}/sendMessage",
            params={'chat_id': st.secrets['TELEGRAM']['CHAT_ID'], 'text': full_msg}
        )
        save_to_firestore(select_bed, patient_name, urgency, message)
        st.success("ส่งคำขอเรียบร้อยแล้วค่ะ!")
        st.rerun()
    except Exception as e:
        st.error(f"เกิดข้อผิดพลาดในการส่งข้อมูล: {e}")

st.divider()
if st.button("🔄 อัปเดตสถานะการตอบกลับ"):
    st.rerun()
