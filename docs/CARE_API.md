# Patient care API (MVP)

All endpoints require `Authorization: Bearer <token>`. JSON endpoints use `Content-Type: application/json`; video upload uses `multipart/form-data`. Apply the [database migration](../migrations/README.md) before restarting an existing installation.

## Roles and access

- Admin creates doctor accounts with `POST /api/users` and assigns a doctor through `PATCH /api/patients/{patient_id}/profile`.
- A doctor can create patient accounts with `POST /api/users` (`role: "patient"`). The new patient is assigned to that doctor.
- Doctors can read and change only their assigned patients. Patients can read their own profile, courses, prescriptions, plan, and sessions. Admins can access all patients.
- Patients can read their own report. `GET /api/patients/{patient_id}/sessions` is clinician-only; patients use `GET /api/sessions/me` for their own session list.
- `POST /api/users`, `GET /api/patients`, patient profile, prescription, session, and report APIs return JSON. Invalid request schemas return `422`; application errors use `{"detail": "..."}`.

## Account management

| Method | Path | Who can call it | Input | Output |
| --- | --- | --- | --- | --- |
| `POST` | `/api/users` | Admin; doctor can create patients only | JSON body below | `201` and `UserResponse` |
| `GET` | `/api/users?skip=0&limit=100&role=patient` | Admin only | Optional `skip`, `limit`, `role` | `UserResponse[]` |
| `PATCH` | `/api/users/{user_id}/status` | Admin only | `{"is_active": false}` | Updated `UserResponse` |

Create body:

```json
{
  "username": "patient01",
  "full_name": "Nguyễn Văn A",
  "password": "change-me",
  "role": "patient"
}
```

`username` is `3..50` characters, `password` is `6..72`, and `role` is `patient`, `doctor`, or `admin` (default `patient`). A doctor can only create a patient; that patient is assigned to the creating doctor. Admins can create any role. The response shape is:

```json
{
  "id": 5,
  "username": "patient01",
  "full_name": "Nguyễn Văn A",
  "role": "patient",
  "is_active": true,
  "created_by_id": 3,
  "created_at": "2026-12-02T08:00:00Z"
}
```

Changing status does not return a separate message; the updated user object is returned. A locked account cannot log in (`403`).

