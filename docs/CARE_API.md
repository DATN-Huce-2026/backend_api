# Patient care API (MVP)

All endpoints require `Authorization: Bearer <token>`. JSON endpoints use `Content-Type: application/json`; video upload uses `multipart/form-data`. Apply the [database migration](../migrations/README.md) before restarting an existing installation.

## Roles and access

- Admin creates doctor accounts with `POST /api/users` and assigns a doctor through `PATCH /api/patients/{patient_id}/profile`.
- A doctor can create patient accounts with `POST /api/users` (`role: "patient"`). The new patient is assigned to that doctor.
- Doctors can read and change only their assigned patients. Patients can read their own profile, prescriptions, plan, and sessions. Admins can access all patients.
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

## Exercise prescription and daily plan

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/api/prescriptions` | Assign one exercise to a patient. |
| `PATCH` | `/api/prescriptions/{id}` | Change dose, schedule, notes, score threshold, or active status. |
| `GET` | `/api/patients/{patient_id}/prescriptions` | List current and past assignments. |
| `GET` | `/api/prescriptions/me/today?day=2026-12-02` | Patient's assigned exercises and progress for a day. Defaults to today in Vietnam time. |

Create example:

```json
{
  "patient_id": 5,
  "exercise_id": 2,
  "target_reps": 10,
  "sets": 2,
  "rest_seconds": 60,
  "weekdays": [0, 2, 4],
  "start_date": "2026-12-02",
  "end_date": "2026-12-30",
  "pass_score": 50,
  "notes": "Follow the individual safety notes"
}
```

`POST /api/prescriptions` returns `201 Created` with a `PrescriptionResponse`:

```json
{
  "id": 17,
  "patient_id": 5,
  "doctor_id": 3,
  "exercise_id": 2,
  "exercise_code": "CTK",
  "exercise_name": "CTK - Che mặt",
  "guide_url": null,
  "guide_image_url": null,
  "guide_video_url": null,
  "target_reps": 10,
  "sets": 2,
  "rest_seconds": 60,
  "weekdays": [0, 2, 4],
  "start_date": "2026-12-02",
  "end_date": "2026-12-30",
  "pass_score": 50,
  "notes": "Follow the individual safety notes",
  "is_active": true,
  "created_at": "2026-12-02T08:00:00Z"
}
```

For `PATCH /api/prescriptions/{id}`, send only the fields to change. Accepted fields are `target_reps` (`1..100`), `sets` (`1..20`), `rest_seconds` (`0..3600`), `weekdays` (unique integers `0..6`), `start_date`, `end_date`, `pass_score` (`0..100` or `null`), `notes`, and `is_active`. The response is the updated `PrescriptionResponse`. An active prescription for the same patient and exercise cannot overlap another active date range (`409`).

`weekdays` uses `0=Monday` through `6=Sunday`; `[]` means every day. One prescription row assigns one exercise. The daily response includes exercise name, guide URL, target reps (`target_reps × sets`), completed valid reps, and `not_started`, `in_progress`, or `completed` status.

`GET /api/patients/{patient_id}/prescriptions` returns `PrescriptionResponse[]` (active and historical rows), accessible to the patient, the assigned doctor, or an admin. `GET /api/prescriptions/me/today?day=YYYY-MM-DD` is patient-only; `day` is optional and defaults to today's date in `Asia/Ho_Chi_Minh`. It returns `PlanItem[]`:

```json
[
  {
    "prescription": {
      "id": 17,
      "patient_id": 5,
      "doctor_id": 3,
      "exercise_id": 2,
      "exercise_code": "CTK",
      "exercise_name": "CTK - Che mặt",
      "guide_url": null,
      "guide_image_url": null,
      "guide_video_url": null,
      "target_reps": 10,
      "sets": 2,
      "rest_seconds": 60,
      "weekdays": [0, 2, 4],
      "start_date": "2026-12-02",
      "end_date": "2026-12-30",
      "pass_score": 50,
      "notes": null,
      "is_active": true,
      "created_at": "2026-12-02T08:00:00Z"
    },
    "status": "not_started",
    "valid_reps": 0,
    "target_total_reps": 20
  }
]
```

The patient app can call `GET /api/exercises/{exercise_id}` for the exercise description and `common_errors` before training.

To count a workout toward a prescription, send its `prescription_id` when creating a realtime session (`POST /api/sessions`) or uploading a video (`POST /api/sessions/video`, form field). The exercise code is inferred from the prescription. The pass score is copied to the session and used for AI scoring. Sessions without a prescription still work as free practice and do not count toward the daily plan.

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
| `GET` | `/api/patients/{patient_id}/sessions` | List an assigned patient's sessions. |
| `GET` | `/api/sessions/{session_id}` | Read attempts and AI assessment for an assigned patient. |
| `GET` | `/api/patients/{patient_id}/report?from=2026-12-01&to=2026-12-31` | Daily scores and reps, error/body part/severity counts, schedule adherence. Maximum range: 93 calendar days. |
| `PATCH` | `/api/sessions/{session_id}/notes` | Save clinician feedback on a session. |

`GET /api/patients/{patient_id}/sessions?skip=0&limit=50` is clinician-only and returns `WorkoutSessionResponse[]`. `GET /api/sessions/{session_id}` returns a `WorkoutSessionDetailResponse` with the session fields and `attempts[]`; the patient owner, admin, or assigned doctor can read it. Session objects include `prescription_id` and `pass_score` in addition to their exercise, status, score, rep totals, notes, and timestamps.

`PATCH /api/sessions/{session_id}/notes` accepts:

```json
{"notes": "Increase range gradually; stop if pain increases."}
```

It returns the updated `WorkoutSessionResponse`. Only an admin or the patient's assigned doctor can update notes.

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

Common responses: `400` for invalid business input or an unsupported exercise code, `401` for a missing/invalid token, `403` for a role or patient-assignment violation, `404` when the patient/session/exercise does not exist, `409` for an overlapping active prescription, `422` for schema validation, and `503` when AI cannot load its checkpoint or dependencies.

Reports count only completed sessions and valid attempts. Adherence uses the active prescriptions that exist when the report is requested, so later prescription edits can change historical adherence. Mobile exercise responses include `common_errors` as a map from error code to the supplied description.
