# 🚀 Hướng Dẫn Deploy Backend — Từ A đến Z

## Tổng quan

```
Push code → GitHub → Render.com tự build Docker → Deploy → App gọi API
```

Bạn chỉ cần chạy `deploy.bat` → mọi thứ tự động.

---

## 📋 Bước 1: Tạo GitHub Repository

```powershell
cd e:\stitch_t_khai_thu\lumina_finance_backend

# Khởi tạo git
git init
git add -A
git commit -m "🎉 Initial commit - Lumina Finance Backend"

# Tạo repo trên GitHub.com rồi:
git remote add origin https://github.com/YOUR_USERNAME/lumina-finance-backend.git
git branch -M main
git push -u origin main
```

> [!WARNING]
> File `.env` đã được thêm vào `.gitignore` → secrets KHÔNG bị push lên GitHub.

---

## 📋 Bước 2: Đăng ký Render.com

1. Truy cập [https://render.com](https://render.com)
2. **Sign up with GitHub** (quan trọng — để liên kết repo)
3. Free tier bao gồm:
   - ✅ 750 giờ/tháng Web Service
   - ✅ PostgreSQL miễn phí 90 ngày
   - ✅ HTTPS tự động
   - ✅ Auto-deploy khi push GitHub

---

## 📋 Bước 3: Tạo PostgreSQL Database

1. **Render Dashboard → New → PostgreSQL**
2. Điền:
   - **Name**: `lumina-db`
   - **Database**: `lumina_finance`
   - **User**: `lumina`
   - **Plan**: Free
3. Nhấn **Create Database**
4. **Copy "Internal Database URL"** (dùng ở bước sau)

Có dạng:
```
postgres://lumina:xxxxxxxx@dpg-xxxxx.oregon-postgres.render.com/lumina_finance
```

---

## 📋 Bước 4: Tạo Web Service (Backend API)

1. **Render Dashboard → New → Web Service**
2. **Connect to GitHub** → chọn repo `lumina-finance-backend`
3. Cấu hình:

| Trường | Giá trị |
|--------|---------|
| **Name** | `lumina-api` |
| **Region** | Singapore (gần VN nhất) |
| **Runtime** | Docker |
| **Plan** | Free |

4. **Environment Variables** — nhấn "Add Environment Variable":

| Key | Value |
|-----|-------|
| `DATABASE_URL` | ← Paste "Internal Database URL" từ bước 3 |
| `SECRET_KEY` | ← Nhấn "Generate" hoặc tự đặt string dài |
| `JWT_SECRET_KEY` | ← Nhấn "Generate" |
| `DEBUG` | `false` |
| `ALLOWED_ORIGINS` | `*` |
| `GEMINI_API_KEY` | ← API key Gemini của bạn |
| `SEPAY_API_KEY` | ← API key Sepay của bạn |
| `APP_BASE_URL` | `https://lumina-api.onrender.com` |

5. Nhấn **Create Web Service**

> [!IMPORTANT]
> Render sẽ tự động:
> - Build Docker image từ `Dockerfile`
> - Deploy lên server
> - Cấp HTTPS URL: `https://lumina-api.onrender.com`

---

## 📋 Bước 5: Verify Deploy

Sau 3-5 phút build xong, truy cập:

```
https://lumina-api.onrender.com/health
```

Phải trả về:
```json
{"status": "healthy", "service": "lumina-finance-api", "version": "1.0.0"}
```

Swagger docs:
```
https://lumina-api.onrender.com/docs
```

---

## 📋 Bước 6: Update Flutter App

Mở `api_endpoints.dart` và đổi `baseUrl`:

```dart
// TRƯỚC (localhost)
static const String baseUrl = 'http://10.0.2.2:8000/api/v1';

// SAU (production)  
static const String baseUrl = 'https://lumina-api.onrender.com/api/v1';
```

---

## 📋 Bước 7: Update Sepay Webhook URL

Vào Sepay Dashboard → Webhook → sửa URL thành:

```
https://lumina-api.onrender.com/api/v1/webhooks/sepay
```

Không cần ngrok nữa! ✅

---

## 🔄 Deploy lần sau (chỉ 1 lệnh)

Mỗi khi sửa code, chỉ cần:

```powershell
# Windows:
deploy.bat

# Hoặc thủ công:
git add -A
git commit -m "update"
git push origin main
```

**Render tự động** detect push → rebuild Docker → deploy. Xong!

---

## 📊 Tổng kết chi phí

| Service | Free Tier | Paid |
|---------|-----------|------|
| **Render Web Service** | 750h/tháng (đủ dùng) | $7/tháng |
| **Render PostgreSQL** | 90 ngày miễn phí | $7/tháng |
| **Sepay** | Miễn phí cá nhân | — |
| **Gemini AI** | 60 requests/phút | — |
| **HTTPS** | ✅ Miễn phí | — |

> [!NOTE]
> Free tier Render: server "ngủ" sau 15 phút không có request. Request đầu tiên sẽ chậm ~30s.
> Nếu muốn always-on → upgrade $7/tháng.

---

## 🖥️ Phương án B: VPS Self-hosted

Nếu muốn dùng VPS (Vultr $6/tháng, DigitalOcean $4/tháng):

```bash
# SSH vào VPS
ssh root@your-vps-ip

# Clone code
git clone https://github.com/YOUR_USERNAME/lumina-finance-backend.git
cd lumina-finance-backend

# Tạo .env.prod
cp .env.prod.example .env.prod
nano .env.prod  # điền giá trị thật

# Chạy
docker compose -f docker-compose.prod.yml up -d --build

# Update sau này
git pull origin main
docker compose -f docker-compose.prod.yml up -d --build
```
