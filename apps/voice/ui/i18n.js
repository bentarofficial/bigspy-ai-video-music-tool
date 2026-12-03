/* Interface language (Tiếng Việt / English).
 *
 * The UI is written in Vietnamese. In English mode every Vietnamese UI string shown on screen
 * (text nodes + title/placeholder/aria-label/alt) is swapped for its English entry, including
 * content rendered later (toasts, cards, history) via a MutationObserver. User content is never
 * touched: textareas/inputs keep their values, and only exact dictionary matches are translated. */

const I18N = {
  lang: "vi",
  get locale() { return this.lang === "en" ? "en-US" : "vi-VN"; },
};

const EN = {
  // navigation / sidebar
  "Studio": "Studio", "Giọng đọc": "Voices", "Clone giọng": "Voice cloning", "Lịch sử": "History",
  "Cài đặt": "Settings", "Giới thiệu": "About", "Thư viện giọng": "Voice library",
  "Đã tạo miễn phí": "Created for free", "Đang khởi động…": "Starting…", "Kiểm tra cập nhật": "Check for updates",
  "Sẵn sàng": "Ready", "Chưa tải giọng đọc": "Voices not loaded", "Đang tải giọng đọc…": "Loading voices…",
  "Lỗi tải giọng đọc": "Couldn't load voices",
  // update bar
  "Đã có phiên bản mới": "A new version is available", "Cập nhật ngay": "Update now", "Để sau": "Later",
  // studio
  "Dự án chưa đặt tên": "Untitled project", "Tên dự án": "Project name", "Tạo giọng nói": "Generate speech",
  "Dừng": "Stop", "Nhập file": "Import file", "Nhập file .txt, .docx, .srt": "Import a .txt, .docx or .srt file",
  "Cười": "Laugh", "Thở dài": "Sigh", "Hắng giọng": "Clear throat", "Ngắt đoạn": "Split",
  "Chèn tiếng cười": "Insert a laugh", "Chèn tiếng thở dài": "Insert a sigh", "Chèn tiếng hắng giọng": "Insert a throat clear",
  "Tách đoạn tại con trỏ (tạo khoảng nghỉ)": "Split the paragraph at the cursor (adds a pause)",
  "Xoá hết": "Clear all", "Xoá toàn bộ": "Clear everything",
  "tách đoạn ·": "split ·", "xuống dòng ·": "new line ·", "tạo giọng ·": "generate ·", "phím tắt": "shortcuts",
  "Bắt đầu bằng một câu chuyện": "Start with a story",
  "Gõ hoặc dán văn bản, nhập file, hoặc thử một mẫu bên dưới.": "Type or paste text, import a file, or try a sample below.",
  "Bản tin": "News", "Giọng đọc tin tức rõ ràng": "Clear news-reading voice",
  "Kể chuyện": "Storytelling", "Chậm rãi, giàu cảm xúc": "Slow and expressive",
  "Quảng cáo": "Ads", "Năng động, cuốn hút": "Energetic and catchy",
  "Bắt đầu trang trống": "Start with a blank page", "Thêm đoạn": "Add paragraph",
  "Nhập hoặc dán văn bản tại đây…": "Type or paste your text here…", "Đoạn tiếp theo…": "Next paragraph…",
  "Nghe đoạn này": "Play this paragraph", "Tạo lại đoạn này (bản khác)": "Regenerate this paragraph (new take)",
  "Chọn bản đọc ưng nhất": "Pick your favourite take", "Xoá đoạn": "Delete paragraph",
  "Chưa tạo giọng": "Not generated yet", "Đang tạo…": "Generating…", "Đã có giọng": "Generated", "Lỗi": "Error",
  "đã sẵn sàng": "ready", "—": "—",
  // right panel
  "Đang tải giọng đọc…": "Loading voices…", "Đổi giọng": "Change voice", "Tinh chỉnh": "Fine-tune", "Đặt lại": "Reset",
  "Tốc độ": "Speed", "Chậm": "Slow", "Nhanh": "Fast", "Cao độ": "Pitch", "Trầm": "Low", "Cao": "High",
  "Độ biểu cảm": "Expressiveness", "Ổn định": "Steady", "Giàu cảm xúc": "Expressive",
  "Khoảng nghỉ": "Pauses", "Liền mạch": "Tight", "Thong thả": "Relaxed",
  "Âm lượng": "Volume", "Nhỏ": "Quiet", "Lớn": "Loud",
  "Tốc độ, cao độ, âm lượng áp dụng tức thì. Biểu cảm và khoảng nghỉ cần tạo lại giọng.":
    "Speed, pitch and volume apply instantly. Expressiveness and pauses need the speech to be regenerated.",
  "Xuất file": "Export", "Chuẩn hoá âm lượng": "Normalise loudness", "Nghe thử": "Preview",
  // voice tags & purposes
  "Nổi bật": "Featured", "Giọng của tôi": "My voices", "Nam": "Male", "Nữ": "Female",
  "Miền Bắc": "Northern", "Miền Trung": "Central", "Miền Nam": "Southern",
  "Review": "Review", "Vlog": "Vlog", "Sách nói": "Audiobook", "Đọc tin": "News", "Thuyết minh": "Narration",
  "Đọc truyện": "Story reading",
  // voices page
  "Bấm": "Press", "để nghe thử, bấm vào thẻ để chọn.": "to preview, click a card to select it.",
  "Tìm giọng…": "Search voices…", "Tất cả": "All", "♥ Yêu thích": "♥ Favourites",
  "Mọi giới tính": "Any gender", "Mọi miền": "Any region",
  "Yêu thích": "Favourite", "Đổi hình đại diện": "Change picture", "Xoá giọng": "Delete voice",
  "Không có giọng nào khớp bộ lọc.": "No voices match these filters.",
  "Clone giọng": "Voice cloning",
  // clone page
  "Clone giọng nói": "Clone a voice", "Tạo giọng đọc riêng từ một đoạn ghi âm ngắn.": "Create your own voice from a short recording.",
  "Bấm để chọn hoặc kéo thả file giọng mẫu vào đây": "Click to choose, or drop a voice sample here",
  "WAV, MP3, FLAC, M4A · tốt nhất 3–8 giây, một người nói, ít tạp âm": "WAV, MP3, FLAC, M4A · best 3–8 seconds, one speaker, little noise",
  "Tên giọng": "Voice name", "Ví dụ: Giọng MC Lan Anh": "e.g. My narrator voice", "Tự lọc tạp âm": "Remove background noise",
  "Tôi xác nhận đây là giọng của tôi hoặc đã được chủ giọng đồng ý cho sử dụng.":
    "I confirm this is my own voice, or that its owner has agreed to its use.",
  "Tạo giọng": "Create voice", "Đang phân tích giọng…": "Analysing voice…",
  "Mẹo để giọng clone giống nhất": "Tips for the closest clone",
  "Thu ở phòng yên tĩnh, micro cách miệng khoảng một gang tay.": "Record in a quiet room, about a hand's width from the microphone.",
  "Đọc tự nhiên một câu hoàn chỉnh, đúng phong cách bạn muốn dùng.": "Read one full sentence naturally, in the style you want to use.",
  "Tránh nhạc nền, tiếng vang và nhiều người nói cùng lúc.": "Avoid background music, echo and several people talking.",
  "File hơi ngắn: nên dùng đoạn ghi âm từ 3 giây trở lên.": "This file is short: use a recording of 3 seconds or more.",
  "File dài: app chỉ dùng khoảng 8 giây đầu sau khi lọc.": "Long file: only about the first 8 seconds are used after cleaning.",
  // history
  "Tìm trong lịch sử…": "Search history…", "Xoá tất cả": "Delete all", "Không tìm thấy.": "Nothing found.",
  "Chưa có file nào. Tạo giọng nói đầu tiên trong Studio nhé!": "No files yet. Create your first speech in the Studio!",
  "Mở lại trong Studio": "Reopen in Studio", "Lưu file": "Save file", "Mở thư mục": "Open folder", "Xoá": "Delete",
  // player
  "Chưa có âm thanh": "No audio yet", "Tạo giọng nói để nghe tại đây": "Generate speech to listen here",
  "Phát / Dừng (Space)": "Play / Pause (Space)", "Tốc độ nghe": "Playback speed", "Tải phụ đề SRT": "Download SRT subtitles",
  "Tải về": "Download",
  // settings
  "Mọi thiết lập chỉ lưu trên máy này.": "All settings stay on this computer.",
  "Ngôn ngữ": "Language", "Ngôn ngữ giao diện của app.": "Language of the app's interface.",
  "Giao diện": "Theme", "Tối, sáng hoặc theo Windows.": "Dark, light or follow Windows.",
  "Tối": "Dark", "Sáng": "Light", "Theo Windows": "Follow Windows",
  "Định dạng mặc định khi tải về": "Default download format", "Có thể đổi nhanh ở cột phải của Studio.": "You can also change it in the Studio's right panel.",
  "Tự kiểm tra bản cập nhật": "Check for updates automatically",
  "Khi mở app, hỏi GitHub xem có phiên bản mới không. Không gửi dữ liệu nào của bạn.":
    "When the app opens, ask GitHub whether a new version exists. None of your data is sent.",
  "Bộ nhớ đệm giọng đọc": "Voice cache",
  ". Giúp nghe lại và đổi tốc độ tức thì; tự dọn file cũ hơn 30 ngày hoặc khi quá 2 GB.":
    ". Lets you replay and change speed instantly; files older than 30 days or beyond 2 GB are cleaned automatically.",
  "Dọn ngay": "Clean now", "Thư mục dữ liệu": "Data folder", "File đã tạo": "Created files", "Dữ liệu": "Data",
  "Nhật ký lỗi": "Error log", "Gửi kèm file này khi báo lỗi để được hỗ trợ nhanh hơn.": "Attach this file when reporting a problem.",
  "Mở thư mục log": "Open log folder",
  // about
  "Phiên bản": "Version", "Phòng thu giọng đọc tiếng Việt chạy ngay trên máy bạn.": "A Vietnamese voice studio that runs right on your computer.",
  "Miễn phí · Không giới hạn · Riêng tư.": "Free · Unlimited · Private.", "Miễn phí · Không giới hạn · Riêng tư": "Free · Unlimited · Private",
  "Trang GitHub": "GitHub page", "Báo lỗi": "Report a problem", "Riêng tư": "Privacy",
  "Văn bản, giọng mẫu và file âm thanh của bạn": "Your text, voice samples and audio files",
  "không rời khỏi máy này": "never leave this computer",
  ". App chỉ dùng mạng cho hai việc: tải model giọng đọc ở lần chạy đầu và kiểm tra bản cập nhật (có thể tắt trong Cài đặt).":
    ". The app only goes online for two things: downloading the voice model on first run, and checking for updates (can be turned off in Settings).",
  "Sử dụng có trách nhiệm": "Responsible use",
  "Chỉ clone giọng của chính bạn hoặc của người đã đồng ý. Không dùng giọng tổng hợp để mạo danh, lừa đảo hay gây hiểu nhầm. File tạo ra có gắn dấu nhận biết (watermark) không nghe thấy, giúp phát hiện đây là giọng tổng hợp.":
    "Only clone your own voice or the voice of someone who has agreed. Never use synthetic voices to impersonate, deceive or mislead. Generated files carry an inaudible watermark that identifies them as synthetic speech.",
  "Ghi công": "Credits",
  "Giọng đọc AI tiếng Việt": "Vietnamese AI voices",
  "Voice Studio là phần mềm mã nguồn mở theo giấy phép": "Voice Studio is open-source software under the",
  ": bạn được dùng, sửa và chia sẻ miễn phí; ai phát hành lại (kể cả bản đã sửa) phải công khai mã nguồn theo cùng giấy phép.":
    " licence: you may use, modify and share it for free; anyone who redistributes it (including modified versions) must publish the source under the same licence.",
  "Engine giọng nói": "Speech engine",
  "của Phạm Nguyễn Ngọc Bảo (Apache-2.0), codec MOSS-Audio-Tokenizer, phiên âm sea-g2p, ONNX Runtime, pywebview, FFmpeg (GPL, chạy như chương trình riêng), python-docx. Chi tiết trong file":
    "by Phạm Nguyễn Ngọc Bảo (Apache-2.0), MOSS-Audio-Tokenizer codec, sea-g2p phonemiser, ONNX Runtime, pywebview, FFmpeg (GPL, run as a separate program), python-docx. Details in",
  "đi kèm.": "(included).",
  // welcome
  "Đang chuẩn bị giọng đọc…": "Preparing voices…",
  "Đang chuẩn bị giọng đọc… Lần đầu app cần mạng để tải giọng (khoảng 600 MB).": "Preparing voices… The first run needs internet to download them (about 600 MB).",
  "Đang tải giọng đọc lần đầu (khoảng 600 MB). Việc này chỉ diễn ra một lần…": "Downloading voices for the first time (about 600 MB). This only happens once…",
  // dialogs, shortcuts, tour
  "Huỷ": "Cancel", "Đồng ý": "OK", "Đóng": "Close", "Phím tắt": "Keyboard shortcuts",
  "Phát / dừng (khi không gõ chữ)": "Play / pause (when not typing)", "Tách đoạn tại con trỏ": "Split the paragraph at the cursor",
  "Xuống dòng trong đoạn": "New line inside a paragraph", "ở đầu đoạn": "at the start of a paragraph",
  "Gộp với đoạn trước": "Merge with the previous paragraph",
  "Hoàn tác (chữ trong đoạn, hoặc thao tác xoá/tách/gộp đoạn)": "Undo (text in a paragraph, or delete/split/merge)",
  "Tải file âm thanh về": "Download the audio file", "Mở bảng này": "Open this list",
  "Thả file vào đây": "Drop the file here", "Thả file giọng mẫu vào đây": "Drop a voice sample here",
  "Thả file văn bản (.txt, .docx, .srt) hoặc file giọng mẫu": "Drop a text file (.txt, .docx, .srt) or a voice sample",
  "Bỏ qua": "Skip", "Tiếp": "Next", "Bắt đầu": "Get started",
  "1. Nhập văn bản": "1. Enter your text", "2. Chọn giọng và tinh chỉnh": "2. Pick a voice and fine-tune", "3. Tạo giọng nói": "3. Generate speech",
  "Gõ, dán hoặc kéo thả file vào đây. Mỗi đoạn được tạo giọng riêng, sửa đoạn nào chỉ tạo lại đoạn đó.":
    "Type, paste or drop a file here. Each paragraph is generated separately, so editing one only regenerates that one.",
  "Đổi giọng, chỉnh tốc độ, cao độ, âm lượng. Tốc độ và cao độ áp dụng ngay, không phải chờ.":
    "Change the voice and adjust speed, pitch and volume. Speed and pitch apply instantly, no waiting.",
  "Bấm để tạo (hoặc Ctrl+Enter). Nghe ở thanh dưới cùng rồi bấm Tải về để lưu MP3 hoặc WAV.":
    "Click to generate (or Ctrl+Enter). Listen in the bottom bar, then click Download to save MP3 or WAV.",
  "Xoá toàn bộ văn bản?": "Clear all text?",
  "Các đoạn văn bản trong dự án này sẽ bị xoá (có thể hoàn tác bằng Ctrl+Z). File đã tạo vẫn còn trong Lịch sử.":
    "All paragraphs in this project will be removed (Ctrl+Z undoes it). Files you created stay in History.",
  "Xoá giọng?": "Delete voice?", "Xoá file này?": "Delete this file?", "File âm thanh và phụ đề sẽ bị xoá khỏi máy.": "The audio and subtitle files will be deleted from this computer.",
  "Xoá toàn bộ lịch sử?": "Delete the whole history?", "Dọn bộ nhớ đệm?": "Clean the cache?",
  "Xoá các bản giọng đã tạo sẵn và bản nghe thử. File bạn đã tải về và Lịch sử không bị ảnh hưởng; lần tới các đoạn sẽ phải tạo lại.":
    "Removes generated paragraph audio and previews. Your downloaded files and History are not affected; paragraphs will need to be generated again.",
  "Hình đại diện cho giọng": "Voice picture", "Đổi kiểu hình vẽ": "Next illustration", "Chọn ảnh từ máy…": "Choose an image…", "Về mặc định": "Reset to default",
  "Dùng bản này": "Use this take",
  // toasts & errors
  "Hoàn tác": "Undo", "Đã hoàn tác": "Undone", "Không còn thao tác để hoàn tác": "Nothing left to undo",
  "Đã xoá đoạn": "Paragraph deleted", "Đã xoá hết": "Everything cleared", "Đã xoá giọng": "Voice deleted",
  "Đã dừng": "Stopped", "Đã tạo xong giọng nói": "Speech is ready", "Đã dọn bộ nhớ đệm": "Cache cleaned",
  "Đã đổi sang bản đọc bạn chọn": "Switched to the take you picked", "Đã lưu": "Saved",
  "Hãy nhập văn bản trước": "Please enter some text first", "Giọng đọc chưa sẵn sàng": "Voices aren't ready yet",
  "Hãy chọn file giọng mẫu": "Please choose a voice sample", "Hãy đặt tên cho giọng": "Please name the voice",
  "Bạn cần xác nhận quyền sử dụng giọng nói": "Please confirm you have the right to use this voice",
  "File không có nội dung chữ": "This file contains no text", "File quá lớn (tối đa 60 MB)": "File is too large (max 60 MB)",
  "Chỉ nhận file âm thanh (WAV, MP3, FLAC, M4A, OGG) hoặc văn bản (TXT, DOCX, SRT)": "Only audio (WAV, MP3, FLAC, M4A, OGG) or text (TXT, DOCX, SRT) files are accepted",
  "Còn đoạn chưa tạo giọng. Bấm “Tạo giọng nói” trước.": "Some paragraphs aren't generated yet. Click “Generate speech” first.",
  "Đoạn này mới có một bản. Bấm nút xúc xắc để tạo thêm bản khác.": "This paragraph has only one take. Click the dice button to make another.",
  "Lỗi không xác định": "Unknown error",
  "Ổ đĩa đã đầy. Hãy giải phóng dung lượng rồi thử lại.": "The disk is full. Free up some space and try again.",
  "Không kết nối được mạng. Lần đầu dùng app cần mạng để tải giọng đọc; các lần sau dùng được khi mất mạng.":
    "No internet connection. The first run needs internet to download the voices; after that the app works offline.",
  "Chưa tải xong giọng đọc. Hãy kết nối mạng và mở lại app.": "The voices haven't finished downloading. Connect to the internet and reopen the app.",
  "Không đọc được file âm thanh này. Hãy thử file WAV hoặc MP3 khác.": "Couldn't read this audio file. Try another WAV or MP3.",
  "Không có quyền ghi vào thư mục này. Hãy chọn thư mục khác.": "No permission to write to this folder. Choose another one.",
  "Lỗi khi xử lý âm thanh. Hãy thử lại; nếu vẫn lỗi, gửi file log trong Cài đặt.": "Audio processing failed. Try again; if it keeps failing, send the log file from Settings.",
  // errors raised by the Python side
  "Chưa có văn bản để đọc": "There is no text to read", "Hãy chọn giọng đọc": "Please choose a voice",
  "Tên giọng không được để trống": "The voice name can't be empty", "Đã có giọng trùng tên": "A voice with this name already exists",
  "Còn đoạn chưa được tạo giọng": "Some paragraphs haven't been generated", "Bản đọc không hợp lệ": "Invalid take",
  "Định dạng file không hỗ trợ": "Unsupported file format", "Liên kết không hợp lệ": "Invalid link",
  "Chỉ cập nhật được khi chạy bản đã cài (.exe)": "Updates only work in the installed app (.exe)",
  "File cập nhật tải về bị lỗi (sai mã kiểm tra). Hãy thử lại.": "The downloaded update is corrupted (checksum mismatch). Please try again.",
  // style words used in voice descriptions
  "tự nhiên": "natural", "kể chuyện": "storytelling", "tin tức": "news", "đọc truyện": "story reading",
};

