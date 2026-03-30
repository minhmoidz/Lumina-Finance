# 🏗️ Lumina Finance Backend — Architecture Document

## 1. System Overview

```mermaid
graph TB
    subgraph "Mobile Client (Flutter)"
        A[Flutter App<br>Dio HTTP Client]
    end

    subgraph "API Gateway"
        B[FastAPI<br>async/await]
        B1[OAuth2 + JWT<br>Auth Middleware]
    end

    subgraph "Business Logic"
        C[TransactionService]
        D[TaxEngine<br>Dynamic Rules]
        E[LedgerService<br>S1/S6/S7]
        F[BankImportService]
        G[ClassificationService]
        H[DashboardService]
    end

    subgraph "Data Layer"
        I[(PostgreSQL<br>SQLAlchemy 2.0)]
        J[(Redis<br>Cache + Queue)]
        K[(MinIO / S3<br>File Storage)]
    end

    subgraph "Background Workers"
        L[Celery Workers<br>CSV Import / PDF Gen]
    end

    A -->|REST JSON| B
    B --> B1
    B1 --> C
    B1 --> D
    B1 --> H
    C --> D
    C --> E
    C --> G
    C --> I
    D --> I
    E --> I
    F --> G
    F --> I
    H --> D
    H --> I
    L --> J
    L --> I
    L --> K
    B1 --> F
```

---

## 2. Data Pipeline

```mermaid
graph LR
    A[📥 Raw Data<br>Manual / Bank CSV / OCR] --> B[🔄 Normalization<br>Clean descriptions<br>Parse amounts]
    B --> C[🏷️ Classification<br>Rule-based categorization<br>Revenue/Expense/Transfer]
    C --> D[👤 User Confirmation<br>Review & edit category]
    D --> E[🧮 Tax Calculation<br>Dynamic rules from DB<br>VAT + PIT]
    E --> F[📚 Ledger Generation<br>S1 Revenue / S6 Cash / S7 Bank]
    F --> G[📊 Reporting<br>PDF Export]

    style A fill:#e3f2fd
    style E fill:#fff3e0
    style F fill:#e8f5e9
```

### Transaction State Machine
```mermaid
stateDiagram-v2
    [*] --> raw : Bank Import / OCR
    [*] --> classified : Manual Entry
    raw --> normalized : Parse & Clean
    normalized --> classified : Auto-classify
    classified --> confirmed : User Confirms
    confirmed --> booked : Tax Calc + Ledger
    raw --> rejected : User Rejects
    normalized --> rejected
    classified --> rejected
    booked --> [*]
    rejected --> [*]
```

---

## 3. ERD (Entity Relationship Diagram)

```mermaid
erDiagram
    users ||--o| business_profiles : "has one"
    users ||--o{ transactions : "owns"
    users ||--o{ bank_accounts : "links"
    users ||--o{ tax_calculations : "has"
    users ||--o{ ledger_entries : "has"
    users ||--o{ reports : "generates"
    users ||--o{ audit_logs : "tracked by"

    transactions ||--o| tax_calculations : "triggers"
    transactions ||--o{ ledger_entries : "generates"
    transactions }o--o| bank_accounts : "from"

    tax_rules ||--o{ tax_calculations : "applied in"

    users {
        string id PK
        string phone UK
        string email UK
        string full_name
        string hashed_password
        string google_id UK
        boolean is_active
        datetime created_at
    }

    business_profiles {
        string id PK
        string user_id FK
        string business_name
        string tax_id UK
        string industry_code
        decimal tax_threshold
        string tier
    }

    transactions {
        string id PK
        string user_id FK
        string description
        decimal amount
        enum type "income/expense"
        enum status "raw→booked"
        enum category "revenue/expense/..."
        enum source "manual/bank/ocr"
        enum payment_method "cash/bank/momo"
        datetime transaction_date
        string bank_account_id FK
        datetime confirmed_at
        datetime booked_at
    }

    bank_accounts {
        string id PK
        string user_id FK
        string bank_name
        string bank_code
        string account_number
        decimal current_balance
        boolean is_primary
    }

    tax_rules {
        string id PK
        string rule_code UK
        string industry_code
        decimal vat_rate
        decimal pit_rate
        decimal revenue_threshold
        date effective_date
        date expiry_date
        boolean is_active
        string legal_reference
    }

    tax_calculations {
        string id PK
        string user_id FK
        string transaction_id FK
        string tax_rule_id FK
        decimal revenue
        decimal vat_amount
        decimal pit_amount
        decimal total_tax
        decimal vat_rate_applied
        decimal pit_rate_applied
        int period_year
        int period_quarter
    }

    ledger_entries {
        string id PK
        string user_id FK
        string transaction_id FK
        enum ledger_type "S1/S6/S7"
        datetime entry_date
        string description
        decimal debit
        decimal credit
        decimal balance
        int period_year
        int period_quarter
    }

    reports {
        string id PK
        string user_id FK
        enum report_type
        enum status
        string file_url
        int period_year
    }

    audit_logs {
        string id PK
        string user_id FK
        string action
        string resource_type
        string resource_id
        text old_value
        text new_value
        datetime created_at
    }
```

