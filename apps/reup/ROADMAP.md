# Reup Douyin – Roadmap trình chỉnh sửa video

Tham chiếu tính năng của CapCut / Camtasia (chỉ học ý tưởng, không dùng mã của họ).
Ràng buộc: máy CPU (i7-8550U, 8GB, không GPU) → xem trước nhẹ trên trình duyệt, FFmpeg render khi xuất.

Trạng thái: ✅ xong · 🚧 đang làm · ⬜ chưa làm

## Giai đoạn 0 – Sửa lỗi xuất file
- ✅ Tên file an toàn (bỏ `#`, `?`, `%`… làm hỏng link tải)
- ✅ Chép file xuất ra `exports/`, tự đánh số khi trùng tên
- ✅ Nút 📂 Mở thư mục (Explorer chọn sẵn file)

## Giai đoạn 1 – Hộp thoại xuất video
- ✅ Đặt tên file
- ✅ Độ phân giải: giữ nguyên / 480p / 720p / 1080p / 2K / 4K
- ✅ Chất lượng: Thấp / Vừa / Cao / Rất cao (CRF 28/23/20/17)
- ✅ FPS: giữ nguyên / 24 / 25 / 30 / 50 / 60
- ✅ Định dạng: MP4 (H.264) / MP4 (H.265) / WebM / chỉ âm thanh MP3
- ✅ Tốc độ mã hóa: Nhanh / Cân bằng / Nén tốt
- ✅ Âm thanh: bitrate 128 / 192 / 320 kbps, chuẩn hóa âm lượng (loudnorm)
- ✅ Phụ đề: gắn cứng / thêm file .srt riêng
- ✅ Mẫu có sẵn: TikTok, YouTube 1080p, Facebook Reels, Nhẹ gửi Zalo
- ✅ Ước tính dung lượng
- ✅ Lưu mẫu xuất riêng của người dùng (03/12/2026, trong Studio – lưu ở `export_prefs.json`, cùng lựa chọn xuất lần trước)
- ✅ Nút hủy khi đang xuất (Studio: "■ Huỷ xuất" dừng Remotion, xoá file tạm, dự án giữ trạng thái và file xuất cũ – 03/12/2026)
- ✅ Chỉ xuất một đoạn (từ–đến) trên timeline (03/12/2026, Studio – mặc định theo clip đang chọn; Remotion `--frames`)
- ⬜ Xuất nhiều phiên bản / nhiều dự án cùng lúc

## Giai đoạn 2 – Thao tác clip cơ bản
- ✅ Đổi tốc độ clip 0.25x–4x (`setpts` / `atempo`)
- ✅ Quay ngược (reverse), đóng băng khung hình (freeze frame) – sửa lỗi FFmpeg treo vô hạn khi xuất (02/12/2026)
- ✅ Crop, lật ngang/dọc, xoay 90°
- ✅ Hoàn tác/làm lại nhiều bước (Ctrl+Z)
- ⬜ Phím tắt đầy đủ kiểu Camtasia

## Giai đoạn 2b – Timeline & bố cục
- ✅ Chọn nhiều khối (Ctrl/Shift + nhấp), xóa hàng loạt, Esc bỏ chọn
- 🚧 Nhóm / bỏ nhóm (Ctrl+G / Ctrl+Shift+G) – chưa chạy thử trong app
- 🚧 Tự đẩy sticker/chữ/âm thanh theo video (ripple), track 🔒 không bị đẩy – chưa chạy thử
- ⬜ Kéo khung chuột để khoanh chọn nhiều khối (giữ Ctrl để cộng thêm)
- ⬜ Chọn nhiều / xóa nhiều đoạn trên track Video chính
- ✅ Nền khung hình cho cả dự án: nền mờ / viền đen / phóng đầy
- ⬜ Nền riêng cho từng đoạn (Theo dự án / Nền mờ / Màu / Phóng đầy)
- ⬜ Độ mờ nền 4 mức (nhẹ, vừa, mạnh, rất mạnh) + nền màu tùy chọn
- ⬜ Nút "Áp dụng cho tất cả" cho kiểu nền
- ✅ Dự án trống: nút 🎙 Trích xuất phụ đề (ghép timeline → nhận giọng, dịch, đọc)
- ⬜ Dự án đã trích xuất: tự tạo phụ đề cho clip thêm sau

