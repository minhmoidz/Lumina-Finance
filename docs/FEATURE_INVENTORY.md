# 📋 Lumina Finance — Danh Sách Tính Năng Toàn Bộ Dự Án

---

## 🖥️ FRONTEND (Flutter) — 10 Screens

| # | Screen | File | Mô tả | Trạng thái |
|---|--------|------|--------|------------|
| 1 | **Login / Register** | `auth/login_screen.dart` | Đăng nhập SĐT + mật khẩu, đăng ký, Google Sign-in | ✅ UI + ✅ API |
| 2 | **Dashboard** | `dashboard/dashboard_screen.dart` | Hero card ngưỡng thuế, biểu đồ doanh thu 6 tháng, tài khoản liên kết, quick actions, skeleton loading | ✅ UI + ✅ API |
| 3 | **Transactions List** | `transactions/transactions_screen.dart` | Danh sách GD, filter theo loại (thu/chi) + trạng thái (chờ/xác nhận), pull-to-refresh | ✅ UI + ✅ API |
| 4 | **Add Transaction** | `transactions/add_transaction_screen.dart` | Form thêm GD: số tiền, danh mục, mô tả, ngày, phương thức thanh toán, đính kèm hóa đơn | ✅ UI + ⚠️ Chưa gọi API |
| 5 | **Transaction Detail** | `transactions/transaction_detail_screen.dart` | Chi tiết GD: số tiền, timeline trạng thái, nút xác nhận/từ chối, chia sẻ | ✅ UI + ⚠️ Chưa gọi API |
| 6 | **Camera / OCR** | `camera/camera_screen.dart` | Chụp hóa đơn, khung scan, OCR result sheet (mock), import flow | ✅ UI + ⚠️ Mock data |
| 7 | **Import Bank** | `import/import_screen.dart` | Import sao kê CSV/Excel, preview giao dịch, multi-bank support | ✅ UI + ✅ API |
| 8 | **Ledger (Sổ sách)** | `ledger/ledger_screen.dart` | 3 tabs: S1 (Doanh thu), S6 (Tiền mặt), S7 (Ngân hàng), tổng hợp debit/credit | ✅ UI + ✅ API |
| 9 | **Tax Filing** | `tax/tax_filing_screen.dart` | Tờ khai thuế, ước tính VAT/PIT, thông tin ngành nghề | ✅ UI + ✅ API |
| 10 | **Categories** | `categories/categories_screen.dart` | Quản lý danh mục thu/chi, thống kê theo danh mục, Smart Analytics | ✅ UI + 🟡 Mock data |
| 11 | **Notifications** | `notifications/notifications_screen.dart` | Thông báo hạn thuế, cảnh báo ngưỡng, nhắc nhở | ✅ UI + 🟡 Mock data |
| 12 | **Settings** | `settings/settings_screen.dart` | Thông tin cá nhân, kinh doanh, bảo mật, dark mode toggle, đăng xuất | ✅ UI + 🟡 Partial |

### Navigation
- **Bottom Navigation**: 5 tabs (Trang chủ, Giao dịch, Danh mục, Báo cáo, Cá nhân)
- **Named Routes**: `/login`, `/home`, `/add-transaction`, `/transaction-detail`, `/import`, `/notifications`, `/tax-filing`, `/camera`
- **Dark Mode**: Toggle toàn app qua ThemeCubit

---

## ⚙️ BACKEND (FastAPI) — 7 API Groups

### 1. 🔐 Auth (`/api/v1/auth`)
| Method | Endpoint | Mô tả | Status |
|--------|----------|--------|--------|
| POST | `/auth/register` | Đăng ký + tạo business profile | ✅ Done |
| POST | `/auth/login` | Đăng nhập bằng SĐT + password | ✅ Done |
| POST | `/auth/refresh` | Refresh JWT token | ✅ Done |
| GET | `/auth/me` | Lấy thông tin user hiện tại | ✅ Done |

### 2. 📊 Dashboard (`/api/v1/dashboard`)
| Method | Endpoint | Mô tả | Status |
|--------|----------|--------|--------|
| GET | `/dashboard?year=2024` | Full dashboard: tax summary, monthly chart, recent txns, unconfirmed count | ✅ Done |

### 3. 💰 Transactions (`/api/v1/transactions`)
| Method | Endpoint | Mô tả | Status |
|--------|----------|--------|--------|
| GET | `/transactions` | Danh sách GD (filter, paginate, search) | ✅ Done |
| GET | `/transactions/summary` | Thống kê: tổng thu, tổng chi, pending count | ✅ Done |
| GET | `/transactions/{id}` | Chi tiết 1 giao dịch | ✅ Done |
| POST | `/transactions` | Tạo giao dịch mới (manual) | ✅ Done |
| PUT | `/transactions/{id}` | Sửa giao dịch (trước khi confirm) | ✅ Done |
| DELETE | `/transactions/{id}` | Xóa giao dịch (không xóa booked) | ✅ Done |
| POST | `/transactions/{id}/classify` | Phân loại giao dịch | ✅ Done |
| POST | `/transactions/confirm` | Batch confirm → tax calc + ledger gen | ✅ Done |

### 4. 📥 Bank Import (`/api/v1/import`)
| Method | Endpoint | Mô tả | Status |
|--------|----------|--------|--------|
| POST | `/import/bank-csv` | Upload CSV sao kê, tự động parse + classify | ✅ Done |