## Patient profile

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/patients?search=&skip=0&limit=50` | List patients visible to the clinician. |
| `GET` | `/api/patients/{patient_id}/profile` | Read diagnosis, injury history, goals, safety notes, and doctor. |
| `PATCH` | `/api/patients/{patient_id}/profile` | Update medical profile; only admin may change `doctor_id`. |

Profile update example:

```json
{
  "doctor_id": 3,
  "diagnosis": "Shoulder rehabilitation",
  "injury_history": "Prior shoulder injury",
  "treatment_goals": "Improve shoulder mobility",
  "safety_notes": "Follow the treating clinician's limits"
}
```

`GET` and `PATCH` return the same profile shape:

```json
{
  "patient_id": 5,
  "doctor_id": 3,
  "doctor_full_name": "Nguyễn Thị B",
  "diagnosis": "Shoulder rehabilitation",
  "injury_history": "Prior shoulder injury",
  "treatment_goals": "Improve shoulder mobility",
  "safety_notes": "Follow the treating clinician's limits"
}
```

All fields in a `PATCH` are optional. A doctor can update the medical fields for an assigned patient; only an admin can include `doctor_id`. Assigning another doctor transfers active prescriptions to that doctor. Setting `doctor_id` to `null` deactivates the patient's active prescriptions.

`GET /api/patients?search=&skip=0&limit=50` is for admins and doctors. `search` matches username or full name; `skip >= 0`; `limit` is `1..200`. It returns a list shaped like:

```json
[
  {
    "user": {
      "id": 5,
      "username": "patient01",
      "full_name": "Nguyễn Văn A",
      "role": "patient",
      "is_active": true,
      "created_by_id": 3,
      "created_at": "2026-12-02T08:00:00Z"
    },
    "doctor_id": 3
  }
]
```

## Courses and daily plan

A doctor assigns a **course**: a day-by-day plan of exercises from the exercise catalog. Day `1` is the course `start_date`, day `2` the next calendar day, and so on. A day that is not listed is a rest day. Each exercise of a day has a target number of reps and an optional pass score.

```
Course "Knee rehab", start 2026-12-10
├── Day 1 (2026-12-10): CTK × 3
├── Day 2 (2026-12-11): ELK × 3
└── Day 3 (2026-12-12): CTK × 2, ELK × 2
```

A patient has at most one `active` course. A new course can be assigned only after the current one is `completed` or `cancelled`. A course becomes `completed` automatically once its last day has passed. A day stays on the calendar even if the patient skips it: the next day continues with the next course day, and the skipped exercises are shown as `missed`.

| Method | Path | Who can call it | Purpose |
| --- | --- | --- | --- |
| `POST` | `/api/courses` | Admin or assigned doctor | Assign a course. |
| `GET` | `/api/patients/{patient_id}/courses` | Patient (own), assigned doctor, admin | All courses of a patient, newest first. |
| `GET` | `/api/courses/{course_id}` | Patient (own), assigned doctor, admin | One course with its days, exercises, progress and submitted videos. |
| `GET` | `/api/courses/me/current` | Patient | The patient's active course, or `null`. |
| `PATCH` | `/api/courses/{course_id}` | Admin or assigned doctor | Rename the course or change its notes. |
| `PUT` | `/api/courses/{course_id}/days/{day}` | Admin or assigned doctor | Replace the exercises of an upcoming day. |
| `POST` | `/api/courses/{course_id}/cancel` | Admin or assigned doctor | Cancel an active course. |
| `GET` | `/api/patients/{patient_id}/prescriptions` | Patient (own), assigned doctor, admin | Every exercise row of every course, plus older standalone prescriptions. |
| `GET` | `/api/prescriptions/me/today?day=2026-12-02` | Patient | Exercises scheduled for a day and their progress. Defaults to today in Vietnam time. |

Create body:

```json
{
  "patient_id": 5,
  "name": "Knee rehab",
  "start_date": "2026-12-10",
  "notes": "Stop if pain increases",
  "days": [
    {"day": 1, "exercises": [{"exercise_id": 2, "target_reps": 3}]},
    {"day": 2, "exercises": [{"exercise_id": 3, "target_reps": 3}]},
    {"day": 3, "exercises": [
      {"exercise_id": 2, "target_reps": 2},
      {"exercise_id": 3, "target_reps": 2, "pass_score": 60, "notes": "Slow down"}
    ]}
  ]
}
```

- `name` is `1..150` characters. `start_date` must be today or later.
- `days` needs at least one entry. `day` is `1..365` and unique. Each day needs at least one exercise, and an exercise can appear only once per day.
- `target_reps` is `1..100`. `pass_score` is `0..100` or omitted; it is used for AI scoring of that exercise.
- Every exercise must exist and be supported by the installed AI model (`400` otherwise).
- The patient must have an assigned doctor (`400`). An existing active course returns `409`.
- `end_date` is computed from the highest `day`.

`POST` returns `201 Created`; every course endpoint returns a `CourseResponse`:

```json
{
  "id": 4,
  "patient_id": 5,
  "doctor_id": 3,
  "doctor_full_name": "Nguyễn Thị B",
  "name": "Knee rehab",
  "notes": "Stop if pain increases",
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

- Course `status`: `active`, `completed` or `cancelled`. `current_day` is the course day matching today, or `null` when the course is not running today.
- Exercise and day `status`:
  - `upcoming`: the day has not come yet;
  - `not_started`: today, nothing submitted;
  - `in_progress`: today, submitted but not enough valid reps yet;
  - `completed`: valid reps from completed sessions reached `target_reps`;
  - `missed`: the day has passed without reaching the target;
  - `cancelled`: removed by a course cancellation.
- `total_items` counts exercises that are not cancelled. `completed_items` and `missed_items` count exercises in those states.
- `sessions` lists every workout submitted for that exercise, oldest first, with the AI score and the doctor's review state.

`PATCH /api/courses/{course_id}` accepts `name` and `notes`. Only an active course can be changed.

`PUT /api/courses/{course_id}/days/{day}` replaces the exercises of one day, using the same exercise objects as the create body:

```json
{"exercises": [{"exercise_id": 2, "target_reps": 5}]}
```

Only days after today can be changed; today and past days return `400`. A day beyond the current last day extends `end_date`. An empty `exercises` list turns the day into a rest day and can shorten `end_date`. A course must keep at least one exercise.

`POST /api/courses/{course_id}/cancel` sets `status` to `cancelled`. Exercises from today onward become `cancelled` and leave the patient's daily plan. Past days keep their results.

When an admin assigns another doctor to the patient, the active course moves to that doctor. Setting `doctor_id` to `null` cancels the active course.

Each exercise of a course day is stored as a prescription with `course_id` and `day_index`. `PrescriptionResponse` includes both fields (`null` for older standalone prescriptions). Course exercises have `sets = 1`, `rest_seconds = 0`, `weekdays = []` and `start_date = end_date` = the scheduled date. Standalone prescriptions can no longer be created. `PATCH /api/prescriptions/{id}` still works for older standalone prescriptions; a course exercise returns `400` and must be changed through the course.

`GET /api/prescriptions/me/today?day=YYYY-MM-DD` is patient-only and returns `PlanItem[]`:

```json
[
  {
    "prescription": {
      "id": 21,
      "patient_id": 5,
      "doctor_id": 3,
      "exercise_id": 2,
      "course_id": 4,
      "day_index": 1,
      "exercise_code": "CTK",
      "exercise_name": "CTK - Che mặt",
      "guide_url": null,
      "guide_image_url": "/api/exercises/2/media/image",
      "guide_video_url": "/api/exercises/2/media/video",
      "target_reps": 3,
      "sets": 1,
      "rest_seconds": 0,
      "weekdays": [],
      "start_date": "2026-12-10",
      "end_date": "2026-12-10",
      "pass_score": null,
      "notes": null,
      "is_active": true,
      "created_at": "2026-12-09T08:00:00Z"
    },
    "status": "not_started",
    "valid_reps": 0,
    "target_total_reps": 3
  }
]
```

The patient app can call `GET /api/exercises/{exercise_id}` for the exercise description and `common_errors` before training.

To count a workout toward a course exercise, send `prescription.id` from today's plan as `prescription_id` when creating a realtime session (`POST /api/sessions`) or uploading a video (`POST /api/sessions/video`, form field). The exercise code is inferred from the prescription. The pass score is copied to the session and used for AI scoring. Sessions without a prescription still work as free practice and do not count toward the daily plan.

Realtime session request example:

```json
{"prescription_id": 17}
```

`prescription_id` is optional. `expected_exercise_code` is also optional for free practice. If a prescription is supplied, it must belong to the signed-in patient and be scheduled for the current day; the backend takes the exercise and `pass_score` from that prescription. The session response includes both `prescription_id` and `pass_score`.

For video upload, send `file` plus optional form fields `prescription_id` and `expected_exercise_code`. A successful request returns `202 Accepted` with a `WorkoutSessionResponse`; the response includes `prescription_id` and `pass_score` when linked to a prescription.

The backend checks that the prescription belongs to the patient and is scheduled for the current day. A realtime attempt represents one rep; an uploaded video is split into reps by the server, as described in [MOBILE_API.md](MOBILE_API.md). When a session has an expected exercise, the AI scores errors against that exercise. An attempt recognised as a different exercise gets `error_type = "WrongExercise"` and score `0`. It is counted in `wrong_exercise_reps` and excluded from `valid_reps`, the average score, the prescription progress and `error_types`. `detected_exercise_code` is the exercise the model recognised, which can differ from the expected one. Each session also returns `large_error_reps`, the number of valid reps with severity `LargeError` (wrong-exercise reps are not counted). `needs_attention` is `true` when `large_error_reps >= 3` or the session score is below `50`. The patient report counts these completed sessions in `attention_sessions`. The installed AI package must support the exercise code; otherwise session creation returns `400`. The exercise catalog has eight seeded codes, while the AI mapping in the currently tested environment includes `CTK`, `ELK`, and `RTK` only. The tested environment also lacks the configured model checkpoint, so skeleton assessment and video upload return `503` until the checkpoint is installed.

## Doctor progress and feedback

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/sessions/reviews?review_status=pending` | Uploaded videos waiting for the doctor's review, across the doctor's patients. |
| `PUT` | `/api/sessions/{session_id}/review` | Record the doctor's conclusion and comment on an uploaded video. |
| `GET` | `/api/patients/{patient_id}/sessions` | List an assigned patient's sessions. |
| `GET` | `/api/sessions/{session_id}` | Read attempts and AI assessment for an assigned patient. |
| `GET` | `/api/patients/{patient_id}/report?from=2026-12-01&to=2026-12-31` | Daily scores and reps, error/body part/severity counts, schedule adherence. Maximum range: 93 calendar days. |
| `PATCH` | `/api/sessions/{session_id}/notes` | Save clinician feedback on a session. |

`GET /api/patients/{patient_id}/sessions?skip=0&limit=50` is clinician-only and returns `WorkoutSessionResponse[]`. `GET /api/sessions/{session_id}` returns a `WorkoutSessionDetailResponse` with the session fields and `attempts[]`; the patient owner, admin, or assigned doctor can read it. Session objects include `prescription_id` and `pass_score` in addition to their exercise, status, score, rep totals, notes, and timestamps.

### Doctor review of uploaded videos

The doctor reviews each uploaded video (`mode = "offline_video"`) after the AI has finished with it (`status` is `completed` or `failed`). Realtime sessions are not reviewed.

Every session object has these review fields:

| Field | Values |
| --- | --- |
| `review_status` | `pending`: waiting for the doctor; `reviewed`: the doctor has concluded; `null`: not reviewable (realtime, or the video is still processing). |
| `review_result` | `passed` or `needs_retry`; `null` until reviewed. It is the doctor's final conclusion and can differ from the AI score. |
| `notes` | The doctor's comment. |
| `reviewed_by_id`, `reviewed_at` | Who reviewed it and when. |

`GET /api/sessions/reviews` is for admins and doctors. A doctor sees the sessions of their assigned patients; an admin sees all. Query:

- `review_status`: `pending` (default) or `reviewed`;
- `patient_id`: optional, only that patient (`403` if the doctor is not assigned);
- `skip`, `limit` (`1..200`, default `50`).

Pending videos are ordered with `needs_attention` sessions first, then oldest first. Reviewed videos are ordered by `reviewed_at`, newest first. Response:

```json
[
  {
    "session": {"id": 40, "mode": "offline_video", "status": "completed", "score": 42.0, "needs_attention": true, "review_status": "pending", "...": "WorkoutSessionResponse fields"},
    "patient_id": 5,
    "patient_full_name": "Nguyễn Văn A",
    "exercise_name": "CTK - Che mặt",
    "course_id": 4,
    "course_name": "Knee rehab",
    "day_index": 1,
    "scheduled_date": "2026-12-10"
  }
]
```

`course_id`, `course_name`, `day_index` and `scheduled_date` are `null` for videos that are not linked to a course exercise.

`PUT /api/sessions/{session_id}/review` is for an admin or the patient's assigned doctor:

```json
{"result": "needs_retry", "comment": "Knee drifts inward; keep it in line with the toes."}
```

`result` is required. `comment` is optional and replaces `notes`. The doctor can call it again to change the conclusion. It returns the updated `WorkoutSessionResponse`. Reviewing a realtime session or a video that is still processing returns `400`.

The patient reads the result through `GET /api/sessions/{session_id}`, `GET /api/sessions/me` or the course detail.

### Session notes

`PATCH /api/sessions/{session_id}/notes` changes only the comment, without a conclusion. It accepts:

```json
{"notes": "Increase range gradually; stop if pain increases."}
```

It returns the updated `WorkoutSessionResponse`. Only an admin or the patient's assigned doctor can update notes.

## Notifications

Every user has an in-app notification list. Notifications are created by backend events; there is no API to create them.

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/notifications?unread_only=false&skip=0&limit=50` | The signed-in user's notifications, newest first. |
| `GET` | `/api/notifications/unread-count` | `{"count": 3}` for the bell badge. |
| `POST` | `/api/notifications/{id}/read` | Mark one notification as read; returns it. `404` if it belongs to someone else. |
| `POST` | `/api/notifications/read-all` | Mark all as read; returns `{"updated": 3}`. |

Notification shape:

```json
{
  "id": 12,
  "type": "video_needs_attention",
  "title": "Video cần chú ý",
  "body": "Nguyễn Văn A đã nộp video CTK - Che mặt (ngày 1, khóa \"Phục hồi gối\"): 30 điểm, 3 rep lỗi nặng.",
  "data": {"session_id": 40, "patient_id": 5, "course_id": 4, "day_index": 1},
  "read_at": null,
  "created_at": "2026-12-10T09:01:00Z"
}
```

`title` and `body` are ready to display. Use `type` and `data` to open the right screen.

| `type` | Recipient | When | `data` |
| --- | --- | --- | --- |
| `course_assigned` | Patient | A doctor assigns a course. | `course_id` |
| `course_cancelled` | Patient | The doctor cancels the course, or an admin removes the patient's doctor. | `course_id` |
| `daily_reminder` | Patient | Once a day, from `DAILY_REMINDER_HOUR` (default 07:00 Vietnam time), when today's course exercises are not finished yet. | `course_id`, `day_index`, `date` |
| `ai_result_ready` | Patient | The AI has scored an uploaded video. | `session_id`, `patient_id`, `course_id`, `day_index` |
| `ai_result_failed` | Patient | The AI could not score an uploaded video. | same as above |
| `session_reviewed` | Patient | The doctor records or changes a review conclusion. | same as above, plus `review_result` |
| `video_submitted` | Assigned doctor | The AI has scored a patient's video. | `session_id`, `patient_id`, `course_id`, `day_index` |
| `video_needs_attention` | Assigned doctor | Same as `video_submitted`, sent instead of it when the session has `needs_attention`. | same as above |
| `session_missed` | Course doctor | A course day has passed without all of its exercises completed. | `course_id`, `patient_id`, `day_index`, `date` |

`course_id` and `day_index` are `null` for videos that are not linked to a course. Realtime sessions do not create notifications.

`daily_reminder` and `session_missed` come from a job that runs inside the API process every `NOTIFICATION_JOB_INTERVAL_SECONDS` (default 300). The job catches up after a restart: it looks back two days for missed course days. Each reminder and missed-day alert is sent at most once. Set `NOTIFICATION_JOBS_ENABLED=false` to turn the job off.

## Patient report

The report query requires both `from` and `to` (`YYYY-MM-DD`), with a maximum range of 93 calendar days. The patient, assigned doctor, or an admin can read it. Response shape:

```json
{
  "patient_id": 5,
  "from_date": "2026-12-01",
  "to_date": "2026-12-02",
  "total_sessions": 1,
  "valid_reps": 10,
  "correct_reps": 8,
  "wrong_exercise_reps": 0,
  "attention_sessions": 0,
  "correct_rate_percent": 80.0,
  "average_score": 75.5,
  "scheduled_exercises": 2,
  "completed_exercises": 1,
  "adherence_percent": 50.0,
  "error_types": {"Error1": 2},
  "body_parts": {"LeftArm": 2},
  "severities": {"SmallError": 2},
  "daily": [
    {
      "date": "2026-12-01",
      "sessions": 1,
      "valid_reps": 10,
      "correct_reps": 8,
      "wrong_exercise_reps": 0,
      "average_score": 75.5
    }
  ]
}
```

Adherence is the percentage of scheduled exercise days that reached the target number of valid reps. Failed and skipped reps do not count. Reports reflect the *current* active prescriptions; changes to a prescription can change historical adherence calculations.

The exercise catalog is seeded with the eight codes in the BA document. Its `common_errors` field contains the supplied error descriptions. `CTK` has no detailed descriptions in that document, so its value is empty. Guide video URLs are entered by an admin through the exercise API.

Common responses: `400` for invalid business input or an unsupported exercise code, `401` for a missing/invalid token, `403` for a role or patient-assignment violation, `404` when the patient/session/exercise/course does not exist, `409` for an active course that already exists or an overlapping active prescription, `422` for schema validation, and `503` when AI cannot load its checkpoint or dependencies.

Reports count only completed sessions and valid attempts. Adherence uses the active prescriptions that exist when the report is requested, so later prescription edits can change historical adherence. Mobile exercise responses include `common_errors` as a map from error code to the supplied description.
