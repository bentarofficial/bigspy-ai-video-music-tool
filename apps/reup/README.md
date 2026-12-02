# Reup Douyin – Vietsub / Engsub + lồng tiếng cho video ngắn

## Chạy
- Bấm đúp **start.bat** → mở http://127.0.0.1:8765 (lần đầu tự cài thư viện).
- Bấm đúp **stop.bat** để tắt.
- Cần: Python 3.10+, Claude Code đã đăng nhập (lệnh `claude`), có mạng lần đầu (tải model) và cho giọng Edge.

## 3 chế độ dịch (chọn khi đưa video vào)
| Chế độ | Nhận dạng giọng | Dịch | Giọng đọc |
|---|---|---|---|
| Trung → Việt | faster-whisper small | Claude (xưng hô Việt, tên Hán Việt) | VieNeu-TTS (25 giọng, offline) |
| Anh → Việt | faster-whisper small | Claude | VieNeu-TTS |
| Việt → Anh | faster-whisper medium (tải ~1.5GB lần đầu) | Claude (văn nói tiếng Anh) | Edge en-US/GB/AU (cần mạng) |

## Editor
- **Khung**: 📁 Media (trái) · Trình phát · ⚙ Thuộc tính (phải) · 🎞 Timeline (dưới). Mỗi khung có nút thu gọn,
  kéo thanh chia để đổi kích thước (bấm đúp = mặc định), app nhớ bố cục.
- **Timeline nhiều track** (kiểu CapCut): track hình mọc **lên trên** (sticker, phụ đề, lớp che),
  track âm thanh mọc **xuống dưới** (giọng đọc, hiệu ứng âm). Track tự sinh khi thả vào hàng "＋", tự mất khi trống.
  Mỗi track có 🙈 ẩn · 🔒 khóa · 🔇 tắt tiếng (áp dụng cả khi xuất).
- **Track video chính**: S tách (tự hít vào khoảng lặng giữa 2 câu, Alt+S cắt đúng chỗ), Delete xóa (các đoạn sau tự dồn lên),
  kéo đoạn để đổi thứ tự, kéo mép để cắt bớt, thả video/ảnh từ Media để chèn.
- **Phụ đề / giọng đọc / lớp che gắn theo thời gian video gốc** → tách, chèn, xóa đoạn không bao giờ làm lệch.
- Cuộn: lăn chuột (dọc), Shift+lăn chuột hoặc thanh cuộn (ngang), Ctrl+lăn chuột (phóng to tại con trỏ).
- Phím tắt: Space · S · Shift+S (tách câu) · Delete · Ctrl+Z / Ctrl+Y · ← → (từng khung hình, Shift = 1 giây).
- Mọi thanh kéo có ô số đồng bộ hai chiều.

## 🈯 Dịch chữ trên video
Tự chạy khi đưa video mới vào, hoặc bấm **🈯 Dịch chữ trên video** trên thanh timeline.
- Dò chữ in sẵn trên hình (OCR RapidOCR, chạy offline trên CPU, 2 khung/giây).
- Phụ đề cứng của lời thoại → chỉ che mờ (phụ đề Việt của app đã hiện lời thoại).
- Chữ khác (tiêu đề, chú thích, bảng hiệu) → che mờ + chữ Việt dịch theo ý, kiểu caption TikTok, đè đúng chỗ.
- Mỗi lớp che tự động sửa được chữ, cỡ chữ, màu; chạy lại chỉ thay lớp che tự động, giữ lớp che tự thêm.

## Cấu trúc
- `backend/` – FastAPI: `pipeline.py` (quy trình + xuất 3 tầng), `asr.py`, `translate.py`, `tts.py` (plugin giọng), `voices.py`, `media.py`, `config.py` (3 chế độ).
- `frontend/` – editor (HTML/JS thuần).
- `projects/<id>/` – dữ liệu từng dự án (`project.json`, `media/`, `tts/`, video xuất).

## Chưa làm
Tách nhạc nền/giọng gốc (Demucs), keyframe cho lớp che/sticker, hiệu ứng chữ,
chuyển cảnh, chuyển đổi 9:16 ↔ 16:9, tải video bằng yt-dlp, đóng gói .exe.
