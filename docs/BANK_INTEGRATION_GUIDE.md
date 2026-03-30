# 🏦 Hướng Dẫn Tích Hợp Ngân Hàng — Casso / Sepay Webhook

## Kiến trúc hệ thống

```mermaid
sequenceDiagram
    participant Bank as 🏦 Ngân Hàng
    participant Provider as ⚡ Casso / Sepay
    participant Backend as 🖥️ Lumina Backend
    participant AI as 🤖 Gemini AI
    participant App as 📱 Flutter App

    Bank->>Provider: Giao dịch mới (VCB, TCB, MB...)
    Provider->>Backend: POST /webhooks/casso or /sepay
    Backend->>Backend: Kiểm tra trùng lặp
    Backend->>AI: Auto-classify giao dịch
    Backend->>Backend: Tạo Transaction (status: classified)
    Backend->>Backend: Ghi Audit Log
    App->>Backend: GET /transactions (polling)
    Backend-->>App: Giao dịch mới + badge "Chờ duyệt"
    App->>Backend: POST /transactions/confirm
    Backend->>Backend: Tính thuế + Ghi sổ sách
```

---

## 🔵 Cách 1: Casso (Khuyên dùng)

> [!TIP]
> Casso hỗ trợ **30+ ngân hàng VN** (VCB, TCB, BIDV, MB, ACB, VPB, Agribank...) và có gói **miễn phí cho cá nhân**.

### Bước 1: Đăng ký
1. Truy cập [https://my.casso.vn](https://my.casso.vn)
2. Đăng ký tài khoản (miễn phí)
3. Liên kết tài khoản ngân hàng (theo hướng dẫn Casso)

### Bước 2: Lấy API Key
1. Vào **Casso Dashboard → Tài khoản → API Key**
2. Copy API Key & Webhook Secret
3. Dán vào file `.env`:

```env
CASSO_API_KEY=your-casso-api-key
CASSO_WEBHOOK_SECRET=your-casso-secret
```

### Bước 3: Cấu hình Webhook
1. Trong Casso: **Setting → Integration → Tạo Integration (+)**
2. Chọn **Webhook**
3. Webhook URL:

```
https://your-domain.com/api/v1/webhooks/casso
```

> [!WARNING]
> URL phải **public** (không phải localhost). Khi dev local, dùng [ngrok](https://ngrok.com/) hoặc [Cloudflare Tunnel](https://developers.cloudflare.com/cloudflare-one/connections/connect-apps/).

4. Chọn tài khoản ngân hàng cần theo dõi
5. Nhấn **Test Call** để kiểm tra

---

## 🟡 Cách 2: Sepay

> [!TIP]
> Sepay có sandbox miễn phí để test mà không cần giao dịch thật.

### Bước 1: Đăng ký
1. Truy cập [https://my.sepay.vn](https://my.sepay.vn)
2. Đăng ký + liên kết tài khoản ngân hàng

### Bước 2: Cấu hình Webhook
1. Vào **Sepay Dashboard → Webhook → + Add Webhook**
2. URL:

```
https://your-domain.com/api/v1/webhooks/sepay
```

3. Authentication: Chọn **API Key**
4. Dán API Key vào `.env`:

```env
SEPAY_API_KEY=your-sepay-api-key
```

5. Sandbox: [https://my.dev.sepay.vn](https://my.dev.sepay.vn)

---

## ⚙️ Backend API Endpoints Mới

| Method | Endpoint | Auth | Mô tả |
|--------|----------|------|--------|
| `POST` | `/webhooks/casso` | Signature | Nhận webhook từ Casso |
| `POST` | `/webhooks/sepay` | API Key | Nhận webhook từ Sepay |
| `GET` | `/webhooks/status` | JWT | Xem trạng thái liên kết |
| `POST` | `/webhooks/link-account` | JWT | Liên kết tài khoản mới |
| `POST` | `/webhooks/test` | JWT | Test webhook pipeline |

---

## 📱 Sử dụng trên Flutter App

1. Vào **Settings (Cá nhân) → Liên kết Ngân hàng** (badge MỚI)
2. Nhấn **"Liên kết tài khoản mới"**
3. Nhập thông tin ngân hàng + chọn provider (Casso/Sepay)
4. Làm theo hướng dẫn setup Webhook
5. Sau khi cấu hình → mỗi GD ngân hàng sẽ tự động xuất hiện trong app

---

## 🔄 Data Pipeline Tự Động

```
Bank GD mới
    │
    ▼
Casso/Sepay gửi webhook POST
    │
    ▼
┌──────────────────────────┐
│ 1. Kiểm tra trùng lặp    │ ← external_ref + source
│ 2. Auto-classify (AI)     │ ← Rule-based + Gemini
│ 3. Tạo Transaction        │ ← status: "classified"
│ 4. Ghi Audit Log          │
└──────────────────────────┘
    │
    ▼
App hiển thị badge "Chờ duyệt"
    │
    ▼
User xác nhận giao dịch
    │
    ▼
┌──────────────────────────┐
│ 5. Tính thuế (TaxEngine)  │
│ 6. Ghi sổ (S1/S6/S7)     │
│ 7. Update status: "booked"│
└──────────────────────────┘
```

---

## 🧪 Test Nhanh

Dùng endpoint test để verify pipeline hoạt động:

```bash
# Test Casso webhook
curl -X POST http://localhost:8000/api/v1/webhooks/test?provider=casso \
  -H "Authorization: Bearer YOUR_JWT_TOKEN"

# Test Sepay webhook
curl -X POST http://localhost:8000/api/v1/webhooks/test?provider=sepay \
  -H "Authorization: Bearer YOUR_JWT_TOKEN"
```

---

## 🔐 Bảo Mật

| Provider | Phương thức xác thực |
|----------|---------------------|
| **Casso** | HMAC-SHA256 qua header `X-Casso-Signature` |
| **Sepay** | API Key qua header `Authorization: Apikey xxx` |
| **Cả hai** | Kiểm tra trùng lặp bằng `external_ref` + `source` |

---

## 📋 Environment Variables Mới

```env
# Public URL cho webhook callback
APP_BASE_URL=https://your-domain.com

# Casso
CASSO_API_KEY=your-key
CASSO_WEBHOOK_SECRET=your-secret

# Sepay  
SEPAY_API_KEY=your-key
```

> [!IMPORTANT]
> Khi deploy production, **BẮT BUỘC** `APP_BASE_URL` phải là URL HTTPS public.
> Casso/Sepay không gửi webhook tới IP private hoặc localhost.