### 5. 🧮 Tax Engine (`/api/v1/tax`)
| Method | Endpoint | Mô tả | Status |
|--------|----------|--------|--------|
| GET | `/tax/rules` | Danh sách quy tắc thuế (filter by industry) | ✅ Done |
| POST | `/tax/rules` | Tạo quy tắc thuế mới | ✅ Done |
| PUT | `/tax/rules/{id}` | Cập nhật quy tắc thuế | ✅ Done |
| POST | `/tax/estimate` | Ước tính thuế nhanh (không lưu DB) | ✅ Done |
| POST | `/tax/calculate` | Tính thuế chính thức (lưu DB + audit) | ✅ Done |
| GET | `/tax/calculations` | Lịch sử tính thuế | ✅ Done |

### 6. 📚 Ledger (`/api/v1/ledger`)
| Method | Endpoint | Mô tả | Status |
|--------|----------|--------|--------|
| GET | `/ledger/S1?year=&quarter=` | Sổ doanh thu (entries + summary) | ✅ Done |
| GET | `/ledger/S6?year=&quarter=` | Sổ tiền mặt | ✅ Done |
| GET | `/ledger/S7?year=&quarter=` | Sổ ngân hàng | ✅ Done |

### 7. 🤖 AI - Gemini (`/api/v1/ai`)
| Method | Endpoint | Mô tả | Status |
|--------|----------|--------|--------|
| POST | `/ai/ocr-receipt` | OCR hóa đơn bằng Gemini Vision | ✅ Done |
| POST | `/ai/classify` | Phân loại GD thông minh bằng AI | ✅ Done |
| POST | `/ai/insights` | Phân tích tài chính + đề xuất | ✅ Done |

---

## 🔧 Backend Services — 8 Core Services

| # | Service | Chức năng chính | Status |
|---|---------|----------------|--------|
| 1 | **AuthService** | Register, login, JWT token management | ✅ |
| 2 | **TransactionService** | Full CRUD, state machine, batch confirm | ✅ |
| 3 | **TaxEngine** | Dynamic tax calc from DB rules, snapshots | ✅ |
| 4 | **LedgerService** | Auto-generate S1/S6/S7 entries | ✅ |
| 5 | **BankImportService** | CSV parsing (VCB, TCB, generic) | ✅ |
| 6 | **ClassificationService** | Rule-based VN keyword classification | ✅ |
| 7 | **DashboardService** | Aggregate dashboard data | ✅ |
| 8 | **AIService** | Gemini OCR, classify, insights | ✅ |

---

## 🗄️ Database — 9 Tables

| Table | Mô tả |
|-------|--------|
| `users` | SĐT, email, JWT auth |
| `business_profiles` | MST, ngành nghề, ngưỡng thuế |
| `transactions` | State machine (raw→booked), 6 payment methods |
| `bank_accounts` | Liên kết ngân hàng |
| `tax_rules` | Quy tắc thuế dynamic (VAT + PIT per industry) |
| `tax_calculations` | Kết quả tính thuế (snapshots rates) |
| `ledger_entries` | Sổ sách S1/S6/S7 |
| `reports` | Báo cáo PDF (tracking) |
| `audit_logs` | Audit trail mọi thay đổi |

---

## 📊 Tổng Kết Trạng Thái

```
┌─────────────────────────────────────────┐
│          FEATURE STATUS SUMMARY         │
├─────────────────────────────────────────┤
│  ✅ UI hoàn chỉnh:        12/12 screens │
│  ✅ Backend API:           24/24 endpoints│
│  ✅ Frontend ↔ Backend:    6/12 screens  │
│  🟡 Còn mock data:        4/12 screens  │
│  ⚠️ UI xong, chưa kết nối: 2/12 screens │
│  ✅ Backend services:      8/8 services  │
│  ✅ Database models:       9/9 tables    │
│  ✅ Tests:                 2 test files  │
│  ✅ Docker:                Full stack    │
│  ✅ AI (Gemini):           3 features    │
└─────────────────────────────────────────┘
```

---

## 🎯 CÁC TÍNH NĂNG CẦN HOÀN THIỆN (Ưu tiên)

| # | Tính năng | Vấn đề hiện tại | Ưu tiên |
|---|-----------|-----------------|---------|
| 1 | **AddTransactionScreen → API** | UI có nhưng nút "Lưu" chưa gọi `POST /transactions` | 🔴 Cao |
| 2 | **TransactionDetailScreen → API** | Nút "Xác nhận" chưa gọi `POST /transactions/confirm` | 🔴 Cao |
| 3 | **CameraScreen → Gemini OCR** | OCR result hiện là mock, cần gọi `POST /ai/ocr-receipt` | 🔴 Cao |
| 4 | **Categories → API** | Hiện dùng mock data, cần aggregate từ transactions | 🟡 Trung bình |
| 5 | **Notifications → API** | Mock data, cần cơ chế push/pull notifications | 🟡 Trung bình |
| 6 | **Settings → API** | Chỉ dark mode hoạt động, cần kết nối user profile | 🟡 Trung bình |
| 7 | **PDF Report Export** | Backend có Report model, chưa có generate PDF | 🟢 Thấp |
| 8 | **Google Sign-In** | UI button có, chưa implement OAuth | 🟢 Thấp |
| 9 | **Alembic Migrations** | Hiện dùng `create_all` (dev), cần Alembic cho prod | 🟢 Thấp |
| 10 | **Secure Token Storage** | Token đang lưu in-memory, cần `flutter_secure_storage` | 🟢 Thấp |
