# Hướng dẫn Clone, Cài đặt & Build SchoolDoSEOAgent

Tài liệu này hướng dẫn dựng lại dự án **SchoolDoSEOAgent** từ mã nguồn sạch trên GitHub (không kèm dữ liệu dự án `data/`).

## 1. Yêu cầu môi trường
- **Git**
- **Python 3.12+** và **[uv](https://docs.astral.sh/uv/)** (khuyến nghị để tạo `.venv` nhanh)
- **Node.js 18+** (kèm `npm`)
- *(Tùy chọn)* **Google Antigravity CLI (`agy`)** hoặc **OpenAI Codex CLI (`@openai/codex`)** nếu dùng chế độ tài khoản CLI thay cho API key.

## 2. Clone mã nguồn
```powershell
git clone -b schooldoagent https://github.com/phongnit6921/agent-content.git SchoolDoSEOAgent
cd SchoolDoSEOAgent
```

## 3. Cấu hình biến môi trường (`.env`)
```powershell
Copy-Item .env.example .env
```

Mở `.env` và cấu hình AI provider theo nhu cầu:

### Cách A — Dùng tài khoản CLI (không cần API key trả phí)
```env
GEMINI_AUTH_MODE=antigravity
CODEX_AUTH_MODE=chatgpt
IMAGE_MODE=generate
IMAGE_PROVIDER=gemini_imagen
```
- **Antigravity CLI (`agy`)**: cài và đăng nhập `agy login` (hỗ trợ Content Brief, viết bài và tạo ảnh qua `antigravity-nano-banana`).
- **Codex CLI (`@openai/codex`)**: cài bằng `npm install -g @openai/codex` và đăng nhập `codex login` (hỗ trợ tác vụ text như `stage11_media_planner`).

### Cách B — Dùng API key trực tiếp
```env
GEMINI_AUTH_MODE=api_key
GEMINI_API_KEY=your_key_here

CODEX_AUTH_MODE=api_key
CODEX_API_KEY=your_key_here
```
> Lưu ý: Tạo ảnh qua OpenAI (`openai_dalle` / `gpt-image-*`) trong `backend/src/clients/image_client.py` bắt buộc cần `CODEX_API_KEY` (chưa gọi qua `codex` CLI).

## 4. Cài đặt Backend (`backend\.venv`)
```powershell
cd backend
uv venv --python 3.12 .venv
uv pip install --python .\.venv\Scripts\python.exe -e ".[dev]"
cd ..
```

## 5. Cài đặt & Build Frontend (`frontend\dist`)
```powershell
cd frontend
npm install
npm run build
cd ..
```
> Trên Windows PowerShell nếu bị lỗi ExecutionPolicy với `npm.ps1`, hãy dùng **`npm.cmd install`** và **`npm.cmd run build`**.

## 6. Khởi chạy ứng dụng
Cách nhanh nhất (Windows):
```powershell
.\Start_SEO_Agent.bat
```
Script sẽ tự động:
1. Kiểm tra `backend\.venv\Scripts\python.exe`.
2. Dọn tiến trình SEO Agent cũ đang chiếm cổng `8000` (nếu có).
3. Build lại `frontend\dist` nếu mã nguồn `frontend\src` mới hơn.
4. Khởi chạy FastAPI + Web Dashboard tại `http://127.0.0.1:8000` (Swagger API Docs: `http://127.0.0.1:8000/docs`).

Chạy thủ công để phát triển (dev mode):
```powershell
# Terminal 1 — Backend
cd backend
.\.venv\Scripts\uvicorn.exe src.api.server:app --reload --port 8000

# Terminal 2 — Frontend (tự proxy /api -> :8000)
cd frontend
npm run dev
```

## 7. Kiểm tra sau khi build
```powershell
# Kiểm tra cấu hình Dual-AI & CLI
cd backend
.\.venv\Scripts\python.exe -m src.main ai-config
.\.venv\Scripts\python.exe -m src.main doctor

# Kiểm thử tự động backend
.\.venv\Scripts\pytest.exe -v

# Kiểm tra TypeScript & build frontend
cd ..\frontend
npm run build
```

## 8. Ghi chú về dữ liệu dự án (`data/`)
- Nhánh `schooldoagent` **không chứa** thư mục `data/`, `.env`, `system.db*`, backups hay credentials.
- Khi khởi chạy lần đầu, hệ thống tự tạo database SQLite mới tại `data/system.db`.
- Tạo dự án mới trực tiếp trên Web Dashboard (**Dự án & Cài đặt**) hoặc bằng CLI:
  ```powershell
  cd backend
  .\.venv\Scripts\python.exe -m src.main project create --name "My Site" --slug my-site --domain https://mysite.vn
  ```
- **Lưu ý Windows `MAX_PATH`**: Tránh đặt dự án ở đường dẫn quá sâu nếu tên bài viết/ảnh dài (có thể gặp giới hạn 260 ký tự của Windows).
