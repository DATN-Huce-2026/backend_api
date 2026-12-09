# Tài liệu API Backend cho Mobile App — Physio Rehab AI

Tài liệu này mô tả toàn bộ API của hệ thống **Physio Rehab AI Backend** phục vụ tích hợp trên ứng dụng Mobile (iOS / Android / Flutter / React Native), bao gồm tham số, request body, response mẫu và các lưu ý kỹ thuật quan trọng cho luồng **Camera Realtime** và **Upload Video**.

---

## 1. Thông tin chung

- **Base URL (Dev):**
  - Chạy trên máy host: `http://127.0.0.1:8001`
  - Android Emulator: `http://10.0.2.2:8001`
  - Thiết bị thật (cùng Wi-Fi): `http://<IP_LAN_CUA_MAY_BACKEND>:8001` *(khi chạy server nhớ thêm `--host 0.0.0.0`)*
- **Định dạng dữ liệu:** `application/json` (trừ API upload video dùng `multipart/form-data`).
- **Xác thực (Authentication):**
  - Các API có đánh dấu **Auth** yêu cầu gửi kèm Header:
    ```http
    Authorization: Bearer <access_token>
    ```
  - Thời hạn token mặc định: `1440` phút (24 giờ).
- **Định dạng lỗi chung (`400`, `401`, `403`, `404`, `409`, `503`):**
  ```json
  {
    "detail": "Mô tả lỗi cụ thể"
  }
  ```
  - Riêng lỗi validate schema đầu vào của FastAPI trả về HTTP **`422`** với danh sách `detail[]`.
  - Nếu gặp **`401`**: token thiếu/hết hạn $\rightarrow$ điều hướng về màn hình đăng nhập.
  - Nếu gặp **`503`**: server chưa nạp được file checkpoint model AI (`best_model.pt`).

---

## 2. Health & Auth

### 2.1. Kiểm tra server sống
- **Endpoint:** `GET /health`
- **Auth:** Không
- **Response `200 OK`:**
  ```json
  {
    "status": "ok"
  }
  ```

### 2.2. Đăng nhập
- **Endpoint:** `POST /api/auth/login`
- **Auth:** Không
- **Body (`application/json`):**
  | Trường | Kiểu | Bắt buộc | Ràng buộc | Mô tả |
  | :--- | :--- | :---: | :--- | :--- |
  | `username` | `string` | Có | `1..50` ký tự | Tên đăng nhập (không phân biệt hoa/thường) |
  | `password` | `string` | Có | `1..72` ký tự | Mật khẩu |
- **Response `200 OK`:**
  ```json
  {
    "access_token": "eyJhbGciOiJIUzI1NiIs...",
    "refresh_token": "q3Vx2...",
    "token_type": "bearer",
    "expires_in": 86400
  }
  ```
  - `expires_in`: số giây trước khi `access_token` hết hạn.
  - `refresh_token`: lưu ở bộ nhớ an toàn của thiết bị (Keychain / Keystore), hạn mặc định 30 ngày (`REFRESH_TOKEN_EXPIRE_DAYS`). Dùng để lấy cặp token mới khi `access_token` hết hạn, không gửi kèm header `Authorization`.
- **Lỗi thường gặp:** `401` (sai username/password), `403` (tài khoản đã bị khóa).

### 2.3. Lấy thông tin người dùng hiện tại
- **Endpoint:** `GET /api/auth/me`
- **Auth:** Có (Bearer Token)
- **Response `200 OK`:**
  ```json
  {
    "id": 2,
    "username": "benhnhan01",
    "full_name": "Nguyễn Văn A",
    "role": "patient",
    "is_active": true,
    "created_by_id": 1,
    "created_at": "2026-11-21T06:30:00Z"
  }
  ```
  - `role`: `"patient"`, `"doctor"` hoặc `"admin"`.

### 2.4. Làm mới token
- **Endpoint:** `POST /api/auth/refresh`
- **Auth:** Không
- **Body (`application/json`):** `{"refresh_token": "q3Vx2..."}`
- **Response `200 OK`:** cùng dạng với đăng nhập, gồm `access_token` và `refresh_token` **mới**.
- **Lưu ý:**
  - Mỗi `refresh_token` chỉ dùng được một lần. Sau khi gọi thành công, phải thay token cũ bằng token mới trong bộ nhớ.
  - Nếu một token đã dùng rồi bị gửi lại, server coi là bị lộ và thu hồi mọi `refresh_token` của tài khoản; người dùng phải đăng nhập lại.
  - Khi nhiều request cùng nhận `401` vì `access_token` hết hạn, app chỉ gọi refresh **một lần** rồi gửi lại các request đó.
- **Lỗi thường gặp:** `401` (token không tồn tại, đã hết hạn hoặc đã bị thu hồi; chuyển về màn đăng nhập), `403` (tài khoản đã bị khóa).

### 2.5. Đăng xuất
- **Endpoint:** `POST /api/auth/logout`
- **Auth:** Không
- **Body (`application/json`):** `{"refresh_token": "q3Vx2..."}`
- **Response `204 No Content`:** thu hồi `refresh_token`. Luôn trả `204` kể cả khi token không hợp lệ. App xoá cả hai token khỏi bộ nhớ.
- Khi admin khóa tài khoản, mọi `refresh_token` của tài khoản đó bị thu hồi.

