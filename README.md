# Multi-Project SEO Agent Platform

## Hướng dẫn clone & build nhanh từ Git (máy mới)

```powershell
# 1. Clone đúng nhánh code sạch (không kèm dữ liệu dự án)
git clone -b schooldoagent https://github.com/phongnit6921/agent-content.git SchoolDoSEOAgent
cd SchoolDoSEOAgent

# 2. Tạo file cấu hình môi trường
Copy-Item .env.example .env

# 3. Cài đặt Backend (Python 3.12 + uv)
cd backend
uv venv --python 3.12 .venv
uv pip install --python .\.venv\Scripts\python.exe -e ".[dev]"

# 4. Cài đặt & build Frontend (Node.js)
cd ..\frontend
npm install
npm run build

# 5. Khởi chạy 1-chạm (tự chạy Backend + phục vụ Web Dashboard tại http://127.0.0.1:8000)
cd ..
.\Start_SEO_Agent.bat
```

> **Lưu ý cấu hình AI trong `.env`:**
> - **Dùng tài khoản CLI (không cần API key trả phí)**:
>   - `GEMINI_AUTH_MODE=antigravity` (cần cài và đăng nhập `agy login`) — hỗ trợ viết bài, brief và tạo ảnh `antigravity-nano-banana`.
>   - `CODEX_AUTH_MODE=chatgpt` (cần cài `npm install -g @openai/codex` và `codex login`) — hỗ trợ các tác vụ text Codex (`stage11_media_planner`, ...).
> - **Dùng API key**: điền `GEMINI_API_KEY` và/hoặc `CODEX_API_KEY` (bắt buộc nếu muốn tạo ảnh qua OpenAI `gpt-image-*`).
> - Trên PowerShell bị chặn `npm.ps1`, dùng `npm.cmd` thay cho `npm`.

---

Luồng viết duy nhất: **một lượt viết + QA code + người duyệt**. Xem [chi tiết và giới hạn](doc/fast_writing_flow.md).

Tài liệu [logic chi tiết 20 chặng: đầu vào, xử lý, đầu ra và các cổng duyệt](doc/agent_stage_logic.md).

Hướng dẫn [upload Keyword Planner CSV và kết nối Google Ads để lấy Search Volume](doc/google_ads_keyword_volume.md).

Nền tảng SEO Agent tự chủ đa dự án (**Multi-Project Isolation**, **Dual-AI: Gemini & Codex**, **Live API Only**, **Safe-by-Default**).

## Trạng thái hiện tại: Phase 6 (Hoàn thiện 6 Modules: Module 0 → Module 5 — FastAPI Backend & React Web Dashboard)
- **Monorepo Layout**: `config/`, `data/`, `backend/`, `frontend/`, `doc/`
- **SQLite (`data/system.db`)**: Quản lý Multi-Project Isolation (`projects`, `project_connectors`, `project_ai_routing`, `jobs`, `cost_logs`, `audit_logs`, `orchestrator_jobs`, `job_approvals`).
- **Dual-AI Router**: Hỗ trợ độc quyền `gemini` và `codex`, cấu hình qua `config/ai_routing.yaml`, hỗ trợ Structured Output, Auto-Fallback, Cost Logging & Budget Guardrail.
- **6 Shared Connectors**: `DataForSEO`, `GSC`, `GA4`, `WordPress` (Draft-only guardrail), `Scraper & PSI`, `Notify` (Telegram/Slack), cùng `BaseConnector` (Disk Cache TTL + Retry 3x Exponential Backoff) và `MCPBridge`.
- **Module 1 — SEO Strategy Agent (Chặng 1 → 7)**:
  - Pipeline A (Chặng 1 → 6): Site/Competitor Inventory + GSC 12m, Top-Down Topical Map Draft (**Checkpoint 1**), Keyword Research & Vietnamese NFC/Negative Scope Cleaning, SERP Overlap Clustering (`NetworkX` + `Louvain`) + Batch Intent/PageType, Topical Map Merge + Zero-Volume Authority + Cannibalization Rule Engine (`NEW`/`REFRESH`/`MERGE`/`KEEP`), Internal Link Matrix + Priority Score (0–100) + Cluster-First Sprint Roadmap JSON & CSV (**Checkpoint 2**).
  - Pipeline B (Chặng 7 On-Demand): Deep SERP Top 5 + PAA + AI Overview + Project-Isolated Knowledge Base Search → `ContentBrief` JSON & Markdown (`data/projects/{slug}/07_briefs/`).