## Giai đoạn 3 – Chuyển cảnh (FFmpeg `xfade`)
- ✅ Cơ bản: fade, fadeblack, fadewhite, dissolve, fadegrays
- ✅ Trượt/quét: slide*, wipe*, smooth*, cover/reveal
- ✅ Hình khối: circleopen/close, radial, rectcrop, diag*, horzopen/vertopen
- ✅ Kiểu CapCut: zoomin, pixelize, hblur, squeeze, distance, wind
- ⬜ Tự làm: lắc máy, flash trắng, xoay, glitch
- ✅ Chỉnh thời lượng, "Áp dụng cho tất cả", "Ngẫu nhiên", "Bỏ hết" (02/12/2026; tổng thời lượng không đổi – khung đầu đoạn sau đứng yên trong lúc chuyển; xem trước trên trình duyệt chỉ gần đúng: tối/sáng dần + nhãn tên)
- ⬜ Kèm âm whoosh tùy chọn

## Giai đoạn 4 – Keyframe & hiệu ứng hình ảnh
- ⬜ Keyframe vị trí / phóng to / độ mờ / xoay
- ⬜ Ken Burns, zoom theo nhịp, lắc máy
- ⬜ Glitch, RGB split, VHS, film grain, vignette
- ⬜ Nền mờ + video dọc ở giữa (16:9 → 9:16)
- ⬜ Chỉnh màu (sáng, tương phản, bão hòa, nhiệt độ) + bộ lọc LUT
- ⬜ Chroma key (nền xanh), picture-in-picture

## Giai đoạn 5 – Chữ & phụ đề
- ⬜ Hiệu ứng vào/ra cho chữ (gõ, nảy, trượt, phóng)
- ⬜ Karaoke tô sáng từng từ
- ⬜ Mẫu phụ đề TikTok/Douyin
- ✅ Nền chữ phụ đề: hộp màu / kính mờ che phụ đề gốc + 6 mẫu nhanh
- ⬜ Bật/tắt nền phụ đề cho riêng từng câu
- ⬜ Khung kính mờ khi xuất lệch vài pixel so với xem trước (đo chữ theo font Windows)
- ⬜ Tự phát hiện vị trí phụ đề gốc tiếng Trung để che

## Hạ tầng / kiểm tra
- ✅ Sửa lỗi Whisper lặp câu nhắc thay vì nhận lời thoại
- 🚧 Server chạy ẩn khi `start.bat`, log ra `logs\` – chưa chạy thử
- ⬜ Kiểm tra lại `app.js` / `style.css`: có thay đổi lạ (ô số cạnh thanh trượt tab Phụ đề) do sửa song song

## Giai đoạn 6 – Âm thanh
- ⬜ Ducking (tự hạ nhạc nền khi có giọng)
- ⬜ Giảm ồn (`afftdn`), đổi cao độ
- ⬜ Dạng sóng âm trên timeline
- ⬜ Thư viện hiệu ứng âm thanh, đánh dấu beat

## Giai đoạn 7 – Kiểu Camtasia
- ⬜ Chú thích: mũi tên, khung, highlight
- ⬜ Zoom-n-pan vào vùng
- ⬜ Marker / chương, nhóm clip

## Giai đoạn 8 – Riêng cho reup
- ⬜ Nút "Biến đổi chống trùng lặp" một lần bấm
- ⬜ Xóa logo Douyin (`delogo`)
- ⬜ Khung viền / intro / outro thương hiệu