---

## 3. Danh sách bài tập (`Exercises`)

Danh mục được tạo sẵn với 8 mã: **`CTK`, `ELK`, `RTK`, `SFL`, `SFR`, `SAL`, `SAR`, `SFE`**. Danh mục bài tập không đồng nghĩa mọi mã đều được model AI hỗ trợ. Mapping AI trong môi trường đang kiểm tra hiện có `CTK`, `ELK`, `RTK`; các mã khác bị từ chối khi mở phiên có chỉ định bài đó. Môi trường test hiện chưa có checkpoint, nên endpoint chấm realtime và upload video trả `503` cho đến khi cấu hình model. Xem [CARE_API.md](CARE_API.md) để biết giới hạn triển khai và luồng bác sĩ.

### 3.1. Lấy danh sách bài tập
- **Endpoint:** `GET /api/exercises`
- **Auth:** Có
- **Query Params:**
  | Param | Kiểu | Mặc định | Ràng buộc | Mô tả |
  | :--- | :--- | :--- | :--- | :--- |
  | `skip` | `int` | `0` | `>= 0` | Bỏ qua bao nhiêu bản ghi |
  | `limit` | `int` | `100` | `1..200` | Số lượng tối đa trả về |
- **Response `200 OK`:**
  ```json
  [
    {
      "id": 1,
      "code": "ELK",
      "name": "ELK - Kéo giãn bên (Étirement latéral)",
      "description": "Nghiêng thân mình sang bên kết hợp nâng tay kéo giãn.",
      "guide_url": null,
      "guide_image_url": null,
      "guide_video_url": null,
      "common_errors": {
        "Error1": "Tay đối diện không giữ dọc theo thân",
        "Error2": "Thân chưa nghiêng đủ",
        "Error3": "Tay phía trên chưa gập đúng"
      },
      "created_at": "2026-11-21T06:00:00Z"
    },
    {
      "id": 2,
      "code": "RTK",
      "name": "RTK - Xoay thân (Rotation du tronc)",
      "description": "Giơ tay và xoay vặn thân trên sang hai bên.",
      "guide_url": null,
      "guide_image_url": null,
      "guide_video_url": null,
      "common_errors": {
        "Error1": "Hai tay nâng chưa đủ cao",
        "Error2": "Mức xoay thân chưa đủ",
        "Error3": "Thân bị nghiêng sang bên"
      },
      "created_at": "2026-11-21T06:00:00Z"
    }
  ]
  ```

### 3.2. Xem chi tiết 1 bài tập
- **Endpoint:** `GET /api/exercises/{exercise_id}`
- **Auth:** Có
- **Path Param:** `exercise_id` (`int`)
- **Response `200 OK`:** Object bài tập như mục 3.1. (`404` nếu không tìm thấy).

`guide_image_url` and `guide_video_url` are relative URLs from the API base URL. Guide media is readable without authentication; only admins can upload it.

---

## 4. Hồ sơ bệnh nhân, khóa học và phác đồ tập

Các endpoint dưới đây dành cho tài khoản `patient`; bệnh nhân chỉ đọc hồ sơ, khóa học và phác đồ của chính mình.

Bác sĩ giao cho bệnh nhân một **khóa học**: giáo án theo từng ngày, mỗi ngày gồm một hoặc nhiều bài tập với số rep cần đạt. Ngày 1 là `start_date`, ngày 2 là ngày lịch kế tiếp... Bỏ một ngày thì hôm sau vẫn tập ngày kế tiếp của khóa; bài của ngày bị bỏ có trạng thái `missed`. Mỗi bệnh nhân chỉ có tối đa 1 khóa đang tập. Bác sĩ/admin dùng các endpoint quản trị ở [CARE_API.md](CARE_API.md).

### 4.1. Đọc hồ sơ của tôi
- **Endpoint:** `GET /api/patients/{patient_id}/profile`
- **Auth:** Có
- **Path Param:** `patient_id` là ID trong `GET /api/auth/me`.
- **Response `200 OK`:**
  ```json
  {
    "patient_id": 5,
    "doctor_id": 3,
    "doctor_full_name": "Nguyễn Thị B",
    "diagnosis": "Phục hồi chức năng vai",
    "injury_history": "Tiền sử chấn thương vai",
    "treatment_goals": "Tăng biên độ vận động",
    "safety_notes": "Tập trong giới hạn bác sĩ hướng dẫn"
  }
  ```