- **Module 2 — Content & GEO/AEO Agent (Chặng 8 → 13)**:
  - Đọc cô lập `brand_voice.yaml`, `source_context.yaml` và `knowledge_base/` theo từng `project_id`.
  - Hỗ trợ 3 kịch bản `NEW`, `REFRESH` (cào `target_url`), `MERGE` (cào `target_url` + `cannibal_urls`), chống bịa số liệu bằng `[CẦN BỔ SUNG: ...]`, viết bản đầu **trong một lượt**, sửa bằng **exact text patches** trên bản hiện có và dùng lại ảnh/metadata, tối ưu tối ưu GEO/AEO (Key Takeaways, Answer-First 40–60 từ, Markdown Table, FAQ), QA bằng code trước người duyệt, chèn & hậu kiểm Internal Link chống URL bịa, lập kế hoạch & nén ảnh `.webp` (`placeholder` / `generate`), sinh & kiểm định Schema JSON-LD (`Article`/`FAQPage`/`HowTo`/`Service`), Pre-QA tự động và đẩy WordPress **chỉ ở trạng thái `draft`**.
- **Module 3 — Technical Audit & Performance Monitoring Agent (Chặng 14 → 18, Read-Only)**:
  - Giám sát GSC 2 khung thời gian (`prev` 28d vs 28d trước / `yoy`) + ghép GA4 sessions/conversions → gắn cờ `CRITICAL_DROP`, `CONTENT_DECAY`, `QUICK_WIN`, `CANNIBALIZATION`, `HEALTHY`.
  - Technical SEO Audit chỉ đọc (`HTTP_ERROR`, `REDIRECT_CHAIN`, `ORPHAN_PAGE`, `INDEXABILITY`, `ONPAGE_TECH`, `SCHEMA_ERROR`, `CWV_POOR`) kèm Mobile Core Web Vitals (giới hạn 5–10 URL đại diện).
  - Change Log & Impact Tracking mốc **14D / 30D / 60D** (URL Inspection giới hạn 20 URL/ngày), Radar đối thủ so sánh diff `sitemap.xml`, sinh `ActionTicket` (`REFRESH`/`MERGE`/`FIX_TECH`/`NEW_COMPETITOR_GAP`) nạp ngược vào Chặng 7 (Module 1), báo cáo tuần Markdown qua `AIRouter` (`stage18_executive_summary`) và cảnh báo Telegram/Slack.
- **Module 4 — QA Gatekeeper & Orchestrator (Chặng 19 & Control Plane)**:
  - State Machine 12 trạng thái lưu trong `data/system.db` (`orchestrator_jobs`, `job_approvals`), crash-safe và cô lập hoàn toàn theo `project_id`.
  - Giữ lọc trùng URL, ngân sách/ngày và các cổng kỹ thuật/duyệt trước CMS. Chỉ gọi AI sửa khi người dùng chủ động yêu cầu; không có vòng tự sửa.
  - QA duy nhất bằng code (Chặng 19): kiểm tra HTML, heading, metadata, độ dài, schema/FAQ, liên kết, từ cấm và placeholder; nguồn thiếu là lưu ý cho người duyệt. Không kiểm chứng claim, gọi AI judge, tự rút ngắn hoặc tự sửa metadata/bài. Báo cáo có `review_method="code"`, `overall_score=null`; mọi bản nháp được chuyển người duyệt.
  - Điều phối khép kín `M3 -> M1 -> M2 -> QA -> Approve (CLI / Telegram / Web UI) -> WordPress Draft -> M3 Change Log`.