// Strings with variable parts. Replacement may be a function; nested pieces are translated with T().
const EN_PATTERNS = [
  [/^≈ (.+)$/, (m, a) => "≈ " + T(a)],
  [/^chờ tạo ≈ (.+)$/, (m, a) => "wait ≈ " + T(a)],
  [/^(\d+) phút (\d+) giây$/, "$1 min $2 s"],
  [/^([\d.,]+) giây$/, "$1 s"],
  [/^([\d.,]+) phút$/, "$1 min"],
  [/^([\d.,]+) ký tự$/, "$1 characters"],
  [/^([\d.,]+) ký tự · (\d+) file$/, "$1 characters · $2 files"],
  [/^(\d+) file đã tạo$/, "$1 files created"],
  [/^(\d+) file âm thanh sẽ bị xoá vĩnh viễn khỏi máy\.$/, "$1 audio files will be permanently deleted from this computer."],
  [/^Đang dùng (.+) \((\d+) file\)$/, "Using $1 ($2 files)"],
  [/^Đã chọn giọng (.+)$/, "Selected voice $1"],
  [/^Đã nhập (\d+) đoạn từ (.+)$/, "Imported $1 paragraphs from $2"],
  [/^Đã tạo giọng "(.+)"\. Đang tạo câu nghe thử…$/, 'Voice "$1" created. Making a preview…'],
  [/^Bạn đang dùng bản mới nhất \(v(.+)\)$/, "You're on the latest version (v$1)"],
  [/^Chọn hình cho "(.+)"\.$/, 'Choose a picture for "$1".'],
  [/^Giọng "(.+)" và file mẫu của nó sẽ bị xoá khỏi máy\.$/, 'The voice "$1" and its sample file will be deleted from this computer.'],
  [/^Đoạn (\d+)$/, "Paragraph $1"],
  [/^Các bản đọc của đoạn (\d+)$/, "Takes of paragraph $1"],
  [/^Bản (\d+) · đang dùng$/, "Take $1 · in use"],
  [/^Bản (\d+)$/, "Take $1"],
  [/^Phong cách (.+)$/, (m, a) => T(a).replace(/^./, (c) => c.toUpperCase()) + " style"],
  [/^Đã lưu (.+)$/, "Saved $1"],
  [/^Lỗi khi tạo giọng: (.*)$/, (m, a) => "Generation failed: " + T(a)],
  [/^Không kiểm tra được cập nhật: (.*)$/, (m, a) => "Couldn't check for updates: " + T(a)],
  [/^Không tải được giọng đọc: (.*)\. Kiểm tra kết nối mạng ở lần chạy đầu rồi mở lại app\.$/, "Couldn't load the voices: $1. Check your internet connection on first run, then reopen the app."],
  [/^Giọng (nam|nữ)( miền (Bắc|Trung|Nam))?(, phong cách ([^.]+))?\.( Hợp với (.+)\.)?$/, (m, g, _r, region, _s, style, _u, use) => {
    const who = g === "nam" ? "male" : "female";
    const reg = region ? { Bắc: "Northern", Trung: "Central", Nam: "Southern" }[region] + " " : "";
    const st = style ? `, ${T(style)} style` : "";
    const fit = use ? ` Good for ${use.split(", ").map((u) => T(u.replace(/^./, (c) => c.toUpperCase())).toLowerCase()).join(", ")}.` : "";
    return `${reg}Vietnamese ${who} voice${st}.${fit}`;
  }],
  [/^Giọng bạn đã clone từ file mẫu\.$/, "A voice you cloned from a sample."],
];

