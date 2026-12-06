# API Guide (for the frontend)

Base URL (local): `http://127.0.0.1:8000` - live docs with a "Try it out" button at `/docs`.
Errors always look like `{"detail": "message"}` (validation errors give a list in `detail`).

## Login and token
Send the token with every request except register/login:
`Authorization: Bearer <access_token>`

Roles: `citizen`, `officer`, `admin`.

### POST /auth/register  (JSON)
```json
{"name": "Asha", "email": "asha@example.com", "password": "min8chars"}
```
-> `201` user: `{id, name, email, role, department_id}` (always a citizen)

### POST /auth/login  (**form data, not JSON**: `application/x-www-form-urlencoded`)
Fields: `username` (the email) and `password`.
-> `{access_token, token_type, user}`

```js
const body = new URLSearchParams({ username: email, password });
const res = await fetch(`${API}/auth/login`, { method: "POST", body });
const { access_token, user } = await res.json();
```

### GET /auth/me
-> current user.

### POST /auth/staff  (admin only, JSON)
```json
{"name": "Road Officer", "email": "officer@example.com", "password": "Officer@123",
 "role": "officer", "department_id": 1}
```

## Complaints

### POST /complaints  (**multipart/form-data**)
| Field | Required | Notes |
|---|---|---|
| title | yes | 3-200 chars |
| description | yes | at least 10 chars |
| lat, lng | yes | numbers |
| address | no | text |
| category | no | Roads, Water Supply, Sanitation, Electricity, Parks, Other. If empty, the AI picks it |
| severity | no | 1-5, default 3 |
| files | no | photos (JPG/PNG/WEBP, max 5 MB each). Repeat the field for several photos |

```js
const fd = new FormData();
fd.append("title", title); fd.append("description", description);
fd.append("lat", lat); fd.append("lng", lng); fd.append("severity", 4);
photos.forEach(f => fd.append("files", f));
await fetch(`${API}/complaints`, { method: "POST", headers: { Authorization: `Bearer ${token}` }, body: fd });
```
-> `201`: the complaint (see "Complaint object") plus
`duplicate_detected` (bool), `duplicate_similarity` (0-1 or null), `message` (text to show the user).
If `duplicate_detected` is true, `duplicate_of` is the id of the original complaint.

### GET /complaints
Query params (all optional): `status_` (note the underscore), `category`, `department_id`,
`mine=true`, `include_duplicates=true`, `skip`, `limit` (max 100).
Sorted by priority, highest first. Duplicates are hidden unless asked for.
-> list of complaints (without factors/history/media).

### GET /complaints/{id}
-> full complaint object.

### POST /complaints/{id}/upvote
Support an existing issue (once per user, not your own). If the complaint is a duplicate, the support goes to
the original. -> full complaint object.

### Complaint object
```json
{
  "id": 1, "user_id": 2, "title": "...", "description": "...", "category": "Roads",
  "lat": 12.97, "lng": 77.59, "address": "...",
  "status": "assigned", "priority_score": 48.8, "support_count": 2,
  "department_id": 1, "department_name": "Roads", "duplicate_of": null,
  "created_at": "2026-11-29T08:00:18",
  "factors": [{"factor_name": "Severity reported", "value": 0.75, "weight": 0.35, "contribution": 26.2}],
  "history": [{"old_status": null, "new_status": "submitted", "note": "...", "changed_by": 2, "timestamp": "..."}],
  "media": [{"id": 1, "file_url": "/uploads/abc.jpg", "type": "initial"}]
}
```
- `factors` explain the priority score (show them to users for transparency).
- `media.type` is `initial` (citizen photo) or `resolution_evidence` (officer proof).
- Show a photo with `API + file_url`, e.g. `http://127.0.0.1:8000/uploads/abc.jpg`.
- Statuses: `submitted, assigned, in_progress, resolved, verified, closed, reopened`.

## Officer workflow (officers of that department only)

### PATCH /complaints/{id}/status  (JSON)
```json
{"status": "in_progress", "note": "Team sent to site"}
```
Allowed only from `assigned` or `reopened` -> `in_progress`.

### POST /complaints/{id}/evidence  (multipart/form-data)
Fields: `photo` (required image), `files` (more photos, optional), `note` (optional).
Complaint must be `in_progress`. Moves it to `resolved`.

## Verification (only the citizen who reported it)

### POST /complaints/{id}/verify  (JSON)
```json
{"result": "approved", "remarks": "Fixed, thanks"}
```
`result` is `approved` (-> `closed`, linked duplicates close too) or `rejected`
(-> `reopened`; `remarks` is required). Complaint must be `resolved`.

## Admin only

### GET /admin/analytics
-> `totals`, `by_status`, `verification`, `departments[]` (open, closed, avg_resolution_hours, ...),
`top_priority_open[]`, `last_7_days[]`.

### POST /admin/recalculate-priorities
Refreshes scores of open complaints. -> `{"updated": 3}`

## Departments (ids)
`GET /departments` returns `[{id, name}]` (login required).
Seeded in this order: 1 Roads, 2 Water Supply, 3 Sanitation, 4 Electricity, 5 Parks, 6 Other.