- **Module 5 — Multi-Project Manager, FastAPI Backend & React Web Dashboard**:
  - **FastAPI Backend (`backend/src/api/`)**: 27 endpoints RESTful + Server-Sent Events (`/api/jobs/{job_id}/stream`) bọc quanh `ProjectService`, `AIRouter` (validate cứng chỉ `gemini` hoặc `codex`), `ConnectorFactory` và `SEOOrchestrator`; tự động che kín mọi credentials (`****`) trên API `GET`, hỗ trợ Soft Delete mặc định & Hard Delete yêu cầu xác nhận domain.
  - **React Web Dashboard (`frontend/`)**: React 18 + Vite + TypeScript + Tailwind CSS + Recharts + TanStack Query với App Shell (Sidebar Project Switcher + Topbar chi phí AI hôm nay + `+ Tạo Job mới`) và đầy đủ 6 màn hình: Tổng quan (Global Agent Ops & Project SEO Progress), Dự án & Cài đặt 4 Tab (Source Context, Credentials + Test Connection, Drag & Drop Knowledge Base + Brand Voice, Archive/Xóa an toàn), Không gian Chiến lược (Topical Map Bảng/Cây + duyệt CP1/CP2 + đẩy Job Queue), Trung tâm Duyệt bài (Split View 65/35 + highlight `[CẦN BỔ SUNG]` + Diff + SERP Snippet/JSON-LD + QA bằng code), Kỹ thuật & Cảnh báo (1-chạm Tạo Job Refresh, Tech Audit + CWV, Đối thủ mới), và Điều khiển Dual-AI Router (11 tác vụ ghi thẳng `config/ai_routing.yaml`) + Job Monitor SSE realtime.

## Cài đặt nhanh
```powershell
cd backend
uv venv --python 3.12 .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
```

## Các lệnh CLI kiểm tra (Phase 1)
```powershell
# Xem bảng phân bổ 11 tác vụ AI
.\.venv\Scripts\python.exe -m src.main ai-config

# Đổi AI provider/model cho một tác vụ
.\.venv\Scripts\python.exe -m src.main ai-set --task stage9_section_writer --provider codex --model gpt-5-codex

# Quản lý dự án (Multi-Project CRUD)
.\.venv\Scripts\python.exe -m src.main project create --name "My Site" --slug my-site --domain https://mysite.vn
.\.venv\Scripts\python.exe -m src.main project list
.\.venv\Scripts\python.exe -m src.main project show my-site

# Kiểm tra sức khỏe toàn hệ thống (2 AI + 6 Connectors)
.\.venv\Scripts\python.exe -m src.main doctor
.\.venv\Scripts\python.exe -m src.main doctor --project my-site

# Kiểm tra từng connector cho dự án
.\.venv\Scripts\python.exe -m src.main connector test dataforseo --project my-site
.\.venv\Scripts\python.exe -m src.main connector test wordpress --project my-site
```

## Các lệnh CLI Strategy Agent (Phase 2 — Module 1)
```powershell
# 1. Khởi tạo workspace cô lập & source_context.yaml cho dự án
.\.venv\Scripts\python.exe -m src.main init --project my-site --domain https://mysite.vn

# 2. Chạy Chặng 1 -> 2 và dừng ở Checkpoint 1 để duyệt 02_topical_map_draft.json
.\.venv\Scripts\python.exe -m src.main run --project my-site --to-stage 2

# 3. Tiếp tục Chặng 3 -> 6 và dừng ở Checkpoint 2 để duyệt Roadmap & lệnh MERGE/301
.\.venv\Scripts\python.exe -m src.main run --project my-site --from-stage 3 --to-stage 6

# 4. Chạy Chặng 7 (on-demand) xuất Content Brief JSON + Markdown cho Sprint 1 hoặc 1 node cụ thể
.\.venv\Scripts\python.exe -m src.main brief --project my-site --sprint 1
.\.venv\Scripts\python.exe -m src.main brief --project my-site --node-id node_001
```