### 4.2. Khóa học hiện tại của tôi
- **Endpoint:** `GET /api/courses/me/current`
- **Auth:** Có; chỉ tài khoản bệnh nhân.
- **Response `200 OK`:** `CourseResponse` của khóa đang tập, hoặc `null` nếu không có khóa nào đang tập.
  ```json
  {
    "id": 4,
    "patient_id": 5,
    "doctor_id": 3,
    "doctor_full_name": "Nguyễn Thị B",
    "name": "Phục hồi gối",
    "notes": "Dừng lại nếu đau tăng",
    "start_date": "2026-12-10",
    "end_date": "2026-12-12",
    "status": "active",
    "total_days": 3,
    "current_day": 2,
    "total_items": 4,
    "completed_items": 1,
    "missed_items": 0,
    "cancelled_at": null,
    "created_at": "2026-12-09T08:00:00Z",
    "days": [
      {
        "day": 1,
        "date": "2026-12-10",
        "status": "completed",
        "items": [
          {
            "prescription_id": 21,
            "exercise_id": 2,
            "exercise_code": "CTK",
            "exercise_name": "CTK - Che mặt",
            "guide_url": null,
            "guide_image_url": "/api/exercises/2/media/image",
            "guide_video_url": "/api/exercises/2/media/video",
            "target_reps": 3,
            "pass_score": null,
            "notes": null,
            "status": "completed",
            "valid_reps": 3,
            "sessions": [
              {
                "id": 40,
                "status": "completed",
                "score": 78.5,
                "valid_reps": 3,
                "correct_reps": 2,
                "needs_attention": false,
                "review_status": "reviewed",
                "review_result": "passed",
                "reviewed_at": "2026-12-10T12:00:00Z",
                "created_at": "2026-12-10T09:00:00Z"
              }
            ]
          }
        ]
      }
    ]
  }
  ```
  - `status` của khóa: `active` (đang tập), `completed` (đã qua ngày cuối), `cancelled` (bác sĩ huỷ).
  - `current_day`: hôm nay là ngày thứ mấy của khóa; `null` nếu hôm nay khóa không chạy.
  - `status` của từng bài và từng ngày:
    - `upcoming`: chưa tới ngày;
    - `not_started`: hôm nay, chưa nộp;
    - `in_progress`: hôm nay, đã nộp nhưng chưa đủ rep;
    - `completed`: đủ rep hợp lệ;
    - `missed`: đã qua ngày mà chưa đủ rep;
    - `cancelled`: bị huỷ cùng khóa.
  - `sessions`: các video đã nộp cho bài đó, kèm điểm AI và trạng thái bác sĩ đánh giá (xem mục 5).

Danh sách mọi khóa học (cả đã xong và đã huỷ): `GET /api/patients/{patient_id}/courses`, trả `CourseResponse[]` mới nhất trước. Chi tiết một khóa: `GET /api/courses/{course_id}`.

### 4.3. Lấy các phác đồ của tôi
- **Endpoint:** `GET /api/patients/{patient_id}/prescriptions`
- **Auth:** Có
- **Input:** Path `patient_id`; không có body.
- **Response `200 OK`:** Mảng `PrescriptionResponse[]`, gồm từng bài của từng ngày trong mọi khóa học và các phác đồ lẻ cũ. Bài trong khóa có `course_id`, `day_index` (ngày thứ mấy), `sets = 1` và `start_date = end_date` = ngày tập. Mỗi phần tử có dạng:
  ```json
  {
    "id": 17,
    "patient_id": 5,
    "doctor_id": 3,
    "exercise_id": 2,
    "course_id": 4,
    "day_index": 1,
    "exercise_code": "CTK",
    "exercise_name": "CTK - Che mặt",
    "guide_url": null,
    "target_reps": 3,
    "sets": 1,
    "rest_seconds": 0,
    "weekdays": [],
    "start_date": "2026-12-10",
    "end_date": "2026-12-10",
    "pass_score": 50,
    "notes": "Tập trong giới hạn an toàn",
    "is_active": true,
    "created_at": "2026-12-02T08:00:00Z"
  }
  ```

### 4.4. Lấy kế hoạch tập trong ngày
- **Endpoint:** `GET /api/prescriptions/me/today?day=2026-12-02`
- **Auth:** Có; chỉ tài khoản bệnh nhân.
- **Query:** `day` (`YYYY-MM-DD`) tùy chọn; bỏ qua để lấy ngày hiện tại theo múi giờ Việt Nam.
- **Response `200 OK`:** Mảng `PlanItem[]` gồm các bài của ngày tương ứng trong khóa học đang tập. Khi tập hoặc nộp video cho bài, gửi `prescription.id` làm `prescription_id`. `target_total_reps = target_reps × sets`; chỉ rep hợp lệ được cộng vào `valid_reps`.
  ```json
  [
    {
      "prescription": {
        "id": 17,
        "patient_id": 5,
        "doctor_id": 3,
        "exercise_id": 2,
        "course_id": 4,
        "day_index": 1,
        "exercise_code": "CTK",
        "exercise_name": "CTK - Che mặt",
        "guide_url": null,
        "target_reps": 3,
        "sets": 1,
        "rest_seconds": 0,
        "weekdays": [],
        "start_date": "2026-12-10",
        "end_date": "2026-12-10",
        "pass_score": 50,
        "notes": null,
        "is_active": true,
        "created_at": "2026-12-02T08:00:00Z"
      },
      "status": "not_started",
      "valid_reps": 0,
      "target_total_reps": 3
    }
  ]
  ```
  `status` là `not_started`, `in_progress` hoặc `completed`.

