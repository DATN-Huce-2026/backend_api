# Docker Infrastructure (PostgreSQL + Adminer)

Thư mục này chứa cấu hình Docker để chạy PostgreSQL cho backend FastAPI trong giai đoạn phát triển.

## 1. Cấu hình biến môi trường

File `.env` đã được tạo sẵn từ `.env.example` (và được `.gitignore` bỏ qua khi push Git). Bạn có thể đổi user/password/port trong `.env` nếu muốn.

## 2. Các lệnh sử dụng

Di chuyển vào thư mục `src/docker`:

```bash
cd src/docker
```

* **Khởi chạy PostgreSQL và Adminer (chạy ngầm):**
  ```bash
  docker compose up -d
  ```
* **Kiểm tra trạng thái (cần thấy `healthy` ở `db`):**
  ```bash
  docker compose ps
  ```
* **Xem log nếu gặp lỗi:**
  ```bash
  docker compose logs -f db
  ```
* **Tắt container (dữ liệu vẫn được giữ trong volume `physio_pg_data`):**
  ```bash
  docker compose down
  ```
  > Lưu ý: Không chạy `docker compose down -v` trừ khi muốn xóa sạch toàn bộ dữ liệu database.

## 3. Xem dữ liệu trên trình duyệt (Adminer)

Sau khi chạy `docker compose up -d`, mở `http://localhost:8080` và đăng nhập với thông tin:

* **System:** PostgreSQL
* **Server:** `db`
* **Username:** `physio_user` (theo `POSTGRES_USER` trong `.env`)
* **Password:** `physio_password_123` (theo `POSTGRES_PASSWORD` trong `.env`)
* **Database:** `physio_db` (theo `POSTGRES_DB` trong `.env`)

## 4. Chuỗi kết nối cho FastAPI

* **Khi FastAPI chạy trực tiếp bằng Python trên máy (Dev):**
  ```text
  postgresql+psycopg2://physio_user:physio_password_123@localhost:5433/physio_db
  ```
* **Khi sau này đưa cả FastAPI vào chung `docker-compose.yml`:**
  Đổi `localhost` thành `db`:
  ```text
  postgresql+psycopg2://physio_user:physio_password_123@db:5432/physio_db
  ```

