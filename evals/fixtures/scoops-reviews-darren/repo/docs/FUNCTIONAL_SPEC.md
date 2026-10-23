# Functional spec: Scoops

Version 1, accepted.

Scoops is a flavor-discovery and review website for an ice cream shop. Anonymous visitors browse the full flavor catalog, open a flavor to read its description, tags, average star rating and member reviews, and can search/filter/sort the catalog. Creating an account and signing in turns a visitor into a member, who may leave exactly one star rating (1-5) plus optional text per flavor, and later edit or delete that review. Staff — identified by an email allowlist rather than a stored role — maintain the catalog (add, edit, archive flavors) and moderate reviews (hide, unhide, or permanently remo

## Overview

Scoops is a flavor-discovery and review website for an ice cream shop. Anonymous visitors browse the full flavor catalog, open a flavor to read its description, tags, average star rating and member reviews, and can search/filter/sort the catalog. Creating an account and signing in turns a visitor into a member, who may leave exactly one star rating (1-5) plus optional text per flavor, and later edit or delete that review. Staff — identified by an email allowlist rather than a stored role — maintain the catalog (add, edit, archive flavors) and moderate reviews (hide, unhide, or permanently remove ones that break guidelines). Scoops is strictly a reviewing site: there is no ordering, cart or payment flow.

The system has three flows: (1) discovery — browse/search/filter/sort active flavors and read their visible reviews and computed average rating; (2) member contribution — sign up or sign in, write a review on a flavor not yet reviewed, edit or delete that review while it remains visible; (3) staff administration — manage the flavor lifecycle (active → archived, one-way) and the review lifecycle (visible ↔ hidden, or → removed, one-way), with removal freeing the member to submit a fresh review later. Average ratings and review counts are always computed from visible reviews only, so hidden/removed reviews and archived flavors disappear from everything a visitor sees while their records are retained for audit.

Technically this is a single Node.js 22+ process using only built-in modules (`node:http`, `node:fs`, `node:test`) serving a vanilla-JS, server-rendered-shell SPA from `public/`. Each feature (auth, flavors, reviews) ships as a vertical slice: one API route module, one UI module, and its tests. Data lives in a single JSON file (`data/db.json`) behind `lib/store.js` collections. Passwords are scrypt-hashed; sessions are opaque server-side tokens held in an HttpOnly cookie that expires after 24 hours; staff status is resolved per-request by checking the signed-in member's email against a static allowlist file, not a stored field.

## API endpoints

| ID | Method | Path | Roles | Summary | Request | Responses | Stories |
|---|---|---|---|---|---|---|---|
| EP-001 | GET | /* | - | Serves the SPA shell (index.html) for any non-API GET route, plus static assets (CSS/JS) from public/, enabling client-side routing with no server-rendered per-page routes. | - | 200 HTML shell or static asset text/html \| text/css \| application/javascript | US-001, US-002, US-003, US-004, US-005, US-006, US-007, US-008 |
| EP-002 | GET | /api/tags | - | Returns the fixed, server-defined tag vocabulary used for flavor tagging and catalog filtering. | - | 200 Fixed tag list {"tags":["dairy-free","vegan","gluten-free","nut-free","sugar-free","seasonal","classic","limited-edition"]} | US-002, US-003, US-005 |
| EP-003 | POST | /api/auth/signup | - | Creates a member account and signs them in. | {email: string, password: string (>=8 chars), displayName: string (2-30 chars)} | 201 Account created, session cookie set {id, email, displayName}; 400 Validation error, email already in use, or display name already in use {error} | US-001 |
| EP-004 | POST | /api/auth/signin | - | Signs an existing member in. | {email: string, password: string} | 200 Session cookie set {id, email, displayName}; 401 Invalid credentials (generic message) {error} | US-001 |
| EP-005 | POST | /api/auth/signout | member, staff | Invalidates the current session. | - | 204 Session invalidated | US-001 |
| EP-006 | GET | /api/auth/me | - | Returns the current session's identity, or an anonymous indicator, for the SPA to render auth-aware UI. | - | 200 Current identity {signedIn: boolean, id?, email?, displayName?, isStaff?: boolean} | US-001, US-006, US-007, US-008 |
| EP-007 | GET | /api/flavors | - | Lists active flavors, optionally searched, filtered and sorted. | query: q? (name substring), tags? (csv, OR match), minRating? (1-5), sort? (rating\|popularity) | 200 Matching active flavors [{id, name, description, tags, avgRating: number\|null, reviewCount}] | US-003, US-005 |
| EP-008 | POST | /api/flavors | staff | Creates a new flavor. | {name: string, description: string, tags: string[]} | 201 Flavor created with status 'active' {id, name, description, tags, status, createdAt}; 400 Missing name/description or invalid tag {error}; 401 Not signed in {error}; 403 Signed in but not staff {error} | US-002 |
| EP-009 | GET | /api/flavors/:id | - | Returns a flavor's detail, computed average rating and its visible reviews. | - | 200 Flavor detail with embedded visible reviews {id, name, description, tags, avgRating: number\|null, reviewCount, reviews: [{id, authorDisplayName, rating, text, createdAt, canEdit}]}; 404 Flavor does not exist or is archived {error} | US-004, US-006, US-007, US-008 |
| EP-010 | PATCH | /api/flavors/:id | staff | Edits an existing flavor's name, description or tags. | {name?: string, description?: string, tags?: string[]} | 200 Updated flavor {id, name, description, tags, status, updatedAt}; 400 Validation error {error}; 401 Not signed in {error}; 403 Not staff {error}; 404 Flavor not found {error} | US-002 |
| EP-011 | DELETE | /api/flavors/:id | staff | Archives (soft-deletes) a flavor; its record and existing reviews are retained. | - | 200 Flavor archived {id, status: "archived", archivedAt}; 401 Not signed in {error}; 403 Not staff {error}; 404 Flavor not found {error} | US-002 |
| EP-012 | POST | /api/flavors/:id/reviews | member, staff | Creates the signed-in member's review on a flavor they haven't yet reviewed. | {rating: integer (1-5), text?: string (<=2000 chars)} | 201 Review created with status 'visible'; flavor average rating and count updated {id, flavorId, rating, text, status, createdAt}; 400 Invalid rating/text length, or member already has a visible/hidden review on this flavor {error}; 401 Not signed in {error}; 404 Flavor not found or archived {error} | US-006 |
| EP-013 | PATCH | /api/reviews/:id | member, staff | Edits the author's own visible review. | {rating?: integer (1-5), text?: string (<=2000 chars)} | 200 Updated review; flavor average rating recalculated {id, rating, text, updatedAt}; 400 Invalid rating/text length {error}; 401 Not signed in {error}; 403 Not the author, or review is locked while hidden {error}; 404 Review not found {error} | US-007 |
| EP-014 | DELETE | /api/reviews/:id | member, staff | Removes the author's own visible review (soft 'removed' status); no longer counted in average rating or review count. | - | 200 Review removed {id, status: "removed"}; 401 Not signed in {error}; 403 Not the author, or review is locked while hidden {error}; 404 Review not found {error} | US-007 |
| EP-015 | POST | /api/reviews/:id/hide | staff | Staff hides a visible review. | {reason?: string (<=500 chars)} | 200 Review hidden; excluded from average rating and count {id, status: "hidden"}; 400 Review already removed (permanent) {error}; 401 Not signed in {error}; 403 Not staff {error}; 404 Review not found {error} | US-008 |
| EP-016 | POST | /api/reviews/:id/unhide | staff | Staff unhides a previously hidden review. | - | 200 Review visible again; included in average rating and count {id, status: "visible"}; 400 Review is not currently hidden (e.g. already removed) {error}; 401 Not signed in {error}; 403 Not staff {error}; 404 Review not found {error} | US-008 |
| EP-017 | POST | /api/reviews/:id/remove | staff | Staff permanently removes a visible or hidden review. | {reason?: string (<=500 chars)} | 200 Review permanently removed {id, status: "removed"}; 400 Review already removed {error}; 401 Not signed in {error}; 403 Not staff {error}; 404 Review not found {error} | US-008 |

## Entities

**ENT-Member** A registered account holder; becomes 'staff' for authorization purposes when their email is present in the staff allowlist file, not via a stored field.
| Field | Type | Required | Constraints |
|---|---|---|---|
| id | string | yes | UUID v4, primary key |
| email | string | yes | valid email format; unique across members, compared case-insensitively |
| password_hash | string | yes | scrypt hash+salt; never included in any API response or log line |
| display_name | string | yes | 2-30 characters, trimmed; unique across members, compared case-insensitively |
| created_at | string (ISO 8601 datetime) | yes | set once at creation, UTC |
| updated_at | string (ISO 8601 datetime) | yes | updated whenever a member field changes, UTC |
Relations: ENT-Flavor.created_by → ENT-Member.id (staff author of a flavor), ENT-Review.member_id → ENT-Member.id (review author), ENT-Review.moderated_by → ENT-Member.id (staff who last moderated, optional)

**ENT-Flavor** An ice cream flavor in the catalog, maintained by staff.
| Field | Type | Required | Constraints |
|---|---|---|---|
| id | string | yes | UUID v4, primary key |
| name | string | yes | 1-120 characters, non-empty after trim |
| description | string | yes | 1-2000 characters, non-empty after trim |
| tags | array<string> | yes | at least 1 item; every value must be one of the fixed tag vocabulary (see ASSUMPTION-001) |
| status | string (enum: active, archived) | yes | defaults to 'active' on create; one-way transition to 'archived' (soft delete, see CL-001); no reactivation |
| created_by | string | yes | ENT-Member.id of the staff member who created the flavor |
| created_at | string (ISO 8601 datetime) | yes | set once at creation, UTC |
| updated_at | string (ISO 8601 datetime) | yes | updated on any field or status change, UTC |
| archived_at | string (ISO 8601 datetime) | no | set when status becomes 'archived'; null while active |
Relations: ENT-Flavor.created_by → ENT-Member.id, ENT-Review.flavor_id → ENT-Flavor.id

**ENT-Review** A member's 1-5 star rating plus optional text on one flavor; moderation fields support staff hide/unhide/remove actions and the audit trail.
| Field | Type | Required | Constraints |
|---|---|---|---|
| id | string | yes | UUID v4, primary key |
| flavor_id | string | yes | ENT-Flavor.id this review belongs to |
| member_id | string | yes | ENT-Member.id of the author |
| rating | integer | yes | 1-5 inclusive |
| text | string | no | 0-2000 characters; defaults to empty string |
| status | string (enum: visible, hidden, removed) | yes | defaults to 'visible' on create; 'hidden' is reversible via unhide; 'removed' is terminal and permanent (CL-005) |
| moderation_reason | string | no | 0-500 characters; optional, set only when staff hide or remove a review (CL-009) |
| moderated_by | string | no | ENT-Member.id of the staff member who last changed status; null until first moderated |
| moderated_at | string (ISO 8601 datetime) | no | set on each hide/unhide/remove transition, UTC |
| created_at | string (ISO 8601 datetime) | yes | set once at creation, UTC |
| updated_at | string (ISO 8601 datetime) | yes | updated on any field or status change, UTC |
Relations: ENT-Review.flavor_id → ENT-Flavor.id, ENT-Review.member_id → ENT-Member.id (author), ENT-Review.moderated_by → ENT-Member.id (staff, optional)

## Permissions

| Role | Action | Allowed |
|---|---|---|
| visitor | sign_up | allowed |
| visitor | sign_in | allowed |
| visitor | sign_out | denied |
| visitor | browse_catalog | allowed |
| visitor | view_flavor_detail | allowed |
| visitor | search_filter_sort_catalog | allowed |
| visitor | create_flavor | denied |
| visitor | edit_flavor | denied |
| visitor | archive_flavor | denied |
| visitor | create_review | denied |
| visitor | edit_own_review | denied |
| visitor | delete_own_review | denied |
| visitor | edit_or_delete_others_review | denied |
| visitor | hide_review | denied |
| visitor | unhide_review | denied |
| visitor | remove_review | denied |
| member | sign_up | denied |
| member | sign_in | denied |
| member | sign_out | allowed |
| member | browse_catalog | allowed |
| member | view_flavor_detail | allowed |
| member | search_filter_sort_catalog | allowed |
| member | create_flavor | denied |
| member | edit_flavor | denied |
| member | archive_flavor | denied |
| member | create_review | allowed |
| member | edit_own_review | allowed |
| member | delete_own_review | allowed |
| member | edit_or_delete_others_review | denied |
| member | hide_review | denied |
| member | unhide_review | denied |
| member | remove_review | denied |
| staff | sign_up | denied |
| staff | sign_in | denied |
| staff | sign_out | allowed |
| staff | browse_catalog | allowed |
| staff | view_flavor_detail | allowed |
| staff | search_filter_sort_catalog | allowed |
| staff | create_flavor | allowed |
| staff | edit_flavor | allowed |
| staff | archive_flavor | allowed |
| staff | create_review | allowed |
| staff | edit_own_review | allowed |
| staff | delete_own_review | allowed |
| staff | edit_or_delete_others_review | denied |
| staff | hide_review | allowed |
| staff | unhide_review | allowed |
| staff | remove_review | allowed |

## Screens

**SCR-001 Catalog** (/, list; roles visitor, member, staff; stories US-003, US-005)
- components: AppShell; PageHeader; FilterBar; FlavorCard; EmptyState; ErrorState; LoadingState; TagChip; StarRatingDisplay
- fields: Search (text, optional, case-insensitive substring match on flavor name); Tags (multi-select from the fixed tag list, optional, OR match across selections — CL-015); Minimum rating (select: Any | 1-5, optional; unrated flavors excluded when set — CL-007); Sort (select: Rating desc | Popularity/review count desc — CL-004, CL-007)
- columns: Name (not sortable; matched by substring search); Description; Tags; Average rating (sortable via Sort control); Review count / popularity (sortable via Sort control)
- actions: Staff: 'Add Flavor' in PageHeader → /staff/flavors/new; Anyone: click a FlavorCard → /flavors/:id
- states: loading; loaded with results; loaded empty (no matches or no active flavors); error
- error_messages: Unable to load flavors right now. Please try again.
- empty state: No flavors match your search yet. Try a different search or clear your filters.

**SCR-002 Flavor Detail** (/flavors/:id, detail; roles visitor, member, staff; stories US-004, US-006, US-007, US-008)
- components: AppShell; PageHeader; TagChip; StarRatingDisplay; StarRatingInput; ReviewCard; FormSection; ConfirmAction; EmptyState; ErrorState; LoadingState; PermissionGate; Toast
- fields: Rating (StarRatingInput, required, 1-5); Review text (textarea, optional, max 2000 characters, shows remaining character count)
- actions: Member/staff who hasn't reviewed yet: 'Submit Review'; Author of a visible review: 'Edit' — inline form pre-filled with their rating/text; Author of a visible review: 'Delete' — ConfirmAction, then removes the review; Staff, on a visible review: 'Hide' — ConfirmAction with optional reason; Staff, on a hidden review: 'Unhide' — ConfirmAction; Staff, on a visible or hidden review: 'Remove' — ConfirmAction with optional reason, warns the action is permanent
- states: loading; loaded; not found (404); review submit error; review submit success
- error_messages: This flavor could not be found.; Rating must be between 1 and 5 stars.; Review text must be 2000 characters or fewer.; You've already reviewed this flavor.; Your review is locked while it's under review by staff.; You must be signed in to leave a review.
- empty state: No reviews yet — be the first to share what you think!

**SCR-003 Sign Up** (/signup, form; roles visitor; stories US-001)
- components: AppShell; FormSection; Toast
- fields: Email (text, required, valid email format); Password (password, required, minimum 8 characters, no other rules — CL-012); Display name (text, required, 2-30 characters, must be unique — CL-013)
- actions: 'Create Account' submit — creates the account and signs the member in
- states: idle; submitting; error; redirect to / on success
- error_messages: Please enter a valid email address.; Password must be at least 8 characters.; Display name must be 2-30 characters.; This email is already in use.; This display name is already in use.

**SCR-004 Sign In** (/signin, form; roles visitor; stories US-001)
- components: AppShell; FormSection; Toast
- fields: Email (text, required); Password (password, required)
- actions: 'Sign In' submit
- states: idle; submitting; error; redirect to / on success
- error_messages: Invalid email or password.

**SCR-005 Staff Flavor List** (/staff/flavors, list; roles staff; stories US-002)
- components: AppShell; PageHeader; DataTable; FilterBar; EmptyState; ErrorState; LoadingState; ConfirmAction
- columns: Name (sortable); Tags; Status (filterable: active | archived); Created (sortable by date); Actions
- actions: 'Add Flavor' (PageHeader) → /staff/flavors/new; Row 'Edit' (active flavors only) → /staff/flavors/:id/edit; Row 'Archive' (active flavors only) — ConfirmAction, then archives the flavor (one-way, CL-001)
- states: loading; loaded; empty; error
- error_messages: Unable to load flavors right now. Please try again.; Only staff can manage the catalog.
- empty state: No flavors in the catalog yet. Add the first one to get started.

**SCR-006 Staff Flavor Form** (/staff/flavors/new, form; roles staff; stories US-002)
- components: AppShell; PageHeader; FormSection; TagChip; Toast
- fields: Name (text, required, 1-120 characters); Description (textarea, required, 1-2000 characters); Tags (multi-select of TagChip toggles from the fixed vocabulary, required, at least one)
- actions: 'Save' (sticky) — creates (new) or updates (/staff/flavors/:id/edit) the flavor, then returns to /staff/flavors; 'Cancel' (sticky) — discards changes and returns to /staff/flavors
- states: idle (new); loading (edit, fetching existing flavor); submitting; error; success
- error_messages: Name is required.; Description is required.; Select at least one tag.; One or more selected tags are not valid.; Only staff can manage the catalog.

## UI foundation

{
 "navigation": [
  {
   "label": "Flavors",
   "route": "/",
   "roles": [
    "visitor",
    "member",
    "staff"
   ],
   "section": "Browse"
  },
  {
   "label": "Sign Up",
   "route": "/signup",
   "roles": [
    "visitor"
   ],
   "section": "Account"
  },
  {
   "label": "Sign In",
   "route": "/signin",
   "roles": [
    "visitor"
   ],
   "section": "Account"
  },
  {
   "label": "Sign Out",
   "route": "/signout",
   "roles": [
    "member",
    "staff"
   ],
   "section": "Account"
  },
  {
   "label": "Manage Flavors",
   "route": "/staff/flavors",
   "roles": [
    "staff"
   ],
   "section": "Staff"
  }
 ],
 "page_patterns": [
  {
   "name": "list",
   "description": "Header with page title and an optional primary action (e.g. staff 'Add Flavor'); a FilterBar directly below for search/tag/rating/sort controls; main content renders a grid of FlavorCard (public catalog) or a DataTable (staff admin lists); EmptyState when zero results, ErrorState on fetch failure, LoadingState while fetching. Filters collapse to a stacked single column and cards/table rows reflow to one column below ~640px."
  },
  {
   "name": "detail",
   "description": "Header with the item's name, TagChip row and an average StarRatingDisplay; a key-facts block (description); a reviews section listing ReviewCard per visible review, with an inline review form shown to eligible signed-in members and edit/delete controls shown only on the viewer's own review; staff see hide/unhide/remove controls on every ReviewCard via PermissionGate. A full-page ErrorState replaces the content on 404."
  },
  {
   "name": "form",
   "description": "FormSection groups fields (e.g. name+description, then a tag multi-select rendered as toggleable TagChips sourced from GET /api/tags); inline validation appears beneath each field on blur/submit; a sticky action bar at the bottom holds Cancel and Save, Save disabled until the form is valid."
  },
  {
   "name": "auth",
   "description": "Centered single-column card (max-width ~400px) with form fields, inline validation, one primary submit button, and a secondary link to the companion auth screen. No nav chrome beyond the AppShell header."
  }
 ],
 "components": [
  {
   "name": "AppShell",
   "purpose": "Top-level layout wrapper rendering the header/nav bar, auth-aware account menu, and a content slot for the active screen (vanilla JS module, not React, but named for consistency).",
   "props": [
    "user: {signedIn, displayName, isStaff} | null \u2014 drives nav links and account menu",
    "children: content to render in the main slot"
   ],
   "states": [
    "anonymous",
    "signed-in member",
    "signed-in staff"
   ]
  },
  {
   "name": "PageHeader",
   "purpose": "Page title with an optional primary action button gated by role.",
   "props": [
    "title: string",
    "primaryAction?: {label, onClick, roles}"
   ],
   "states": [
    "default",
    "action hidden (role not permitted)"
   ]
  },
  {
   "name": "FilterBar",
   "purpose": "Search/filter/sort controls for the catalog list.",
   "props": [
    "value: {q, tags, minRating, sort}",
    "tags: string[] \u2014 available tag vocabulary",
    "onChange: (value) => void"
   ],
   "states": [
    "default",
    "active filters applied"
   ]
  },
  {
   "name": "FlavorCard",
   "purpose": "Summary card for one flavor in the catalog grid.",
   "props": [
    "flavor: {id, name, description, tags, avgRating, reviewCount}"
   ],
   "states": [
    "unrated (avgRating null)",
    "rated"
   ]
  },
  {
   "name": "TagChip",
   "purpose": "Small pill displaying a single tag; toggleable in forms/filters or static as a label.",
   "props": [
    "label: string",
    "selected?: boolean",
    "onToggle?: () => void"
   ],
   "states": [
    "static",
    "selectable-off",
    "selectable-on"
   ]
  },
  {
   "name": "StarRatingDisplay",
   "purpose": "Read-only star rendering of an average or individual rating.",
   "props": [
    "value: number | null",
    "count?: number \u2014 review count shown alongside"
   ],
   "states": [
    "unrated (value null)",
    "1-5 stars"
   ]
  },
  {
   "name": "StarRatingInput",
   "purpose": "Interactive 1-5 star picker for submitting or editing a review.",
   "props": [
    "value: number",
    "onChange: (n) => void",
    "disabled?: boolean"
   ],
   "states": [
    "empty",
    "hover preview",
    "selected",
    "disabled"
   ]
  },
  {
   "name": "ReviewCard",
   "purpose": "Displays one review's author, rating, text and date, with owner/staff controls.",
   "props": [
    "review: {id, authorDisplayName, rating, text, createdAt, status}",
    "canEdit: boolean",
    "isStaff: boolean",
    "onEdit, onDelete, onHide, onUnhide, onRemove: callbacks"
   ],
   "states": [
    "visible read-only",
    "visible owned (edit/delete shown)",
    "hidden (staff view)",
    "editing"
   ]
  },
  {
   "name": "FormSection",
   "purpose": "Groups related form fields under a heading with inline validation.",
   "props": [
    "title?: string",
    "fields: field descriptors",
    "errors: {field: message}"
   ],
   "states": [
    "pristine",
    "invalid field(s)",
    "valid"
   ]
  },
  {
   "name": "ConfirmAction",
   "purpose": "Confirmation dialog for destructive/moderation actions, with an optional reason textarea.",
   "props": [
    "title: string",
    "message: string",
    "confirmLabel: string",
    "requireReason?: boolean",
    "onConfirm: (reason?) => void",
    "onCancel: () => void"
   ],
   "states": [
    "closed",
    "open",
    "submitting"
   ]
  },
  {
   "name": "EmptyState",
   "purpose": "Placeholder shown when a list has no items.",
   "props": [
    "message: string",
    "actionLabel?: string",
    "onAction?: () => void"
   ],
   "states": [
    "default"
   ]
  },
  {
   "name": "ErrorState",
   "purpose": "Placeholder shown when data fails to load or a resource isn't found.",
   "props": [
    "message: string",
    "retry?: () => void"
   ],
   "states": [
    "fetch error",
    "404 not found"
   ]
  },
  {
   "name": "LoadingState",
   "purpose": "Spinner/skeleton shown while data is being fetched.",
   "props": [
    "label?: string"
   ],
   "states": [
    "spinner",
    "skeleton rows"
   ]
  },
  {
   "name": "DataTable",
   "purpose": "Sortable, filterable table for staff admin lists, rendered in full with no pagination.",
   "props": [
    "columns: {key, label, sortable?}[]",
    "rows: object[]",
    "sort?: {key, direction}",
    "onSortChange",
    "filters?",
    "emptyMessage: string"
   ],
   "states": [
    "loading",
    "loaded",
    "empty",
    "error"
   ]
  },
  {
   "name": "PermissionGate",
   "purpose": "Conditionally renders children only when the current user's role is in the allowed list.",
   "props": [
    "roles: string[]",
    "user: {signedIn, isStaff} | null",
    "children"
   ],
   "states": [
    "rendered",
    "hidden"
   ]
  },
  {
   "name": "Toast",
   "purpose": "Transient success/error notification after an action completes.",
   "props": [
    "message: string",
    "variant: 'success' | 'error'"
   ],
   "states": [
    "visible",
    "dismissed"
   ]
  }
 ],
 "theme": "Warm, friendly consumer palette built around one brand accent: Scoop Pink #E85C8A for primary buttons, links and the active-nav indicator, paired with a warm-white #FFFBF8 page background, charcoal #2B2622 body text, and soft cream #F6EDE6 card/section backgrounds. Semantic status colours: active/success green #2F9E57, hidden/warning amber #D98E04, removed-or-error red #D1453B, and archived/unrated/info slate #5B6472. Typography uses the system sans-serif stack with a scale of Display 32/40, H1 24/32, H2 20/28, Body 16/24, Small 14/20, Caption 12/16 (weight 400, 600 for headings and button labels). Spacing scale: 4/8/12/16/24/32/48px. Radius: 8px for cards, inputs and buttons; fully pill-rounded for TagChip and StatusBadge. Density is comfortable, suited to a browsing/reading product."
}

## Error handling

## Validation errors
Every route module validates input on the server before touching `lib/store.js`, per the architecture's coding standard that all input is server-validated and bad input returns `400` with `{error}` (never a 500). This covers: password length (CL-012), display name length/charset (CL-013), email format and uniqueness, rating range 1-5 and review text length ≤2000 (NFR-002, AC-006.2/AC-006.3), flavor name/description presence, and tag membership in the fixed vocabulary (CL-003, AC-002.6/AC-002.7). Validation failures never partially write to the store.

## Not found
`GET/PATCH/DELETE /api/flavors/:id` and all `/api/reviews/:id` routes return `404 {error}` when the id doesn't exist. Archived flavors are treated as not-found for `GET /api/flavors/:id` (AC-004.4) and are excluded from `GET /api/flavors` entirely (AC-003.2), consistent with CL-001's soft-delete/archive semantics — the record and its reviews persist in `data/db.json` for audit, but visitors can no longer reach them.

## Permission denied
`401` is returned when no valid, unexpired session cookie is present on an action that requires sign-in (e.g. creating a review, any flavor-management or moderation route). `403` is returned when a valid session exists but the actor lacks the right role or ownership: a non-staff member attempting any flavor-management or moderation endpoint (AC-002.4/AC-002.5, AC-008.5), or a member who is neither the review's author nor staff attempting to edit/delete it (NFR-003, AC-007.4). A review's own author gets `403` with a specific "locked while hidden" message when attempting to edit/delete it while `status === 'hidden'` (CL-014, AC-007.5) — staff must unhide or remove it first. Staff actions on an already-`removed` review (hide/unhide) return `400`, not `403`, since removal is permanent and the action is simply invalid rather than unauthorized (AC-008.4).

## Audit trail and logging
`ENT-Flavor` and `ENT-Review` carry `created_at`/`updated_at` on every record, and `ENT-Review` additionally carries `moderated_by`, `moderated_at` and an optional `moderation_reason` (CL-009) so every hide/unhide/remove action is attributable and timestamped even though reasons are optional. Soft-delete/archive (flavors) and hide/remove (reviews) never erase rows, preserving history for later audit. Server logs must never contain `password` or `password_hash` values, full session tokens, or raw request bodies for auth endpoints — log the action, actor id and outcome only. Authentication failures (401) log at a lower severity than authorization failures (403) and validation errors (400) to avoid masking genuine abuse attempts in noise.

## Component diagram

flowchart TB
  Browser["Browser: public/app.js shell (client-side SPA router)"] --> Features["public/features/*: catalog, flavorDetail, auth, staffFlavors UI modules"]
  Features -->|"fetch /api/..."| Server["server.js (node:http)"]
  Server --> Router["lib/router.js"]
  Router --> AuthRoutes["routes/auth.js"]
  Router --> FlavorRoutes["routes/flavors.js"]
  Router --> ReviewRoutes["routes/reviews.js"]
  AuthRoutes --> Sessions["lib/sessions.js (session tokens, 24h expiry)"]
  AuthRoutes --> Allowlist[("config/staff-allowlist.json")]
  AuthRoutes --> Store["lib/store.js collections"]
  FlavorRoutes --> Store
  ReviewRoutes --> Store
  ReviewRoutes --> Allowlist
  Store --> DB[("data/db.json")]

## NFR approach

| NFR | Approach | Verification |
|---|---|---|
| NFR-001 | The JSON-file store (`data/db.json`) is loaded into memory by `lib/store.js` at process start and kept in sync on writes, so `GET /api/flavors` and `GET /api/flavors/:id` serve from memory with O(n) filtering/sorting over a small catalog, comfortably meeting a 2-second page budget under normal local use. | A `node:test` integration test seeds a representative dataset (e.g. 100 flavors, 500 reviews) and asserts the elapsed time (via `performance.now()`) for `GET /api/flavors` and `GET /api/flavors/:id` is under 2000ms. |
| NFR-002 | Review creation and edit handlers validate `rating` is an integer 1-5 and `text` is ≤2000 characters before any write, returning `400 {error}` and leaving the store untouched otherwise. | Unit tests AC-006.2 and AC-006.3 assert `400` responses and no new/changed review record for an out-of-range rating and for text over 2000 characters respectively. |
| NFR-003 | `PATCH/DELETE /api/reviews/:id` checks `session.memberId === review.member_id` before applying any change, returning `403` otherwise; staff-only moderation endpoints (`/hide`, `/unhide`, `/remove`) separately check staff-allowlist membership before changing `status`. | Integration tests AC-007.4 and AC-008.5 assert `403` and an unchanged review record when a non-author, non-staff member attempts to edit/delete or moderate a review. |

### US-001: Member sign-up and sign-in

Traces to: UR-004

As a visitor, I want to create an account with an email, password and display name, and sign in so that my reviews are attributed to me as a member. Priority Must, size M. Creates ENT-Member.

Acceptance criteria:

- AC-001.1 (integration): Given a visitor is on the sign-up page, when they submit a valid email, a password of at least 8 characters, and a unique display name of 2-30 characters, then an account is created with a scrypt-hashed password, a session cookie is set, and they are treated as a signed-in member
- AC-001.2 (unit): Given a visitor fills in the sign-up form, when they submit a password shorter than 8 characters, then the API returns 400 with {error} and no account is created
- AC-001.3 (integration): Given an email is already registered, when a visitor submits sign-up with that email, then the API returns 400 with a clear 'email already in use' error and no account is created
- AC-001.4 (integration): Given a display name is already taken by another member, when a visitor submits sign-up with that display name, then the API returns 400 with a clear 'display name already in use' error and no account is created
- AC-001.5 (unit): Given a visitor fills in the sign-up form, when they submit a display name shorter than 2 or longer than 30 characters, then the API returns 400 with a clear error and no account is created
- AC-001.6 (integration): Given a registered member, when they sign in with the correct email and password, then a session cookie is set and they are treated as signed-in
- AC-001.7 (integration): Given a registered member, when they sign in with an incorrect password, then the API returns 401 with a generic 'invalid credentials' error and no session is created
- AC-001.8 (integration): Given a signed-in member, when they sign out, then their session is invalidated and subsequent requests that require sign-in are rejected

### US-002: Staff manage the flavor catalog

Traces to: UR-007

As a staff member, I want to add, edit and archive flavors in the catalog so that the catalog stays accurate and up to date. Priority Must, size M. Creates ENT-Flavor.

Acceptance criteria:

- AC-002.1 (integration): Given a signed-in staff member, when they submit a new flavor with a name, description and one or more tags from the fixed tag list, then the flavor is created with status 'active' and appears in the catalog
- AC-002.2 (integration): Given a signed-in staff member, when they edit an existing flavor's name, description or tags, then the changes are saved and reflected in the catalog
- AC-002.3 (integration): Given a signed-in staff member, when they remove an existing flavor, then the flavor's status becomes 'archived' (soft delete), it no longer appears in the visitor catalog, and its record and any existing reviews are retained
- AC-002.4 (integration): Given a signed-in member who is not staff, when they attempt to add, edit or remove a flavor, then the API returns 403 and no change is made
- AC-002.5 (integration): Given a visitor who is not signed in, when they attempt to add, edit or remove a flavor, then the API returns 401 and no change is made
- AC-002.6 (unit): Given a signed-in staff member, when they submit a flavor with a tag not in the fixed tag list, then the API returns 400 with a clear error and no flavor is created
- AC-002.7 (unit): Given a signed-in staff member, when they submit a flavor without a name, then the API returns 400 with a clear error and no flavor is created

### US-003: Visitor browses the flavor catalog

Traces to: UR-001

As a visitor, I want to browse the full list of active flavors showing name, description and tags so that I can discover flavors I might like. Priority Must, size S. Uses ENT-Flavor.

Acceptance criteria:

- AC-003.1 (integration): Given one or more active flavors exist, when a visitor opens the catalog page, then all active flavors are listed, each showing its name, description and tags, as a single full list with no pagination
- AC-003.2 (integration): Given a flavor has been archived by staff, when a visitor opens the catalog page, then the archived flavor does not appear in the list
- AC-003.3 (unit): Given no active flavors exist, when a visitor opens the catalog page, then the page shows an empty-state message and no error

### US-004: Visitor views flavor detail with rating and reviews

Traces to: UR-002

As a visitor, I want to open a flavor and see its details, average star rating and the list of reviews so that I can decide if I want to try it. Priority Must, size M. Creates ENT-Review. Uses ENT-Flavor.

Acceptance criteria:

- AC-004.1 (unit): Given a flavor with no reviews, when a visitor opens its detail page, then the average rating is shown as 'unrated' and the review list is empty
- AC-004.2 (integration): Given a flavor with one or more visible reviews, when a visitor opens its detail page, then the page shows the flavor's name, description and tags, the average star rating computed from visible reviews, and the list of visible reviews each showing the reviewer's display name, star rating and text
- AC-004.3 (integration): Given a flavor has a review that staff have hidden or removed, when a visitor opens its detail page, then that review does not appear in the review list and is excluded from the average rating and review count
- AC-004.4 (integration): Given a flavor id that does not exist or belongs to an archived flavor, when a visitor requests its detail page, then the API returns 404

### US-005: Visitor searches, filters and sorts the catalog

Traces to: UR-003

As a visitor, I want to search flavors by name, filter by tag and minimum rating, and sort by rating or popularity so that I can quickly find flavors that match my preferences. Priority Should, size M. Uses ENT-Flavor, ENT-Review.

Acceptance criteria:

- AC-005.1 (unit): Given active flavors with different names, when a visitor searches by a name substring, then only active flavors whose name contains the substring, matched case-insensitively, are returned
- AC-005.2 (unit): Given active flavors tagged with different tags, when a visitor filters by more than one selected tag, then flavors matching any of the selected tags are returned
- AC-005.3 (unit): Given active flavors with different average ratings, including some with zero reviews, when a visitor filters by a minimum average rating, then only flavors with an average rating at or above the threshold are returned, and unrated flavors are excluded from the results
- AC-005.4 (unit): Given active flavors with different average ratings, when a visitor sorts the results by rating, then results are ordered by average rating descending
- AC-005.5 (unit): Given active flavors with different visible review counts, when a visitor sorts the results by popularity, then results are ordered by visible review count descending

### US-006: Member writes a review

Traces to: UR-005, NFR-002

As a signed-in member, I want to leave a star rating and optional text review on a flavor I haven't yet reviewed so that I can share my experience with other visitors. Priority Must, size M. Uses ENT-Review, ENT-Flavor, ENT-Member.

Acceptance criteria:

- AC-006.1 (integration): Given a signed-in member has not yet reviewed a flavor, when they submit a rating of 1-5 and optional text of up to 2000 characters, then a review is created with status 'visible' and the flavor's average rating and review count are updated
- AC-006.2 (unit): Given a signed-in member submits a review, when the rating is outside the 1-5 range, then the API returns 400 with a clear error and no review is created
- AC-006.3 (unit): Given a signed-in member submits a review, when the review text is over 2000 characters, then the API returns 400 with a clear error and no review is created
- AC-006.4 (integration): Given a signed-in member already has a visible or hidden review on a flavor, when they attempt to submit another review on the same flavor, then the API returns 400 with a clear 'already reviewed' error and no review is created
- AC-006.5 (integration): Given a signed-in member's prior review on a flavor was removed by staff, when they submit a new review on that same flavor, then the new review is created with status 'visible'
- AC-006.6 (unit): Given a visitor who is not signed in, when they attempt to submit a review, then the API returns 401 and no review is created

### US-007: Member edits or deletes their own review

Traces to: UR-006, NFR-003

As a signed-in member, I want to edit or delete my own review so that I can correct or withdraw my feedback. Priority Must, size M. Uses ENT-Review.

Acceptance criteria:

- AC-007.1 (integration): Given a member viewing their own visible review, when they edit the rating and/or text, then the review is updated and the flavor's average rating is recalculated
- AC-007.2 (integration): Given a member viewing their own visible review, when they delete it, then the review is removed and no longer counted in the flavor's average rating or review count
- AC-007.3 (unit): Given a member viewing a flavor's review list that includes another member's review, when the page renders, then no edit or delete controls are shown for that other member's review
- AC-007.4 (integration): Given a signed-in member who is neither the review's author nor staff, when they attempt to edit or delete that review via the API, then the API returns 403 and no change is made
- AC-007.5 (integration): Given a member's own review is currently hidden by staff, when they attempt to edit or delete it, then the API returns 403 with a clear 'locked while hidden' error and no change is made

### US-008: Staff moderates reviews

Traces to: UR-008

As a staff member, I want to hide, unhide or remove reviews that break guidelines so that inappropriate content is no longer visible to visitors. Priority Must, size M. Uses ENT-Review.

Acceptance criteria:

- AC-008.1 (integration): Given a signed-in staff member, when they hide a visible review, optionally with a reason, then the review's status becomes 'hidden', it no longer appears to visitors, and it is excluded from the flavor's average rating and review count
- AC-008.2 (integration): Given a signed-in staff member, when they unhide a previously hidden review, then its status returns to 'visible', it reappears to visitors, and it is included again in the average rating and review count
- AC-008.3 (integration): Given a signed-in staff member, when they remove a visible or hidden review, optionally with a reason, then the review's status becomes 'removed' permanently, it no longer appears to visitors, and it is excluded from the average rating and review count
- AC-008.4 (unit): Given a review that has already been removed, when staff attempt to unhide or hide it again, then the API returns 400 with a clear error, since removal is permanent
- AC-008.5 (integration): Given a signed-in member who is not staff, when they attempt to hide, unhide or remove any review, then the API returns 403 and no change is made

## Assumptions

- The fixed tag vocabulary (CL-003) is: dairy-free, vegan, gluten-free, nut-free, sugar-free, seasonal, classic, limited-edition. It is hard-coded server-side (e.g. a constant exposed via GET /api/tags) and is not staff-editable in this release, since no story covers managing the tag list itself.
- Staff identity is determined solely by the signed-in member's email being present in a static allowlist file (per architecture.auth), checked per-request; ENT-Member stores no role/isStaff field. Staff retain full member capabilities — they can write, edit and delete their own reviews like any member — since no story restricts this.
- NFR-003's 'author or staff may change or remove' a review is implemented as two separate endpoint groups rather than one shared path: PATCH/DELETE /api/reviews/:id is author-only (edit or remove their own visible review), and POST /api/reviews/:id/hide|unhide|remove is staff-only. Staff do not use the author's edit endpoint to alter another member's rating/text; their only means of changing someone else's review is the hide/unhide/remove status transition defined in US-008.
- A member's own delete of their review (US-007, AC-007.2) performs the same soft 'removed' status transition as staff removal, rather than deleting the row outright, so that CL-006's 'resubmission allowed after removal' logic applies uniformly regardless of who removed the prior review, and the record remains for audit.
- No password-reset or email-verification flow is included in this release; URS and clarifications are silent on both, and no story requires them.
- The session identifier is an opaque random token generated server-side, with the HttpOnly cookie carrying only the token; the 24-hour expiry (per architecture.auth) is enforced by comparing the current time to a stored expiry timestamp on each authenticated request.
- Out of scope: Ordering, carts, payment, pickup and delivery (URS §2 — Scoops never sells anything)
- Out of scope: Member-initiated account deletion (CL-008)
- Out of scope: Flavor restoration/un-archiving once archived — archiving is one-way (CL-001)
- Out of scope: Staff management UI for the tag vocabulary — the tag list is fixed and hard-coded server-side, not editable via the app (CL-003, ASSUMPTION-001)
- Out of scope: Catalog pagination or infinite scroll — the full list always renders at once (CL-010)
- Out of scope: Password reset and email verification flows
- Out of scope: Review replies/comments, upvotes, or flagging by other visitors
- Out of scope: Image uploads for flavors or member avatars
- Out of scope: Changing a member's email or display name after sign-up
- Out of scope: Rate limiting or CAPTCHA on sign-up/sign-in
- Out of scope: Staff management of the staff allowlist itself (it is a static config file per the architecture)