---

## 4. Folder Structure

```
lumina_finance_backend/
├── app/
│   ├── __init__.py
│   ├── main.py                          # FastAPI entry point
│   ├── core/
│   │   ├── config.py                    # Pydantic Settings
│   │   ├── database.py                  # SQLAlchemy 2.0 async engine
│   │   ├── security.py                  # JWT + bcrypt
│   │   ├── dependencies.py              # DI (get_current_user)
│   │   └── exceptions.py               # Custom exceptions
│   ├── models/
│   │   ├── user.py                      # User model
│   │   ├── business_profile.py          # Business/MST info
│   │   ├── transaction.py               # Transaction + state machine
│   │   ├── bank_account.py              # Linked bank accounts
│   │   ├── tax_rule.py                  # Dynamic tax rules
│   │   ├── tax_calculation.py           # Tax calc results
│   │   ├── ledger_entry.py              # S1/S6/S7 entries
│   │   ├── report.py                    # Generated reports
│   │   └── audit_log.py                 # Audit trail
│   ├── schemas/
│   │   ├── common.py                    # APIResponse, Pagination
│   │   ├── auth.py                      # Login/Register/Token
│   │   ├── transaction.py               # CRUD + filters
│   │   ├── tax.py                       # Rules + calculations
│   │   └── dashboard.py                 # Dashboard + Ledger
│   ├── services/
│   │   ├── auth_service.py              # Registration, login
│   │   ├── transaction_service.py       # Full transaction lifecycle
│   │   ├── tax_engine.py                # ⭐ Dynamic tax calculation
│   │   ├── classification_service.py    # Rule-based categorization
│   │   ├── ledger_service.py            # S1/S6/S7 generation
│   │   ├── bank_import_service.py       # CSV parsing
│   │   └── dashboard_service.py         # Dashboard aggregation
│   ├── api/v1/
│   │   ├── router.py                    # Central router
│   │   ├── auth.py                      # POST /auth/login,register
│   │   ├── transactions.py              # CRUD + classify + confirm
│   │   ├── import_bank.py               # POST /import/bank-csv
│   │   ├── tax.py                       # Rules + estimate + calculate
│   │   ├── dashboard.py                 # GET /dashboard
│   │   └── ledger.py                    # GET /ledger/{S1|S6|S7}
│   ├── workers/
│   │   ├── celery_app.py                # Celery config
│   │   └── tasks.py                     # Background jobs
│   └── utils/
│       └── seed_data.py                 # Default tax rules
├── tests/
│   ├── conftest.py                      # Shared fixtures
│   ├── test_tax_engine.py               # ≥80% coverage
│   └── test_transaction_service.py      # State machine tests
├── docker-compose.yml                   # Full dev stack
├── Dockerfile
├── requirements.txt
└── .env.example
```

---

## 5. API Contract — Frontend Integration

### 5.1 Authentication

#### `POST /api/v1/auth/register`
```json
// Request
{
  "phone": "0912345678",
  "full_name": "Nguyễn Văn A",
  "password": "mypassword",
  "business_name": "Quán Cà Phê Lumina",
  "industry_code": "56"
}

// Response 200
{
  "success": true,
  "message": "Registration successful",
  "data": {
    "user": { "id": "...", "phone": "0912345678", "full_name": "..." },
    "tokens": {
      "access_token": "eyJhbG...",
      "refresh_token": "eyJhbG...",
      "token_type": "bearer",
      "expires_in": 1800
    }
  }
}
```

#### `POST /api/v1/auth/login`
```json
// Request
{ "phone": "0912345678", "password": "mypassword" }

// Response 200 → same format as register
// Response 401
{ "success": false, "message": "Invalid phone number or password", "error_code": "UNAUTHORIZED" }
```

---

### 5.2 Dashboard

#### `GET /api/v1/dashboard?year=2024`
```json
{
  "success": true,
  "data": {
    "tax_summary": {
      "annual_revenue": 160000000,
      "annual_expense": 52000000,
      "annual_profit": 108000000,
      "tax_threshold": 500000000,
      "threshold_progress": 0.32,
      "remaining_to_threshold": 340000000,
      "estimated_vat": 1600000,
      "estimated_pit": 800000,
      "total_estimated_tax": 2400000,
      "days_until_deadline": 3,
      "current_quarter": "Q4/2024",
      "vat_rate": 0.01,
      "pit_rate": 0.005
    },
    "monthly_revenue": [
      { "month": 5, "year": 2024, "revenue": 22000000, "expense": 8500000, "profit": 13500000 },
      { "month": 6, "year": 2024, "revenue": 25000000, "expense": 9200000, "profit": 15800000 }
    ],
    "recent_transactions": [...],
    "unconfirmed_count": 5,
    "linked_accounts": [...]
  }
}
```

---

### 5.3 Transactions