### 4.5. Xem báo cáo tiến độ của tôi
- **Endpoint:** `GET /api/patients/{patient_id}/report?from=2026-12-01&to=2026-12-30`
- **Auth:** Có; bệnh nhân chỉ xem báo cáo của chính mình.
- **Query:** Bắt buộc có `from` và `to` theo định dạng `YYYY-MM-DD`; tối đa 93 ngày lịch.
- **Response `200 OK`:** Object gồm `total_sessions`, `valid_reps`, `correct_reps`, `wrong_exercise_reps`, `attention_sessions`, `correct_rate_percent`, `average_score`, `scheduled_exercises`, `completed_exercises`, `adherence_percent`, các map `error_types` / `body_parts` / `severities` và mảng `daily`. Response mẫu đầy đủ xem [CARE_API.md](CARE_API.md#patient-report).

### 4.6. Thông báo
- **Danh sách:** `GET /api/notifications?unread_only=false&skip=0&limit=50`, mới nhất trước.
- **Số chưa đọc (badge chuông):** `GET /api/notifications/unread-count` → `{"count": 3}`.
- **Đánh dấu đã đọc:** `POST /api/notifications/{id}/read`; đọc tất cả: `POST /api/notifications/read-all` → `{"updated": 3}`.
- **Response mỗi thông báo:**
  ```json
  {
    "id": 12,
    "type": "session_reviewed",
    "title": "Bác sĩ đã đánh giá video",
    "body": "BS Nguyễn Thị B đánh giá video CTK - Che mặt nộp ngày 10/12/2026: Cần tập lại. Nhận xét: Gối chụm vào trong",
    "data": {"session_id": 40, "patient_id": 5, "course_id": 4, "day_index": 1, "review_result": "needs_retry"},
    "read_at": null,
    "created_at": "2026-12-10T12:00:00Z"
  }
  ```
  `title` và `body` đã sẵn để hiển thị; dùng `type` và `data` để mở đúng màn hình khi bấm.

| `type` | Khi nào | Mở màn | `data` |
| --- | --- | --- | --- |
| `course_assigned` | Bác sĩ giao khóa mới | Chi tiết khóa | `course_id` |
| `course_cancelled` | Khóa bị huỷ | Chi tiết khóa | `course_id` |
| `daily_reminder` | Mỗi ngày từ 7:00 nếu bài hôm nay chưa xong | Bài hôm nay | `course_id`, `day_index`, `date` |
| `ai_result_ready` | AI chấm xong video | Chi tiết buổi tập | `session_id`, `course_id`, `day_index` |
| `ai_result_failed` | AI không chấm được video | Chi tiết buổi tập | `session_id`, `course_id`, `day_index` |
| `session_reviewed` | Bác sĩ kết luận hoặc sửa kết luận | Chi tiết buổi tập | `session_id`, `course_id`, `day_index`, `review_result` |

Hiện chưa có push về điện thoại; app gọi `unread-count` khi mở app hoặc quay lại màn hình chính để cập nhật badge.

---

## 5. Tập luyện & Chấm điểm AI (`Workout Sessions`)

Backend hỗ trợ **2 chế độ tập**:
- **Luồng A — Camera Realtime (`mode = "realtime"`):** Mobile chạy MediaPipe trên thiết bị, cắt từng lần tập (1 rep) và gửi tọa độ 3D lên để chấm tức thì.
- **Luồng B — Quay Video Offline (`mode = "offline_video"`):** Mobile quay video (tối đa 300 giây, có thể gồm nhiều rep) rồi upload file lên để server chấm ngầm. Server tự tách từng rep (bắt đầu và kết thúc ở tư thế đứng yên ban đầu, mỗi rep 3–60 giây); nếu không tách được rep nào thì chấm cả video như 1 rep.

---

### Luồng A: Camera Realtime (Chấm theo từng Rep)

Quy trình gọi API:
1. `POST /api/sessions` (mở buổi tập)
2. Lặp cho từng rep: `POST /api/sessions/{session_id}/attempts` (gửi khung xương 1 rep $\rightarrow$ nhận kết quả ngay)
3. `POST /api/sessions/{session_id}/complete` (kết thúc buổi tập)

#### A1. Tạo phiên tập Realtime
- **Endpoint:** `POST /api/sessions`
- **Auth:** Có
- **Body (`application/json`):**
  | Trường | Kiểu | Bắt buộc | Mô tả |
  | :--- | :--- | :---: | :--- |
  | `expected_exercise_code` | `string \| null` | Không | Mã bài tập chọn trước. Mapping hiện hỗ trợ `CTK`, `ELK`, `RTK`; có thể bỏ qua để AI tự nhận diện. |
  | `prescription_id` | `int \| null` | Không | ID phác đồ trong kế hoạch ngày. Backend tự lấy bài tập và ngưỡng điểm từ phác đồ; phác đồ phải thuộc bệnh nhân và được xếp lịch hôm nay. |
  ```json
  {
    "expected_exercise_code": "RTK"
  }
  ```
  Nếu muốn tính buổi tập vào kế hoạch ngày, gửi `{"prescription_id": 17}`; khi đó backend tự suy ra mã bài và ngưỡng điểm từ phác đồ.
- **Response `201 Created`:**
  ```json
  {
    "id": 10,
    "user_id": 2,
    "exercise_id": 2,
    "prescription_id": null,
    "pass_score": null,
    "expected_exercise_code": "RTK",
    "detected_exercise_code": null,
    "mode": "realtime",
    "status": "in_progress",
    "score": null,
    "is_correct": null,
    "total_reps": 0,
    "valid_reps": 0,
    "correct_reps": 0,
    "wrong_exercise_reps": 0,
    "large_error_reps": 0,
    "needs_attention": false,
    "errors_detail": [],
    "duration_seconds": 0.0,
    "video_url": null,
    "error_message": null,
    "notes": null,
    "review_status": null,
    "review_result": null,
    "reviewed_by_id": null,
    "reviewed_at": null,
    "created_at": "2026-11-21T07:00:00Z",
    "completed_at": null
  }
  ```
  Khi gửi `prescription_id`, các trường response tương ứng sẽ có giá trị, ví dụ `"prescription_id": 17`, `"pass_score": 50`, `"expected_exercise_code": "CTK"`.

#### A2. Gửi 1 lần tập (1 Rep) để chấm điểm tức thì
- **Endpoint:** `POST /api/sessions/{session_id}/attempts`
- **Auth:** Có (chỉ chủ sở hữu session được gửi)
- **Path Param:** `session_id` (`int`)
- **Body (`application/json`):**
  | Trường | Kiểu | Bắt buộc | Ràng buộc | Mô tả |
  | :--- | :--- | :---: | :--- | :--- |
  | `timestamps` | `float[]` | Có | `len >= 2`, tăng dần chặt | Mốc thời gian (đơn vị **giây**) của từng frame |
  | `landmarks` | `float[][][]` | Có | Shape `[T, 33, 4]` hoặc `[T, 33, 3]` | Mảng `poseWorldLandmarks` từ MediaPipe Pose (33 khớp/frame, mỗi khớp `[x, y, z, visibility]`) |
  | `expected_exercise_code` | `string \| null` | Không | `CTK`, `ELK`, `RTK` | Ghi đè bài tập kỳ vọng cho riêng rep này; nếu session gắn phác đồ thì mã phải khớp bài trong phác đồ. |
  ```json
  {
    "timestamps": [0.0, 0.033, 0.066, "..."],
    "landmarks": [
      [
        [0.012, -0.52, -0.18, 0.99],
        "... (đủ 33 khớp mỗi frame)"
      ]
    ],
    "expected_exercise_code": "RTK"
  }
  ```
- **Response `200 OK`:** Trả về cả kết quả chi tiết của rep vừa chấm (`attempt`) lẫn tổng hợp tạm thời của buổi tập (`session`):
  ```json
  {
    "attempt": {
      "id": 15,
      "session_id": 10,
      "attempt_index": 1,
      "duration_seconds": 4.85,
      "visible_ratio": 0.982,
      "skipped_reason": null,
      "detected_exercise_code": "RTK",
      "exercise_name": "RTK - Xoay thân (Rotation du tronc)",
      "exercise_confidence": 0.975,
      "verdict": "ĐÚNG",
      "passed": true,
      "score": 92.4,
      "grade": "Tốt",
      "correctness": 91.0,
      "quality": 95.6,
      "error_type": null,
      "body_part": null,
      "severity": null,
      "error_detail": null,
      "warnings": [],
      "raw_assessment": { "...": "Full JSON output chuẩn của model AI" },
      "created_at": "2026-11-21T07:00:10Z"
    },
    "session": {
      "id": 10,
      "prescription_id": null,
      "pass_score": null,
      "status": "in_progress",
      "score": 92.4,
      "is_correct": true,
      "total_reps": 1,
      "valid_reps": 1,
      "correct_reps": 1,
      "wrong_exercise_reps": 0,
      "large_error_reps": 0,
      "needs_attention": false,
      "...": "..."
    }
  }
  ```
- **Trường hợp rep tập SAI (ví dụ `error_detail` không null):**
  ```json
  "verdict": "SAI",
  "passed": false,
  "score": 46.8,
  "grade": "Chưa đạt",
  "error_type": "Error2",
  "body_part": "Spine",
  "severity": "LargeError",
  "error_detail": {
    "reason": "Incorrect",
    "error_type": "Error2",
    "error_type_confidence": 0.7,
    "description": "Thân chưa nghiêng đủ",
    "body_part": "Spine",
    "body_part_confidence": 0.884,
    "severity": "LargeError",
    "severity_confidence": 0.812,
    "message": "Sai động tác: Thân chưa nghiêng đủ (70%) - bộ phận: cột sống / thân (88%) - mức độ: nặng (81%)"
  }
  ```
- **Trường hợp rep bị bỏ qua (`skipped_reason != null`):** Ví dụ quay < 3 giây hoặc khuất khớp > 30% số frame — HTTP vẫn trả `200 OK`, trong `attempt` có `skipped_reason: "Lần tập quá ngắn (< 3 giây)"`, `passed: null`, `score: null` để Mobile hiện nhắc nhở tập lại rep đó mà không làm văng phiên tập.

#### A3. Kết thúc phiên tập Realtime
- **Endpoint:** `POST /api/sessions/{session_id}/complete`
- **Auth:** Có (chủ sở hữu session)
- **Path Param:** `session_id` (`int`)
- **Body:** Không cần body.
- **Response `200 OK`:** `WorkoutSessionDetailResponse` (`status: "completed"`, kèm toàn bộ danh sách `attempts[]` và `completed_at`).

---

### Luồng B: Upload Video Offline

Quy trình gọi API:
1. `POST /api/sessions/video` $\rightarrow$ nhận `202 Accepted` với `id` và `status = "processing"`.
2. Polling `GET /api/sessions/{id}` mỗi 1.5–2 giây cho đến khi `status` chuyển thành `"completed"` hoặc `"failed"`. Mỗi rep tách được là một phần tử trong `attempts`; phiên chỉ `"failed"` khi mọi rep đều bị bỏ qua (`skipped_reason`).

#### B1. Upload video bài tập
- **Endpoint:** `POST /api/sessions/video`
- **Auth:** Có
- **Content-Type:** `multipart/form-data`
- **Form Data:**
  | Field | Kiểu | Bắt buộc | Ràng buộc | Mô tả |
  | :--- | :--- | :---: | :--- | :--- |
  | `file` | `File` | Có | `.mp4`, `.webm`, `.avi`, `.mov`, `.mkv`, `<= 100 MB` | Video tập, có thể gồm nhiều rep; server chỉ đọc 300 giây đầu, mỗi rep hợp lệ dài 3–60 giây |
  | `expected_exercise_code` | `string` | Không | `CTK`, `ELK`, `RTK` trong mapping hiện tại | Bỏ trống nếu muốn AI tự nhận diện bài tập |
  | `prescription_id` | `int` | Không | Phác đồ phải thuộc bệnh nhân và được xếp lịch hôm nay | Gắn video với phác đồ; bài tập và ngưỡng điểm được lấy từ phác đồ. |
- **Response `202 Accepted`:**
  ```json
  {
    "id": 1,
    "user_id": 1,
    "exercise_id": 2,
    "prescription_id": 17,
    "pass_score": 50,
    "expected_exercise_code": "CTK",
    "detected_exercise_code": null,
    "mode": "offline_video",
    "status": "processing",
    "score": null,
    "is_correct": null,
    "total_reps": 0,
    "valid_reps": 0,
    "correct_reps": 0,
    "wrong_exercise_reps": 0,
    "large_error_reps": 0,
    "needs_attention": false,
    "errors_detail": [],
    "duration_seconds": 0.0,
    "video_url": "videos/user_1/96660a4f11214356a5ec7aab91eb2bd8.mp4",
    "error_message": null,
    "notes": null,
    "created_at": "2026-11-21T06:57:10.775066Z",
    "completed_at": null
  }
  ```
- **Lỗi thường gặp:** `400` (sai định dạng file, file rỗng, quá `100 MB`, mã bài không tồn tại/không được model hỗ trợ, hoặc phác đồ không hợp lệ), `503` (chưa có checkpoint AI). Môi trường test hiện tại trả `503` cho cả chấm realtime và upload video do thiếu checkpoint.

---

### Lịch sử & Chi tiết buổi tập

#### C1. Danh sách buổi tập của bản thân
- **Endpoint:** `GET /api/sessions/me`
- **Auth:** Có
- **Query Params:**
  | Param | Kiểu | Mặc định | Mô tả |
  | :--- | :--- | :--- | :--- |
  | `skip` | `int` | `0` | Phân trang (`>= 0`) |
  | `limit` | `int` | `50` | Số lượng tối đa (`1..200`) |
  | `exercise_code` | `string` | `null` | Lọc theo mã bài |
  | `mode` | `string` | `null` | `realtime` hoặc `offline_video` |
  | `status` | `string` | `null` | `in_progress`, `processing`, `completed`, `failed` |
- **Response `200 OK`:** Mảng `WorkoutSessionResponse[]` sắp xếp mới nhất lên đầu.

#### C2. Xem chi tiết 1 buổi tập (bao gồm danh sách từng Rep & Polling kết quả Video)
- **Endpoint:** `GET /api/sessions/{session_id}`
- **Auth:** Có (chủ sở hữu, admin hoặc bác sĩ được gán bệnh nhân mới xem được)
- **Path Param:** `session_id` (`int`)
- **Response `200 OK`:**
  ```json
  {
    "id": 1,
    "user_id": 1,
    "exercise_id": 2,
    "prescription_id": null,
    "pass_score": null,
    "expected_exercise_code": null,
    "detected_exercise_code": "RTK",
    "mode": "offline_video",
    "status": "completed",
    "score": 88.8,
    "is_correct": true,
    "total_reps": 1,
    "valid_reps": 1,
    "correct_reps": 1,
    "wrong_exercise_reps": 0,
    "large_error_reps": 0,
    "needs_attention": false,
    "errors_detail": [
      {
        "attempt_index": 1,
        "duration_seconds": 18.1,
        "visible_ratio": 1.0,
        "skipped": null,
        "detected_exercise": "RTK",
        "verdict": "ĐÚNG",
        "passed": true,
        "score": 88.8,
        "grade": "Tốt",
        "warnings": [],
        "error": null
      }
    ],
    "duration_seconds": 18.1,
    "video_url": "uploads/videos/96660a4f11214356a5ec7aab91eb2bd8.mp4",
    "error_message": null,
    "notes": null,
    "created_at": "2026-11-21T06:57:10.775066Z",
    "completed_at": "2026-11-21T06:57:25.120000Z",
    "attempts": [
      {
        "id": 1,
        "session_id": 1,
        "attempt_index": 1,
        "duration_seconds": 18.1,
        "visible_ratio": 1.0,
        "skipped_reason": null,
        "detected_exercise_code": "RTK",
        "exercise_name": "RTK - Xoay thân (Rotation du tronc)",
        "exercise_confidence": 0.96,
        "verdict": "ĐÚNG",
        "passed": true,
        "score": 88.8,
        "grade": "Tốt",
        "correctness": 90.0,
        "quality": 86.0,
        "error_type": null,
        "body_part": null,
        "severity": null,
        "error_detail": null,
        "warnings": [],
        "raw_assessment": { "...": "..." },
        "created_at": "2026-11-21T06:57:25.100000Z"
      }
    ]
  }
  ```

#### C3. Lấy link xem lại Video đã upload (Presigned URL)
- **Endpoint:** `GET /api/sessions/{session_id}/video-url`
- **Auth:** Có (chủ sở hữu, admin hoặc bác sĩ được gán bệnh nhân)
- **Path Param:** `session_id` (`int`)
- **Response `200 OK`:**
  ```json
  {
    "video_url": "http://localhost:9000/physio-videos/videos/user_1/96660a4f....mp4?X-Amz-Algorithm=...",
    "expires_in": 900,
    "storage_backend": "s3"
  }
  ```
  - Dùng `video_url` này gắn trực tiếp vào video player trên Mobile để phát lại (hết hạn sau `expires_in` giây, mặc định 15 phút).
  - Nếu `storage_backend` là `"local"`, `video_url` là `/api/sessions/{session_id}/video` (khi gọi cần đính kèm Header `Authorization: Bearer <token>`).

---

## 6. API dành cho Admin / Bác sĩ

Admin được quản lý toàn bộ dữ liệu; bác sĩ chỉ được xem bệnh nhân được gán. Chi tiết luồng bác sĩ và phác đồ xem [CARE_API.md](CARE_API.md).

| Method & Path | Mô tả | Tham số / Body chính |
| :--- | :--- | :--- |
| `POST /api/users` | Admin tạo tài khoản bất kỳ; bác sĩ tạo tài khoản bệnh nhân được gán cho mình | Body: `username`, `full_name`, `password` (6..72), `role` (`patient` \| `doctor` \| `admin`) |
| `GET /api/users` | Admin xem danh sách tài khoản | Query: `skip`, `limit`, `role` |
| `PATCH /api/users/{user_id}/status` | Khóa / mở khóa tài khoản | Body: `{"is_active": false}` |
| `POST /api/exercises` | Admin thêm bài tập mới | Body: `code`, `name`, `description`, `guide_url`, `common_errors` |
| `PATCH /api/exercises/{exercise_id}` | Admin sửa thông tin bài tập | Body: các field cần sửa, gồm `common_errors` |
| `POST /api/exercises/{exercise_id}/media` | Admin upload ảnh và/hoặc video hướng dẫn | `multipart/form-data`: `image` (jpg/jpeg/png/webp, tối đa 10 MB), `video` (mp4/webm/mov/avi/mkv, tối đa `MAX_VIDEO_SIZE_MB`); có thể gửi một hoặc cả hai |
| `GET /api/exercises/{exercise_id}/media/{kind}` | Xem ảnh/video hướng dẫn | `kind`: `image` hoặc `video`; API chuyển tiếp sang MinIO hoặc trả file local |
| `GET /api/sessions` | Admin xem buổi tập của mọi bệnh nhân | Query: `skip`, `limit`, `user_id`, `exercise_code`, `mode`, `status` |
| `PATCH /api/sessions/{session_id}/notes` | Admin hoặc bác sĩ phụ trách ghi nhận xét vào buổi tập | Body: `{"notes": "..."}` |
| `POST /api/courses` | Bác sĩ phụ trách giao khóa học cho bệnh nhân | Body: `patient_id`, `name`, `start_date`, `notes`, `days[]` (`day`, `exercises[]` gồm `exercise_id`, `target_reps`, `pass_score`, `notes`) |
| `PUT /api/courses/{course_id}/days/{day}` | Đổi bài của một ngày chưa tới | Body: `{"exercises": [...]}`; mảng rỗng = ngày nghỉ |
| `POST /api/courses/{course_id}/cancel` | Huỷ khóa đang tập | — |
| `GET /api/sessions/reviews` | Danh sách video chờ / đã đánh giá của bệnh nhân mình phụ trách | Query: `review_status` (`pending` \| `reviewed`), `patient_id`, `skip`, `limit` |
| `PUT /api/sessions/{session_id}/review` | Bác sĩ kết luận về một video | Body: `{"result": "passed" \| "needs_retry", "comment": "..."}` |

The admin UI creates the exercise with `POST /api/exercises`, then uploads its selected files with `POST /api/exercises/{exercise_id}/media`. Uploading only one media kind leaves the other existing guide file unchanged.

---

## 7. Những lưu ý RẤT QUAN TRỌNG khi Mobile tích hợp (đặc biệt là Camera)

### 7.1. Lưu ý bắt buộc cho Camera Realtime (`POST /api/sessions/{id}/attempts`)
1. **Dùng đúng `poseWorldLandmarks` (33 điểm 3D thực theo mét), KHÔNG dùng `poseLandmarks` (tọa độ 2D 0..1) và KHÔNG dùng COCO 17 điểm.**
   - Mỗi frame phải có đúng **33 điểm**, mỗi điểm là `[x, y, z, visibility]`.
   - `timestamps` là mảng số thực đơn vị **giây**, bắt buộc tăng dần chặt (`t[i+1] > t[i]`).
2. **KHÔNG lật gương (mirror) khung hình trước khi đưa vào MediaPipe!**
   - Camera trước trên điện thoại thường hiển thị preview lật gương để người dùng dễ nhìn.
   - Hãy **chỉ flip UI hiển thị**, còn khung hình đưa vào MediaPipe Pose bắt buộc phải là **ảnh gốc chưa lật** (và đúng hướng thẳng đứng). Nếu đưa ảnh đã lật gương vào MediaPipe, model sẽ nhận diện ngược tay trái (`LeftArm`) thành tay phải (`RightArm`).
3. **Điều kiện để 1 rep không bị `skipped`:**
   - Thời lượng 1 rep từ **`3.0` giây đến `60.0` giây**.
   - Camera phải thấy rõ toàn thân (đủ **14 khớp chính** gồm 2 vai, 2 khuỷu tay, 2 cổ tay, 2 hông, 2 gối, 2 cổ chân, 2 mũi chân với `visibility >= 0.5`) ở **ít nhất 70% số frame**.
   - **Đầu rep và cuối rep** phải thấy đủ 14 khớp, và không mất dấu khung xương liên tục quá **0.5 giây**.
4. **Cắt biên độ 1 rep trên Mobile:**
   - Model đánh giá trên chuỗi chuyển động hoàn chỉnh của **1 lần tập** (không chấm từng frame đơn lẻ).
   - Chu kỳ chuẩn cho 1 rep: *Giữ yên tư thế chuẩn bị (~1 giây) $\rightarrow$ Thực hiện động tác $\rightarrow$ Trở về tư thế ban đầu (~0.8 giây)* rồi mới đóng gói mảng `[T, 33, 4]` gửi API.
   - Giai đoạn đầu làm Mobile MVP, có thể làm nút **"Bắt đầu rep / Xong rep"** thủ công trước, sau đó mới port thuật toán tự động cắt rep (`AutoAttemptDetector`).
   - *(Mở rộng tương lai: Nếu Mobile không muốn tự chạy `AutoAttemptDetector` hoặc không muốn chạy MediaPipe trên máy cấu hình yếu, Backend có thể bổ sung thêm WebSocket stream frame/landmarks sau này).*

### 7.2. Lưu ý cho Upload Video Offline (`POST /api/sessions/video`)
1. **Hiển thị khung hướng dẫn quay trên Mobile:** Nhắc người tập đặt điện thoại sao cho lấy được **từ đầu tới mũi chân** (không bị cắt chân/đầu gối ở cạnh dưới màn hình) và quay trong khoảng **3 – 60 giây**.
2. **Kiểm tra trước ở Mobile trước khi upload:** Nên chặn sớm nếu video `< 3s`, `> 60s`, hoặc dung lượng `> 100 MB` để đỡ tốn 4G/Wi-Fi upload lên rồi mới bị báo lỗi.
3. **Polling kết quả:** Sau khi nhận `202 Accepted`, Mobile polling `GET /api/sessions/{id}` mỗi **1.5 – 2 giây** (đặt timeout tối đa khoảng 60–90 giây) cho tới khi `status` là `"completed"` hoặc `"failed"`. Nếu `"failed"`, hiển thị `error_message` cho người dùng.
4. **Kết quả của bác sĩ:** Sau khi AI chấm xong, video chờ bác sĩ đánh giá:
   - `review_status = "pending"`: hiển thị "Đang chờ bác sĩ đánh giá" cùng điểm AI.
   - `review_status = "reviewed"`: hiển thị kết luận `review_result` (`passed` = Đạt, `needs_retry` = Cần tập lại) và nhận xét `notes` của bác sĩ. Kết luận này là kết quả cuối, có thể khác điểm AI.
   - `review_status = null`: buổi tập realtime hoặc video đang xử lý, không có bước bác sĩ đánh giá.

### 7.3. Lưu ý hiển thị trạng thái kết quả (`verdict`) trên UI
Model có **3 trạng thái** ở `verdict` (không phải chỉ 2 trạng thái Đúng/Sai):
- `"ĐÚNG"` (`passed = true`): Hiển thị màu xanh + `score` (`0..100`) + `grade` (`Tốt`, `Khá`, `Đạt`...). Nếu `warnings` không rỗng, hiện thêm dòng nhắc nhở nhẹ bên dưới.
- `"SAI"` (`passed = false`): Hiển thị màu đỏ + `score` + `error_detail.message` (tiếng Việt chi tiết: sai lỗi gì, bộ phận nào, mức độ nhẹ/nặng).
- `"CHƯA CHẤM"` (`passed = null`, `score = null`): Xảy ra khi người dùng chọn `expected_exercise_code` là bài A (`ELK`) nhưng lại tập sang bài B (`RTK`). UI nên hiện cảnh báo từ `warnings[0]` thay vì hiện 0 điểm.

### 7.4. Tính năng Backend hiện chưa mở (để Mobile team biết trước)
- **Chưa có API đăng ký tự do / đổi mật khẩu:** Tài khoản bệnh nhân hiện do Admin/Bác sĩ cấp qua `POST /api/users`.
- **Lưu ý nếu xem video qua MinIO LAN/Emulator:** Khi gọi `GET /api/sessions/{id}/video-url`, Backend cần cấu hình `S3_PUBLIC_ENDPOINT_URL` đúng IP LAN/Emulator để link Presigned URL mở được từ điện thoại.

