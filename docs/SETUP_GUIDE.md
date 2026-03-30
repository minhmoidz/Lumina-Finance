# 🚀 Lumina Finance — Hướng Dẫn Setup Backend + Kết Nối Frontend

## 📋 Yêu Cầu Hệ Thống

| Tool | Version | Download |
|------|---------|----------|
| **Docker Desktop** | ≥ 4.x | [docker.com/products/docker-desktop](https://www.docker.com/products/docker-desktop/) |
| **Python** | ≥ 3.12 | [python.org](https://www.python.org/downloads/) |
| **Flutter** | ≥ 3.x | Đã cài sẵn |
| **Git** | ≥ 2.x | Đã cài sẵn |

---

## 1️⃣ Cấu Hình File `.env`

File `.env` nằm tại: `lumina_finance_backend/.env`

### Các giá trị CẦN thay đổi:

```bash
# ⚠️ BẮT BUỘC thay đổi trong production
SECRET_KEY=your-random-secret-key          # Ít nhất 32 ký tự ngẫu nhiên
JWT_SECRET_KEY=your-jwt-random-secret-key  # Ít nhất 32 ký tự ngẫu nhiên

# ⚠️ BẮT BUỘC có để dùng AI
GEMINI_API_KEY=your-gemini-api-key-here    # Xem bước 2
```

### Các giá trị KHÔNG cần đổi (dev local):

```bash
# Docker Compose đã tự tạo PostgreSQL + Redis + MinIO
DATABASE_URL=postgresql+asyncpg://lumina:lumina_secret@localhost:5432/lumina_finance
REDIS_URL=redis://localhost:6379/0
S3_ENDPOINT_URL=http://localhost:9000
```

---

## 2️⃣ Lấy Gemini API Key (Miễn phí)

### Bước 1: Truy cập Google AI Studio
👉 [https://aistudio.google.com/apikey](https://aistudio.google.com/apikey)

### Bước 2: Đăng nhập Google Account

### Bước 3: Click **"Create API key"**
- Chọn project hoặc tạo mới
- Copy API key

### Bước 4: Dán vào file `.env`
```bash
GEMINI_API_KEY=AIzaSyBvGPM3EGWl0U2Vyg7BdQYR0ZDfXmXcIkk
```

> [!NOTE]
> **Free tier** của Gemini API cho phép:
> - 15 requests/minute (Gemini Flash)
> - 1,500 requests/day
> - Đủ dùng cho MVP/development

---

## 3️⃣ Khởi Động Backend (Docker)

### Bước 1: Mở terminal, navigate tới thư mục backend

```powershell
cd E:\stitch_t_khai_thu\lumina_finance_backend
```

### Bước 2: Khởi động toàn bộ services

```powershell
docker-compose up -d
```

Lệnh này tự động tạo:
- ✅ PostgreSQL (port 5432)
- ✅ Redis (port 6379)
- ✅ MinIO S3 (port 9000, console: 9001)
- ✅ FastAPI app (port 8000)
- ✅ Celery worker

### Bước 3: Kiểm tra services đã chạy

```powershell
docker-compose ps
```

Expected output:
```
lumina_db       running   0.0.0.0:5432->5432/tcp
lumina_redis    running   0.0.0.0:6379->6379/tcp
lumina_minio    running   0.0.0.0:9000->9000/tcp
lumina_api      running   0.0.0.0:8000->8000/tcp
lumina_worker   running
```

### Bước 4: Seed dữ liệu mặc định (tax rules)

```powershell
docker exec lumina_api python -m app.utils.seed_data
```

Output:
```
✅ Created rule: HKD_FOOD_56
✅ Created rule: HKD_RETAIL_47
✅ Created rule: HKD_MANUFACTURING_10
✅ Created rule: HKD_SERVICE_62
✅ Created rule: HKD_OTHER_99
🌱 Seed completed!
```

### Bước 5: Mở API docs

👉 **http://localhost:8000/docs** — Swagger UI (interactive)
👉 **http://localhost:8000/redoc** — ReDoc (readable)

---

## 4️⃣ Kết Nối Flutter ↔ Backend

### Cấu hình URL trong Flutter

File: `lumina_finance_app/lib/core/network/api_endpoints.dart`

```dart
class ApiEndpoints {
  // Android Emulator → dùng 10.0.2.2
  static const String baseUrl = 'http://10.0.2.2:8000/api/v1';
  
  // iOS Simulator → dùng localhost
  // static const String baseUrl = 'http://localhost:8000/api/v1';
  
  // Real device (cùng WiFi) → dùng IP máy tính
  // static const String baseUrl = 'http://192.168.1.xxx:8000/api/v1';
  
  // Production
  // static const String baseUrl = 'https://api.lumina.finance/api/v1';
}
```

> [!IMPORTANT]
> **Android Emulator** không thể truy cập `localhost` trực tiếp.
> Phải dùng `10.0.2.2` — đây là alias của máy host.

### Luồng dữ liệu

```
Flutter App (Dio)
    │
    ├─ POST /auth/login         → LoginScreen
    ├─ GET  /dashboard          → DashboardScreen  
    ├─ GET  /transactions       → TransactionsScreen
    ├─ POST /transactions       → AddTransactionScreen
    ├─ POST /transactions/confirm → TransactionDetailScreen
    ├─ POST /import/bank-csv    → ImportScreen
    ├─ GET  /ledger/S1          → LedgerScreen (tab S1)
    ├─ GET  /tax/estimate       → TaxFilingScreen
    ├─ POST /ai/ocr-receipt     → CameraScreen
    └─ POST /ai/insights       → NotificationsScreen
```

---

## 5️⃣ Test API (Quick Check)

### Health check
```powershell
curl http://localhost:8000/health
```

### Đăng ký user
```powershell
curl -X POST http://localhost:8000/api/v1/auth/register `
  -H "Content-Type: application/json" `
  -d '{"phone":"0912345678","full_name":"Test User","password":"123456","business_name":"Quán Test"}'
```

### Đăng nhập
```powershell
curl -X POST http://localhost:8000/api/v1/auth/login `
  -H "Content-Type: application/json" `
  -d '{"phone":"0912345678","password":"123456"}'
```

### Tạo giao dịch (cần Bearer token)
```powershell
curl -X POST http://localhost:8000/api/v1/transactions `
  -H "Authorization: Bearer YOUR_ACCESS_TOKEN" `
  -H "Content-Type: application/json" `
  -d '{"description":"Bán 50 ly cà phê","amount":2500000,"type":"income","category_label":"Bán hàng","payment_method":"cash","transaction_date":"2024-10-24T14:30:00+07:00"}'
```

### Ước tính thuế
```powershell
curl -X POST http://localhost:8000/api/v1/tax/estimate `
  -H "Authorization: Bearer YOUR_ACCESS_TOKEN" `
  -H "Content-Type: application/json" `
  -d '{"revenue":85000000,"industry_code":"56","year":2024}'
```

---

## 6️⃣ Cấu Trúc Tổng Quan

```
stitch_t_khai_thu/
├── lumina_finance_app/          ← Flutter Frontend
│   ├── lib/
│   │   ├── core/network/        ← 🆕 API Client (Dio)
│   │   ├── data/
│   │   │   ├── repositories/    ← 🔄 Real API (was mock)
│   │   │   └── services/        ← 🆕 AuthService
│   │   ├── domain/              ← Entities (unchanged)
│   │   └── presentation/        ← BLoCs + Screens
│   └── pubspec.yaml
│
└── lumina_finance_backend/      ← 🆕 FastAPI Backend
    ├── app/
    │   ├── core/                ← Config, DB, Security, DI
    │   ├── models/              ← 9 SQLAlchemy models
    │   ├── schemas/             ← Pydantic schemas
    │   ├── services/            ← TaxEngine, AI, etc.
    │   ├── api/v1/              ← 7 API routers
    │   └── workers/             ← Celery tasks
    ├── tests/                   ← pytest
    ├── docker-compose.yml       ← One-command deploy
    ├── .env                     ← ⚠️ Config here
    └── requirements.txt
```

---

## 7️⃣ Troubleshooting

| Vấn đề | Giải pháp |
|---------|-----------|
| `Connection Error` trên Flutter | Kiểm tra backend đang chạy: `docker-compose ps` |
| `10.0.2.2 refused` | Chỉ Android Emulator, real device dùng IP LAN |
| `401 Unauthorized` | Token hết hạn, app tự refresh hoặc re-login |
| Database error | `docker-compose down -v && docker-compose up -d` (reset DB) |
| Gemini 429 error | Vượt rate limit, chờ 1 phút hoặc upgrade plan |
| Port 8000 occupied | Đổi port trong docker-compose.yml |

---

## 8️⃣ Dừng Backend

```powershell
# Dừng tất cả services
docker-compose down

# Dừng và xóa data (reset hoàn toàn)
docker-compose down -v
```