#### `POST /api/v1/transactions`
```json
// Request (maps to Flutter AddTransactionScreen)
{
  "description": "Bán 50 ly cà phê",
  "amount": 2500000,
  "type": "income",
  "category_label": "Bán hàng",
  "payment_method": "cash",
  "transaction_date": "2024-10-24T14:30:00+07:00",
  "note": "Buổi sáng đông khách"
}
```

#### `GET /api/v1/transactions?type=income&status=classified&page=1&page_size=20`
```json
{
  "success": true,
  "data": {
    "items": [...],
    "total": 57,
    "page": 1,
    "page_size": 20,
    "total_pages": 3
  }
}
```

#### `POST /api/v1/transactions/confirm`
```json
// Request — batch confirm
{ "transaction_ids": ["tx-001", "tx-002", "tx-003"] }

// Response — triggers tax calc + ledger generation
{
  "success": true,
  "message": "3 transaction(s) confirmed and booked",
  "data": { "confirmed_count": 3, "confirmed_ids": ["tx-001", "tx-002", "tx-003"] }
}
```

---

### 5.4 Bank Import

#### `POST /api/v1/import/bank-csv`
```
Content-Type: multipart/form-data
file: bank_statement.csv
bank_code: "VCB"
```
```json
{
  "success": true,
  "message": "Imported 24 transactions from bank_statement.csv",
  "data": {
    "total_rows": 26,
    "imported_count": 24,
    "skipped_count": 2,
    "errors": ["Row 5: Invalid date ''"],
    "transactions": [
      { "id": "...", "description": "Chuyển khoản từ NGUYEN VAN B", "amount": 2500000, "type": "income", "status": "classified", "category_label": "Chuyển khoản nhận" }
    ]
  }
}
```

---

### 5.5 Tax Engine

#### `POST /api/v1/tax/estimate`
```json
// Request
{ "revenue": 85000000, "industry_code": "56", "year": 2024 }

// Response
{
  "data": {
    "revenue": 85000000,
    "vat_rate": 0.01,
    "pit_rate": 0.005,
    "vat_amount": 850000,
    "pit_amount": 425000,
    "total_tax": 1275000,
    "rule_code": "HKD_FOOD_56",
    "legal_reference": "Thông tư 40/2021/TT-BTC",
    "revenue_threshold": 100000000,
    "is_above_threshold": false
  }
}
```

---

### 5.6 Ledger

#### `GET /api/v1/ledger/S1?year=2024&quarter=4`
```json
{
  "data": {
    "ledger_type": "S1",
    "period_year": 2024,
    "period_quarter": 4,
    "opening_balance": 0,
    "total_debit": 0,
    "total_credit": 125000000,
    "closing_balance": -125000000,
    "entry_count": 42,
    "entries": [
      { "entry_date": "2024-10-12", "description": "Bán 50 ly cà phê", "debit": 0, "credit": 2500000, "balance": 2500000 }
    ]
  }
}
```

---

### 5.7 Error Format (Consistent)
```json
{
  "success": false,
  "message": "Cannot transition from 'raw' to 'confirmed'",
  "error_code": "INVALID_STATE_TRANSITION"
}
```

---

## 6. Tax Engine Design — Dynamic Rules

> [!IMPORTANT]
> **Zero hardcoded tax formulas.** All rates are loaded from `tax_rules` table at runtime.

```mermaid
sequenceDiagram
    participant C as Client
    participant API as FastAPI
    participant TE as TaxEngine
    participant DB as PostgreSQL

    C->>API: POST /tax/calculate {revenue, industry_code}
    API->>TE: calculate(revenue, industry_code)
    TE->>DB: SELECT * FROM tax_rules WHERE industry_code='56' AND is_active AND effective_date <= now()
    DB-->>TE: TaxRule(vat=0.01, pit=0.005)
    TE->>TE: vat = revenue × rule.vat_rate
    TE->>TE: pit = revenue × rule.pit_rate
    TE->>DB: INSERT INTO tax_calculations (snapshot rates)
    TE->>DB: INSERT INTO audit_logs
    TE-->>API: TaxCalculation
    API-->>C: { vat_amount, pit_amount, total_tax }
```

### Seeded Default Rules (Thông tư 40/2021/TT-BTC)

| Industry | Code | VAT | PIT | Example |
|----------|------|-----|-----|---------|
| Dịch vụ ăn uống | 56 | 1% | 0.5% | Quán cà phê, nhà hàng |
| Bán lẻ hàng hóa | 47 | 1% | 0.5% | Cửa hàng tạp hóa |
| Sản xuất chế biến | 10 | 3% | 1.5% | Xưởng sản xuất |
| Dịch vụ công nghệ | 62 | 5% | 2% | IT, thiết kế |
| Khác | 99 | 2% | 1% | Mặc định |

---

## 7. Quick Start

```bash
# 1. Clone and setup
cd lumina_finance_backend
cp .env.example .env

# 2. Start all services
docker-compose up -d

# 3. Seed default tax rules
docker exec lumina_api python -m app.utils.seed_data

# 4. Open API docs
# http://localhost:8000/docs

# 5. Run tests
docker exec lumina_api pytest tests/ -v --cov=app --cov-report=term-missing
```
