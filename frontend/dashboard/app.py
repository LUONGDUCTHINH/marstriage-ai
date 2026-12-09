import os

import requests
import streamlit as st
from PIL import Image

st.set_page_config(
    page_title="MarsTriage AI - Terrain Segmentation",
    page_icon="🪐",
    layout="wide",
)

st.title("🪐 MarsTriage AI — Martian Terrain Segmentation & Review")

# Cấu hình nguồn dữ liệu & API endpoint từ môi trường
API_BASE_URL = os.getenv("API_BASE_URL", "").strip()
DEFAULT_MOCK = os.getenv("USE_MOCK_FIXTURE", "true").lower() == "true"

with st.sidebar:
    st.header("⚙️ Cấu hình Kết nối")
    use_mock = st.toggle(
        "Sử dụng Mock Fixture (Dữ liệu mẫu)",
        value=DEFAULT_MOCK or not bool(API_BASE_URL),
        help="Bật để test giao diện với dữ liệu mẫu khi chưa kết nối AWS Backend.",
    )
    if use_mock:
        st.warning("Chế độ hiện tại: **MOCK FIXTURE** (Không phải dữ liệu AWS thực).")
    else:
        st.info(f"Endpoint: `{API_BASE_URL}`")

# Fixture chuẩn khớp với contract để kiểm thử UI
MOCK_JOB_FIXTURE = {
    "job_id": "FIXTURE-MARS-001",
    "status": "COMPLETED",
    "uncertainty_score": 0.42,
    "review_state": "NEEDS_REVIEW",
    "overlay_url": None,
    "error": None,
}

uploaded_file = st.file_uploader(
    "Tải lên ảnh bề mặt sao Hỏa (JPG, PNG)", type=["jpg", "jpeg", "png"]
)

if uploaded_file is not None:
    raw_image = Image.open(uploaded_file)

    col_left, col_right = st.columns(2)
    with col_left:
        st.subheader("1. Raw Terrain Image")
        st.image(raw_image, use_container_width=True)

    if st.button("🚀 Chạy phân vùng địa hình (Submit Job)"):
        with st.spinner("Đang xử lý yêu cầu..."):
            try:
                if use_mock:
                    job_data = MOCK_JOB_FIXTURE.copy()
                else:
                    if not API_BASE_URL:
                        st.error("Chưa cấu hình biến môi trường `API_BASE_URL`.")
                        st.stop()

                    files = {
                        "file": (
                            uploaded_file.name,
                            uploaded_file.getvalue(),
                            uploaded_file.type,
                        )
                    }
                    resp = requests.post(
                        f"{API_BASE_URL}/jobs", files=files, timeout=20
                    )
                    resp.raise_for_status()
                    job_data = resp.json()

                # Hiển thị banner ghi rõ nguồn dữ liệu đang dùng
                if use_mock:
                    st.warning(
                        "⚠️ **MOCK FIXTURE DATA:** Kết quả bên dưới là dữ liệu mẫu "
                        "cố định dùng để kiểm thử giao diện, không phải kết quả inference từ AWS."
                    )

                if job_data.get("error"):
                    st.error(f"❌ Job thất bại: {job_data['error']}")
                else:
                    st.divider()
                    m1, m2, m3, m4 = st.columns(4)
                    m1.metric("Job ID", job_data["job_id"])
                    m2.metric("Status", job_data["status"])
                    m3.metric("Uncertainty", f"{job_data['uncertainty_score']:.2f}")

                    if job_data["review_state"] == "NEEDS_REVIEW":
                        m4.warning("⚠️ Review State: Cần chuyên gia duyệt")
                    else:
                        m4.success("✅ Review State: Tự động phê duyệt")

                    with col_right:
                        st.subheader("2. Segmentation Overlay")
                        if use_mock:
                            st.image(
                                raw_image,
                                caption="[MOCK FIXTURE] Ảnh minh họa lớp phủ phân vùng",
                                use_container_width=True,
                            )
                        elif job_data.get("overlay_url"):
                            st.image(
                                job_data["overlay_url"],
                                caption="Kết quả Segmentation Overlay từ AWS",
                                use_container_width=True,
                            )
                        else:
                            st.info("API chưa trả về đường dẫn `overlay_url`.")

            except requests.exceptions.RequestException as exc:
                st.error(f"❌ Lỗi kết nối tới Backend API ({API_BASE_URL}): {exc}")