function T(s) {
  if (I18N.lang !== "en" || s == null) return s;
  const str = String(s), key = str.trim().replace(/\s+/g, " ");
  if (!key) return str;
  let out = EN[key];
  if (out === undefined) {
    for (const [re, rep] of EN_PATTERNS) {
      if (re.test(key)) { out = key.replace(re, rep); break; }
    }
  }
  if (out === undefined) return str;
  const lead = str.match(/^\s*/)[0], trail = str.match(/\s*$/)[0];
  return lead + out + trail;
}

/* ---------- DOM translation ---------- */
const I18N_ATTRS = ["title", "placeholder", "aria-label", "alt"];
const SKIP_TAGS = new Set(["SCRIPT", "STYLE", "TEXTAREA", "INPUT", "CANVAS", "svg", "SVG", "CODE", "KBD"]);

function _skip(node) {
  for (let el = node.nodeType === 1 ? node : node.parentElement; el; el = el.parentElement) {
    if (SKIP_TAGS.has(el.tagName) || el.hasAttribute?.("data-no-i18n")) return true;
  }
  return false;
}
function _text(node) {
  if (_skip(node)) return;
  if (node.__shown !== node.nodeValue) node.__vi = node.nodeValue;  // app wrote new source text
  const next = I18N.lang === "en" ? T(node.__vi) : node.__vi;
  if (node.nodeValue !== next) node.nodeValue = next;
  node.__shown = next;
}
function _attrs(el) {
  if (_skip(el) && !/^(INPUT|TEXTAREA)$/.test(el.tagName)) return;
  el.__viAttr = el.__viAttr || {};
  el.__shownAttr = el.__shownAttr || {};
  for (const a of I18N_ATTRS) {
    if (!el.hasAttribute(a)) continue;
    const cur = el.getAttribute(a);
    if (el.__shownAttr[a] !== cur) el.__viAttr[a] = cur;
    const next = I18N.lang === "en" ? T(el.__viAttr[a]) : el.__viAttr[a];
    if (cur !== next) el.setAttribute(a, next);
    el.__shownAttr[a] = next;
  }
}
function translateTree(root = document.body) {
  if (!root) return;
  if (root.nodeType === 3) return _text(root);
  if (root.nodeType !== 1) return;
  _attrs(root);
  const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
  for (let n = w.nextNode(); n; n = w.nextNode()) (n.nodeType === 3 ? _text(n) : _attrs(n));
}
let _busy = false;
const _observer = new MutationObserver((muts) => {
  if (_busy) return;
  _busy = true;
  try {
    for (const m of muts) {
      if (m.type === "childList") m.addedNodes.forEach(translateTree);
      else if (m.type === "characterData") _text(m.target);
      else if (m.type === "attributes") _attrs(m.target);
    }
  } finally { _busy = false; }
});

function setLanguage(lang) {
  I18N.lang = lang === "en" ? "en" : "vi";
  document.documentElement.lang = I18N.lang;
  document.documentElement.classList.remove("i18n-pending");
  _busy = true;
  try { translateTree(document.body); } finally { _busy = false; }
  document.querySelectorAll("[data-lang]").forEach((b) => b.classList.toggle("on", b.dataset.lang === I18N.lang));
}
function startI18n(lang) {
  setLanguage(lang);
  _observer.observe(document.body, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: I18N_ATTRS });
}
function defaultLanguage() {
  return "en";  // English by default; users switch to Tiếng Việt with VI | EN or in Settings
}