## Các lệnh CLI Content & GEO Agent (Phase 3 — Module 2)
```powershell
# 1. Chạy Chặng 8 -> 13 cho 1 bài viết (xuất local vào data/projects/{slug}/08_articles/{article_slug}/)
.\.venv\Scripts\python.exe -m src.main write --project my-site --slug huong-dan-seo-2026

# 2. Chạy Chặng 8 -> 13 kèm sinh ảnh .webp và đẩy WordPress ở trạng thái DRAFT
.\.venv\Scripts\python.exe -m src.main write --project my-site --slug huong-dan-seo-2026 --image-mode generate --push-cms

# 3. Chạy trọn bộ bài viết đã có Brief trong Sprint 1
.\.venv\Scripts\python.exe -m src.main write-sprint --project my-site --sprint 1

# 4. Đẩy bài từ final_payload.json (sau khi biên tập viên chỉnh tay) lên WordPress DRAFT
.\.venv\Scripts\python.exe -m src.main publish-draft --project my-site --slug huong-dan-seo-2026
```

## Các lệnh CLI Technical & Data Agent (Phase 4 — Module 3, Read-Only)

Module 3 đã có [audit website đợt 1–3](doc/module3_phase23.md): tự lấy GSC/GA4/WordPress theo kết nối dự án, crawl frontier mặc định 5.000 URL, render/Inspection theo mẫu, diagnostics, GEO và recheck. Giao diện 9 tab với bảng tìm kiếm/lọc, evidence và CSV. Nguồn lỗi được ghi riêng và chỉ dùng bản lưu có timestamp; log/citation cần nguồn nhập riêng. Xem [phạm vi đợt 1 ban đầu](doc/module3_phase1.md).

```powershell
# 1. Chạy trọn bộ Chặng 14 -> 18 (GSC/GA4 + Tech Audit + Change Log + Competitor + Tickets + Weekly Report + Alert)
.\.venv\Scripts\python.exe -m src.main monitor --project my-site

# 2. Chỉ chạy Chặng 15 (Technical SEO Audit + Mobile Core Web Vitals)
.\.venv\Scripts\python.exe -m src.main audit --project my-site --with-cwv

# 3. Ghi nhận 1 URL vừa publish/refresh/merge vào change_log.json để theo dõi mốc 14/30/60 ngày
.\.venv\Scripts\python.exe -m src.main log-change --project my-site --url "https://mysite.vn/bang-gia/" --action REFRESH

# 4. Chỉ chạy Chặng 17 (quét diff sitemap.xml đối thủ)
.\.venv\Scripts\python.exe -m src.main watch-competitors --project my-site

# 5. Đẩy ngược Action Tickets của Module 3 vào Chặng 7 (Module 1) để sinh Content Brief REFRESH/MERGE
.\.venv\Scripts\python.exe -m src.main brief --project my-site --from-tickets ..\data\projects\my-site\09_monitoring\tickets\2026-12-19_action_tickets.json
```

## Các lệnh CLI QA Gatekeeper & Orchestrator (Phase 5 — Module 4)
```powershell
# 1. Nạp Action Tickets mới nhất từ M3 (lọc trùng 30 ngày, cảnh báo FIX_TECH) & chạy M1 -> M2 -> QA
.\.venv\Scripts\python.exe -m src.main orchestrate --project my-site --ingest-tickets

# 2. Nạp các bài Sprint 1 từ M1 vào hàng đợi Orchestrator và chạy tự động đến cổng QA
.\.venv\Scripts\python.exe -m src.main orchestrate --project my-site --sprint 1

# 3. Xem bảng Rich trạng thái Job Queue, điểm QA và chi phí AI hôm nay
.\.venv\Scripts\python.exe -m src.main status --project my-site

# 4. Mở giao diện duyệt bài tương tác trên CLI cho các job AWAITING_APPROVAL
.\.venv\Scripts\python.exe -m src.main review --project my-site

# 5. Duyệt nhanh 1 job -> đẩy WordPress Draft -> tự ghi Change Log cho Module 3
.\.venv\Scripts\python.exe -m src.main approve --project my-site --job-id job_20261219_huong-dan-seo-2026

# 6. Chạy Telegram Approval Bot (lắng nghe /status, /approve, /revise, /reject)
.\.venv\Scripts\python.exe -m src.main bot --project my-site --once
```

