# Docker (Backend API + PostgreSQL + Adminer + MinIO)

Thư mục này chứa cấu hình Docker cho backend FastAPI:

* `Dockerfile`: build image backend (Python 3.12, thư viện trong `requirements.txt`, model AI, code trong `src/`).
* `Dockerfile.dockerignore`: các file không đưa vào image (`.env`, `.venv`, `docs/`...). Docker tự đọc file này khi build bằng `-f docker/Dockerfile`.
* `docker-compose.yml`: chạy `api`, PostgreSQL, Adminer và MinIO.

Mọi lệnh bên dưới đều chạy từ thư mục gốc repo.

## 1. Cấu hình biến môi trường

Docker Compose dùng chung file `.env` ở gốc repo với FastAPI (tạo từ `.env.example`, được `.gitignore` bỏ qua khi push Git). Các biến `POSTGRES_*`, `ADMINER_PORT`, `MINIO_*` dùng để dựng container. Nếu đổi user/password/port thì sửa luôn `DATABASE_URL`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`, `S3_ENDPOINT_URL` cho khớp.

## 2. Tải model AI

Image cần file model ở `artifacts/production/best_model.pt` (thư mục này bị `.gitignore` bỏ qua). Phiên bản model lấy theo tag của `rehab-mtl` trong `requirements.txt` để code AI và model luôn khớp nhau:

```bash
MODEL_VERSION=$(grep -oP 'physiotherapy_multi_task_learning\.git@\K\S+' requirements.txt)
mkdir -p artifacts/production
curl -fL -o artifacts/production/best_model.pt \
  "https://github.com/DATN-Huce-2026/physiotherapy_multi_task_learning/releases/download/${MODEL_VERSION}/best_model.pt"
```

Khi nâng phiên bản model: tạo tag và release mới bên repo AI (kèm `best_model.pt`), đổi tag trong `requirements.txt`, rồi tải lại model bằng lệnh trên.

## 3. Các lệnh sử dụng

Lệnh compose nào cũng cần `--env-file .env` để Compose đọc file `.env` ở gốc:

* **Dev bằng `uvicorn` trên máy, chỉ bật PostgreSQL, Adminer và MinIO (chạy ngầm):**
  ```bash
  docker compose --env-file .env -f docker/docker-compose.yml up -d db adminer minio
  ```
  Sau đó cập nhật DB bằng Alembic (mục 6) rồi mới chạy `uvicorn`.
* **Chạy cả backend trong Docker (build image từ code hiện tại):**
  ```bash
  docker compose --env-file .env -f docker/docker-compose.yml up -d --build
  ```
  Cần tải model trước (mục 2). Trong container, `DATABASE_URL`, `S3_ENDPOINT_URL` và `AI_MODEL_PATH` được compose tự đặt lại, không lấy từ `.env`.
* **Chỉ build image backend:**
  ```bash
  docker build -f docker/Dockerfile .
  ```
* **Kiểm tra trạng thái (cần thấy `healthy` ở `db`):**
  ```bash
  docker compose --env-file .env -f docker/docker-compose.yml ps
  ```
* **Xem log nếu gặp lỗi:**
  ```bash
  docker compose --env-file .env -f docker/docker-compose.yml logs -f db
  ```
* **Tắt container (dữ liệu vẫn được giữ trong volume `physio_pg_data`):**
  ```bash
  docker compose --env-file .env -f docker/docker-compose.yml down
  ```
  > Lưu ý: Không chạy `docker compose down -v` trừ khi muốn xóa sạch toàn bộ dữ liệu database.

## 4. Xem dữ liệu trên trình duyệt (Adminer)

Sau khi chạy `docker compose up -d`, mở `http://localhost:8080` và đăng nhập với thông tin:

* **System:** PostgreSQL
* **Server:** `db`
* **Username:** `physio_user` (theo `POSTGRES_USER` trong `.env`)
* **Password:** `physio_password_123` (theo `POSTGRES_PASSWORD` trong `.env`)
* **Database:** `physio_db` (theo `POSTGRES_DB` trong `.env`)

## 5. Chuỗi kết nối cho FastAPI

* **Khi FastAPI chạy trực tiếp bằng Python trên máy (Dev):** dùng `DATABASE_URL` trong `.env`
  ```text
  postgresql+psycopg2://physio_user:physio_password_123@localhost:5433/physio_db
  ```
* **Khi FastAPI chạy trong `docker-compose.yml`:** compose tự ghép `DATABASE_URL` từ `POSTGRES_*` với host `db:5432`.

## 6. Migration database (Alembic)

Cấu trúc bảng do Alembic quản lý (`alembic.ini`, `migrations/`). App không tự tạo bảng khi khởi động.

* **Khi sửa model:** sinh migration rồi đọc lại file vừa tạo trong `migrations/versions/` trước khi commit:
  ```bash
  .venv/bin/alembic revision --autogenerate -m "mo ta thay doi"
  ```
* **Cập nhật DB trên máy (dev bằng `uvicorn`):** chạy sau khi bật `db` và trước khi chạy app:
  ```bash
  .venv/bin/alembic upgrade head
  PYTHONPATH=src .venv/bin/python -m app.db.seed
  ```
* **Trong Docker:** container `api` tự chạy `alembic upgrade head` và seed (admin + bài tập mặc định) trước khi bật `uvicorn`.

## 7. Xem video trên Object Storage (MinIO Console)

Sau khi chạy `docker compose up -d`, mở `http://localhost:9001` và đăng nhập với thông tin:

* **Username:** `admin` (theo `MINIO_ROOT_USER` trong `.env`)
* **Password:** `admin123` (theo `MINIO_ROOT_PASSWORD` trong `.env`)
* **S3 API Endpoint:** `http://localhost:9000` (backend tự động tạo bucket `physio-videos` khi khởi động)