## Khởi chạy Web Dashboard & FastAPI Backend (Phase 6 — Module 5)
```powershell
# Terminal 1 — Khởi chạy FastAPI Backend (Swagger UI tại http://127.0.0.1:8000/docs)
cd backend
.\.venv\Scripts\uvicorn.exe src.api.server:app --reload --port 8000

# Terminal 2 — Khởi chạy React Web Dashboard (http://localhost:5173, tự proxy /api -> :8000)
cd frontend
npm install
npm run dev
```

## Chạy kiểm thử tự động & Build
```powershell
# Backend (pytest)
cd backend
.\.venv\Scripts\pytest.exe -v

# Frontend (TypeScript typecheck + Vite production build)
cd frontend
npm run build
```

## Kiểm soát token cho từng bài

- `MAX_JOB_AI_TOKENS=250000`: cộng token đầu vào + đầu ra qua các bước và vòng sửa; kiểm tra trước lượt gọi kế tiếp, kể cả tài khoản CLI báo USD bằng 0. Có dự trù ngữ cảnh CLI và đầu ra; số thực tế của một phản hồi có thể cao hơn dự trù.
- `MAX_STRATEGY_AI_TOKENS=2000000`: hạn mức riêng cho job `strategy_pipeline` (chặng 1–6) và `strategy_brief` (chặng 7 theo lô). Một brief trong job viết bài vẫn được cộng vào hạn mức của bài qua billing scope cha. Chặng 4 lưu kết quả phân loại từng lô tại `.stage4_intent_checkpoint.json`; chạy lại dùng kết quả khi prompt, cấu hình AI và schema không đổi. Các lô chạy trước bản sửa này chưa có checkpoint để khôi phục.
- `MAX_AI_PROMPT_CHARS=60000`: dừng prompt quá lớn; không cắt mất nội dung để lách kiểm tra.
- Thiếu nguồn/dữ liệu hoặc QA không cải thiện: chuyển `FAILED_NEEDS_HUMAN` với lý do cụ thể. Không tự viết lại toàn bài.
- Thanh trạng thái hiển thị token ghi nhận hôm nay bên cạnh USD; token có thể gồm ước lượng và không phải đối soát hóa đơn.

## Đối chiếu job và quản lý URL (21/12/2026)

Form tạo job có bước đối chiếu từ khóa với topical map và bài cũ trước chặng 7. Màn Chiến lược có tab **Toàn bộ URL**, theo dõi cả URL chưa phân loại, trang cấu trúc và URL lỗi. Chặng 2 đưa toàn bộ URL sống vào các lô phân tích; chặng 5–6 bổ sung bài cũ đủ bằng chứng dưới hành động KEEP. Xem [luồng xử lý, API, giới hạn và kiểm chứng](doc/strategy_alignment_and_url_coverage.md).

### Article latency and media

Article jobs use local link insertion, brief metadata and JSON-LD construction, and outline-based illustration planning. Images are deferred by default (`DEFER_ARTICLE_IMAGES=true`) and can be generated or uploaded in the Approval Center without rewriting the article. An explicit `image_mode="generate"` still supports integrated generation for CLI workflows. QA failures resume from the saved payload on Retry; accounting and revision counts are retained.

### Bộ bằng chứng dùng chung cho viết bài và QA

Chặng 8 lưu dữ kiện, nội dung nguồn đã đọc và bản text KB trong fact sheet dùng chung. LLM ở chặng 7/9 không bật tìm web riêng; yêu cầu số nguồn lấy đúng cấu hình dự án. QA chỉ tìm bổ sung theo claim thiếu bằng chứng, lưu kết quả theo phiên bản và tái sử dụng các cửa sổ chấm không đổi. Báo cáo chưa chấm toàn văn trả `overall_score=null` và hiển thị “Chưa chấm”, thay cho điểm 0. Xem [logic nguồn, cache và giới hạn](doc/agent_stage_logic.md).
